#!/usr/bin/env python3
"""Agent hooks for Claude Code and Codex (same JSON contract for the events used here).

    python3 -I quality-tools/hooks/agent_hook.py session-start   # SessionStart: load the rules as context
    python3 -I quality-tools/hooks/agent_hook.py stop            # Stop: run the gate if code changed
    python3 -I quality-tools/hooks/agent_hook.py pre-tool-use    # PreToolUse (Claude only): guard protected files

Stop runs `./quality <hooks.stopCommand>` (default `check`) only when sources, tests, UI, build or
policy files changed since the last green run (hash of the diff + untracked files + config). On
failure it blocks the stop with an actionable reason so the agent keeps working; after
hooks.maxAutoFixRounds blocked rounds (default 2) it lets the agent stop and tells it to report
the failure instead of claiming success. Hooks help locally; CI is the gate that can't be skipped.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.environ.get("TEZCA_PROJECT_ROOT") or Path(__file__).resolve().parents[2])
RELEVANT = ("/src/", "build.gradle.kts", "settings.gradle.kts", "libs.versions.toml", "gradle.properties",
            "build-logic/", "config/quality/", "config/detekt/", "quality-tools/", "AndroidManifest.xml")


def git(*args: str) -> str:
    out = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    return out.stdout if out.returncode == 0 else ""


def state_dir() -> Path:
    gitdir = git("rev-parse", "--git-dir").strip() or ".git"
    d = (ROOT / gitdir) if not os.path.isabs(gitdir) else Path(gitdir)
    d = d / "tezca-quality"
    d.mkdir(parents=True, exist_ok=True)
    return d


def thresholds() -> dict:
    try:
        return json.loads((ROOT / "config/quality/thresholds.json").read_text()).get("hooks", {})
    except (OSError, ValueError):
        return {}


def relevant_files() -> list[str]:
    changed = set(git("diff", "--name-only", "HEAD").split()) | set(git("ls-files", "--others", "--exclude-standard").split())
    # Work the agent already committed on this branch counts too (same base as ./quality and CI).
    base = git("merge-base", "HEAD", os.environ.get("TEZCA_BASE_REF", "origin/main")).strip()
    if base:
        changed |= set(git("diff", "--name-only", f"{base}...HEAD").split())
    return sorted(f for f in changed if any(r in f for r in RELEVANT) and not f.startswith("quality-reports/"))


def state_hash(files: list[str]) -> str:
    h = hashlib.sha256()
    h.update(git("rev-parse", "HEAD").encode())
    h.update(git("diff", "HEAD", "--", *files).encode() if files else b"")
    for f in files:
        p = ROOT / f
        if p.is_file() and not git("ls-files", "--", f).strip():
            h.update(f.encode() + p.read_bytes())
    for cfg in ("config/quality/thresholds.json", "config/quality/rules.json", "config/detekt/detekt.yml", "gradle/libs.versions.toml"):
        p = ROOT / cfg
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()


def out(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj))


def session_start(_: dict) -> int:
    summary = ROOT / "quality-reports/summary.md"
    context = (
        "This project enforces the Tezca Android quality gate (./quality). Rules: config/quality/rules.json "
        "(IDs D/U/V/B/Q from the android-architecture checklist, S = structure). Before you finish a code change, "
        "run `./quality quick --changed` while iterating and `./quality check` at the end; fix findings by rule ID "
        "(validate-quality / validate-tests skills). Never edit config/quality/**, config/detekt/**, quality-tools/**, "
        ".github/workflows/**, baselines or goldens, and never add @Suppress or lower thresholds to get green: those "
        "are policy changes for a human. ViewModels inject use cases only; DTOs/entities stay in data/; features are "
        "internal and never depend on each other; dispatchers are injected."
    )
    if summary.exists():
        context += "\nLast local quality summary:\n" + summary.read_text()[:3000]
    out({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}})
    return 0


def stop(payload: dict) -> int:
    cfg = thresholds()
    max_rounds = int(cfg.get("maxAutoFixRounds", 2))
    files = relevant_files()
    if not files:
        return 0                                     # questions, docs, nothing that affects the build
    sd = state_dir()
    session = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("session_id", "default")))[:64] or "default"
    rounds_file = sd / f"rounds-{session}"
    current = state_hash(files)
    if (sd / "last-pass").exists() and (sd / "last-pass").read_text().strip() == current:
        return 0                                     # same state already passed
    rounds = int(rounds_file.read_text()) if rounds_file.exists() and payload.get("stop_hook_active") else 0
    if rounds >= max_rounds:
        rounds_file.unlink(missing_ok=True)
        out({"systemMessage": f"Tezca quality gate still failing after {max_rounds} automatic rounds. "
                              "Report the remaining findings (quality-reports/summary.md) to the user; do not claim success."})
        return 0
    command = str(cfg.get("stopCommand", "check"))
    returncode, stdout = run_quality(command, int(cfg.get("stopTimeoutSeconds", 600)))
    if returncode is None:
        out({"systemMessage": f"./quality {command} timed out in the Stop hook and was stopped; run it manually before finishing."})
        return 0
    if returncode == 3:
        out({"systemMessage": "Another ./quality run holds this worktree's lock, so the Stop hook did not check your change. "
                              f"Run ./quality {command} once it finishes, before you claim the work is done."})
        return 0
    proc = subprocess.CompletedProcess([], returncode, stdout, "")
    if proc.returncode == 0:
        (sd / "last-pass").write_text(current)
        rounds_file.unlink(missing_ok=True)
        return 0
    rounds_file.write_text(str(rounds + 1))
    findings = [l for l in proc.stdout.splitlines() if l.strip().startswith("[") and (" FAIL " in l)]
    detail = "\n".join(findings[:40]) or proc.stdout[-3000:]
    out({"decision": "block", "reason": (
        f"./quality {command} failed (automatic round {rounds + 1}/{max_rounds}). Fix the implementation or the tests "
        "for each finding below, following the validate-quality / validate-tests skills, then finish again. Do not edit "
        "quality config, thresholds, baselines or goldens and do not add suppressions.\n" + detail)})
    return 0


def run_quality(command: str, timeout: int) -> tuple[int | None, str]:
    """Run ./quality in its own process group so a timeout stops Gradle too and lets ./quality release its lock."""
    proc = subprocess.Popen([str(ROOT / "quality"), command], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, start_new_session=True)
    try:
        stdout, _ = proc.communicate(timeout=timeout)
        return proc.returncode, stdout
    except subprocess.TimeoutExpired:
        for sig, wait in ((signal.SIGTERM, 30), (signal.SIGKILL, 10)):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                break
            try:
                proc.communicate(timeout=wait)
                break
            except subprocess.TimeoutExpired:
                continue
        return None, ""


def pre_tool_use(payload: dict) -> int:
    tool_input = payload.get("tool_input") or {}
    path = str(tool_input.get("file_path") or tool_input.get("path") or "")
    if not path:
        return 0
    rel = os.path.relpath(path, ROOT) if os.path.isabs(path) else path
    sys.path.insert(0, str(ROOT / "quality-tools/scripts"))
    sys.dont_write_bytecode = True                   # no untracked __pycache__ inside a protected path
    import qt  # noqa: E402  (same globs as CI)
    if qt.matches_protected(rel):
        sys.stderr.write(f"{rel} is a protected quality file (config/quality/protected-paths.txt). Changing it is a "
                         "policy decision: ask the user instead of editing it.\n")
        return 2
    return 0


def main() -> int:
    event = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        payload = json.load(sys.stdin) if not sys.stdin.isatty() else {}
    except ValueError:
        payload = {}
    return {"session-start": session_start, "stop": stop, "pre-tool-use": pre_tool_use}.get(event, lambda _: 0)(payload)


if __name__ == "__main__":
    sys.exit(main())
