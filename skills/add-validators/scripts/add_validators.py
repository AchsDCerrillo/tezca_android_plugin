#!/usr/bin/env python3
"""Install the Tezca quality gate into an Android project (Python 3 standard library only).

    python3 -I add_validators.py --dest . --dry-run                 # plan only: nothing is written
    python3 -I add_validators.py --dest . --hooks claude,git --codeowners @acme/mobile-leads
    python3 -I add_validators.py --dest . --hooks none               # validators + CI, no hooks

What it does (idempotent: a second run changes nothing and reports everything as identical/already):
  1. Detects the project (.tezca-android.json, build-logic, version catalog, modules, workflows).
     A project not set up by start-android stops here (exit 3) unless --allow-inferred: the agent first
     confirms with the user how the project maps to the Tezca layout.
  2. Renders assets/templates (quality wrapper, quality-tools/, config/, workflows, dependabot,
     CODEOWNERS, docs/quality.md, build-logic quality plugins) into a staging folder and copies every
     file that doesn't exist yet. Existing files are never overwritten: different content is reported
     as a conflict with the staged path, for a manual merge.
  3. Patches, by inserting only what's missing: gradle/libs.versions.toml (quality versions, libraries,
     plugins), build-logic/convention/build.gradle.kts (compileOnly + plugin registration), the root
     build.gradle.kts plugins block, .gitignore, gradle.properties and the "quality" key of
     .tezca-android.json.
  4. Optional, opt-in hooks: --hooks claude (.claude/settings.json), codex (.codex/hooks.json),
     git (pre-commit / pre-push through install-git-hooks.sh). Existing entries are kept.

It never deletes, never lowers a gate, never touches secrets, and prints a JSON report:
{"detected", "staging", "created", "identical", "conflicts", "patched", "already", "appended", "manual"}.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"
TEMPLATES = ASSETS / "templates"
CATALOG_FRAGMENT = ASSETS / "catalog" / "quality.versions.toml"
QUALITY_VERSION = "0.2.0"
IF_RE = re.compile(r"^\s*(?://|#|<!--)\s*@if\s+(!?)(\w+)\s*(?:-->)?\s*$")
ENDIF_RE = re.compile(r"^\s*(?://|#|<!--)\s*@endif\s*(?:-->)?\s*$")
EXECUTABLE = {"quality", "quality-tools/scripts/qt.py", "quality-tools/hooks/agent_hook.py",
              "quality-tools/hooks/git-hook", "quality-tools/hooks/install-git-hooks.sh"}

ROOT_PLUGIN_LINES = [
    "alias(libs.plugins.kover) apply false",
    "alias(libs.plugins.mutkt) apply false",
    "alias(libs.plugins.roborazzi) apply false",
    "alias(libs.plugins.sonarqube) apply false",
    "alias(libs.plugins.tezca.quality.root)",
]
BUILD_LOGIC_DEPS = [
    "compileOnly(libs.kover.gradlePlugin)",
    "compileOnly(libs.mutkt.gradlePlugin)",
    "compileOnly(libs.roborazzi.gradlePlugin)",
    "compileOnly(libs.sonarqube.gradlePlugin)",
]
BUILD_LOGIC_PLUGINS = [
    ("androidQuality", "tezca.android.quality", "AndroidQualityConventionPlugin"),
    ("androidQualityRoot", "tezca.android.quality.root", "AndroidQualityRootConventionPlugin"),
]
GITIGNORE_LINES = ["quality-reports/", ".quality-cache/", "__pycache__/"]


# ------------------------------------------------------------------ detection

def detect(dest: Path) -> dict:
    cfg_path = dest / ".tezca-android.json"
    cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else None
    settings = dest / "settings.gradle.kts"
    # include(":a") and include(":a", ":b"): every quoted path inside each include(...) call.
    text = settings.read_text() if settings.exists() else ""
    text = re.sub(r"(?m)^\s*//.*$", "", re.sub(r"/\*.*?\*/", "", text, flags=re.S))      # ignore commented-out includes
    modules = list(dict.fromkeys(m for call in re.findall(r'\binclude\(([^)]*)\)', text) for m in re.findall(r'"(:[^"]+)"', call)))
    catalog = dest / "gradle/libs.versions.toml"
    agp = None
    if catalog.exists():
        m = re.search(r'^agp\s*=\s*"([^"]+)"', catalog.read_text(), re.M)
        agp = m.group(1) if m else None
    workflows = sorted(p.name for p in (dest / ".github/workflows").glob("*.y*ml")) if (dest / ".github/workflows").exists() else []
    remote = git(dest, "remote", "get-url", "origin")
    repo = re.sub(r"\.git$", "", remote.rstrip("/").split("/")[-1]) if remote else dest.name
    owner = remote.rstrip("/").split("/")[-2].split(":")[-1] if remote and "/" in remote else ""
    return {
        "tezca": cfg is not None,
        "mode": (cfg or {}).get("mode") or ("kmp-sdk" if ":core:sdk" in modules else "native"),
        "buildLogic": (dest / "build-logic/convention/build.gradle.kts").exists(),
        "catalog": catalog.exists(),
        "settings": settings.exists(),
        "gradlew": (dest / "gradlew").exists(),
        "agp": agp,
        "modules": modules,
        "workflows": workflows,
        "qualityInstalled": (dest / "quality-tools/scripts/qt.py").exists(),
        "repo": repo,
        "owner": owner,
        "git": bool(git(dest, "rev-parse", "--git-dir")),
    }


def git(dest: Path, *args: str) -> str:
    try:
        out = subprocess.run(["git", "-C", str(dest), *args], capture_output=True, text=True)
    except FileNotFoundError:
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


# ------------------------------------------------------------------ rendering

def apply_conditionals(text: str, on: set[str], source: Path) -> str:
    out, stack = [], []
    for line in text.splitlines(keepends=True):
        if m := IF_RE.match(line):
            stack.append((m.group(2) in on) != (m.group(1) == "!"))
            continue
        if ENDIF_RE.match(line):
            if not stack:
                raise SystemExit(f"Unbalanced @endif in {source}")
            stack.pop()
            continue
        if all(stack):
            out.append(line)
    if stack:
        raise SystemExit(f"Unclosed @if in {source}")
    return "".join(out)


def weekly_cron(repo: str) -> tuple[str, str]:
    """Sunday 02:00-04:59 CDMX (08:00-10:59 UTC), staggered by repository so runs don't overlap."""
    slot = int(hashlib.sha256(repo.encode()).hexdigest(), 16) % 18      # 18 slots of 10 minutes
    hour, minute = 8 + slot // 6, (slot % 6) * 10
    return f"{minute} {hour} * * 0", f"{hour - 6:02d}:{minute:02d} America/Mexico_City ({hour:02d}:{minute:02d} UTC), slot {slot} of 18 for {repo}"


def render(staging: Path, flags: set[str], values: dict[str, str]) -> None:
    for src in sorted(p for p in TEMPLATES.rglob("*") if p.is_file()):
        if src.name == ".DS_Store" or "__pycache__" in src.parts or "/build/" in str(src) or "/.gradle/" in str(src):
            continue
        rel = src.relative_to(TEMPLATES)
        out = staging / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix in {".png", ".jpg", ".jar"}:
            shutil.copy2(src, out)
            continue
        text = src.read_text(encoding="utf-8")
        if src.suffix in {".yml", ".yaml", ".kts", ".kt", ".md", ".toml"} or src.name in {"CODEOWNERS", "quality"}:
            text = apply_conditionals(text, flags, src)
        for k, v in values.items():
            text = text.replace(k, v)
        out.write_text(text, encoding="utf-8")
        if str(rel) in EXECUTABLE or os.access(src, os.X_OK):
            out.chmod(0o755)


def same_text(a: Path, b: Path) -> bool:
    try:
        norm = lambda p: "\n".join(l.rstrip() for l in p.read_text(encoding="utf-8").strip().splitlines())  # noqa: E731
        return norm(a) == norm(b)
    except UnicodeDecodeError:
        return a.read_bytes() == b.read_bytes()


def install(staging: Path, dest: Path, dry: bool, report: dict, skip: set[str]) -> None:
    for staged in sorted(p for p in staging.rglob("*") if p.is_file()):
        rel = str(staged.relative_to(staging))
        if any(rel == s or rel.startswith(s.rstrip("/") + "/") for s in skip):
            continue
        target = dest / rel
        if target.exists():
            (report["identical"] if same_text(target, staged) else report["conflicts"]).append(rel)
            continue
        if not dry:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(staged, target)
        report["created"].append(rel)


# ------------------------------------------------------------------ patching helpers

def block_span(text: str, header_re: str, start: int = 0) -> tuple[int, int] | None:
    """(index after '{', index of matching '}') of the first block whose header matches."""
    m = re.compile(header_re, re.M).search(text, start)
    if not m:
        return None
    i = text.index("{", m.start())
    depth = 0
    for j in range(i, len(text)):
        c = text[j]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1, j
    return None


def insert_in_block(text: str, header_re: str, lines: list[str], present: callable, indent: str = "    ", marker: str | None = None) -> tuple[str, list[str]]:
    missing = [l for l in lines if not present(text, l)]
    if not missing:
        return text, []
    if marker and marker in text:
        eol = text.find("\n", text.index(marker))
        idx = len(text) if eol == -1 else eol
        addition = "".join(f"\n{indent}{l}" for l in missing)
        return text[:idx] + addition + text[idx:], missing
    span = block_span(text, header_re)
    if not span:
        raise LookupError(header_re)
    _, close = span
    line_start = text.rfind("\n", 0, close) + 1
    addition = "".join(f"{indent}{l}\n" for l in missing)
    if text[line_start:close].strip():                 # `}` shares its line with code
        addition = "\n" + addition
    return text[:line_start] + addition + text[line_start:], missing


def merge_catalog(dest: Path, dry: bool, report: dict) -> None:
    path = dest / "gradle/libs.versions.toml"
    if not path.exists():
        report["manual"].append("No gradle/libs.versions.toml: create a version catalog first (start-android does), then re-run.")
        return
    text = path.read_text(encoding="utf-8")
    fragment: dict[str, list[str]] = {}
    section = None
    for line in CATALOG_FRAGMENT.read_text().splitlines():
        if m := re.match(r"^\[(\w+)\]", line):
            section = m.group(1)
            fragment[section] = []
        elif section and line.strip() and not line.startswith("#"):
            fragment[section].append(line)
    added = []
    for section, lines in fragment.items():
        keys_present = set(re.findall(r"^([A-Za-z0-9_.\-]+)\s*=", section_text(text, section), re.M))
        missing = [l for l in lines if l.split("=", 1)[0].strip() not in keys_present]
        if not missing:
            continue
        if not re.search(rf"^\[{section}\]", text, re.M):
            text = text.rstrip("\n") + f"\n\n[{section}]\n"
        end = section_end(text, section)
        block = "# tezca-quality\n" + "\n".join(missing) + "\n"
        prefix = "" if text[:end].endswith("\n\n") else ("\n" if text[:end].endswith("\n") else "\n\n")
        text = text[:end] + prefix + block + ("\n" if end < len(text) else "") + text[end:].lstrip("\n")
        added += [f"[{section}] {l.split('=', 1)[0].strip()}" for l in missing]
    if added:
        if not dry:
            path.write_text(text, encoding="utf-8")
        report["patched"].append({"file": "gradle/libs.versions.toml", "added": added})
    else:
        report["already"].append("gradle/libs.versions.toml")


def section_text(text: str, section: str) -> str:
    m = re.search(rf"^\[{section}\]\s*$", text, re.M)
    if not m:
        return ""
    return text[m.end():section_end(text, section)]


def section_end(text: str, section: str) -> int:
    m = re.search(rf"^\[{section}\]\s*$", text, re.M)
    nxt = re.compile(r"^\[[\w.]+\]\s*$", re.M).search(text, m.end())
    return nxt.start() if nxt else len(text)


def patch_root_build(dest: Path, dry: bool, report: dict) -> None:
    path = dest / "build.gradle.kts"
    if not path.exists():
        report["manual"].append("No root build.gradle.kts: apply the plugins listed in references/tooling.md by hand.")
        return
    text = path.read_text()
    present = lambda t, l: re.search(re.escape(l.split(")")[0] + ")"), t) is not None  # noqa: E731
    try:
        new, added = insert_in_block(text, r"^plugins\s*\{", ROOT_PLUGIN_LINES, present, marker="// tezca-quality:root-plugins")
    except LookupError:
        report["manual"].append("Root build.gradle.kts has no plugins { } block: add " + ", ".join(ROOT_PLUGIN_LINES))
        return
    record_patch(path, dest, new, added, dry, report)


def patch_build_logic(dest: Path, dry: bool, report: dict) -> None:
    path = dest / "build-logic/convention/build.gradle.kts"
    if not path.exists():
        report["manual"].append("No build-logic/convention: register AndroidQualityConventionPlugin and AndroidQualityRootConventionPlugin in your convention build (references/tooling.md).")
        return
    text = path.read_text()
    added_all: list[str] = []
    try:
        text, added = insert_in_block(text, r"^dependencies\s*\{", BUILD_LOGIC_DEPS, lambda t, l: l in t, marker="// tezca-quality:build-logic-deps")
        added_all += added
        missing = [p for p in BUILD_LOGIC_PLUGINS if f'"{p[1]}"' not in text]
        if missing:
            gp = block_span(text, r"^gradlePlugin\s*\{")
            if not gp:
                raise LookupError("gradlePlugin")
            inner = block_span(text, r"^\s*plugins\s*\{", gp[0])
            if not inner or inner[1] > gp[1]:
                raise LookupError("gradlePlugin.plugins")
            close = inner[1]
            line_start = text.rfind("\n", 0, close) + 1
            blocks = "".join(
                f'        register("{name}") {{\n            id = "{pid}"\n            implementationClass = "{cls}"\n        }}\n'
                for name, pid, cls in missing)
            text = text[:line_start] + blocks + text[line_start:]
            added_all += [pid for _, pid, _ in missing]
    except LookupError as e:
        report["manual"].append(f"build-logic/convention/build.gradle.kts: couldn't find the {e} block; add {BUILD_LOGIC_DEPS} and register {[p[1] for p in BUILD_LOGIC_PLUGINS]} by hand.")
        return
    record_patch(path, dest, text, added_all, dry, report)


def record_patch(path: Path, dest: Path, new: str, added: list[str], dry: bool, report: dict) -> None:
    rel = str(path.relative_to(dest))
    if added:
        if not dry:
            path.write_text(new)
        report["patched"].append({"file": rel, "added": added})
    else:
        report["already"].append(rel)


def append_lines(dest: Path, name: str, lines: list[str], dry: bool, report: dict) -> None:
    path = dest / name
    existing = path.read_text().splitlines() if path.exists() else []
    keys = {l.split("=", 1)[0].strip() for l in existing if "=" in l and not l.startswith("#")}
    missing = [l for l in lines if l not in existing and ("=" not in l or l.split("=", 1)[0].strip() not in keys)]
    if not missing:
        report["already"].append(name)
        return
    if not dry:
        with path.open("a", encoding="utf-8") as fh:
            lead = "\n" if existing and existing[-1].strip() else ""
            fh.write(lead + "# tezca-quality\n" + "\n".join(missing) + "\n")
    report["appended"].append(f"{name}: {', '.join(missing)}")


def update_config(dest: Path, info: dict, hooks: list[str], dry: bool, report: dict) -> None:
    path = dest / ".tezca-android.json"
    cfg = json.loads(path.read_text()) if path.exists() else {"mode": info["mode"], "inferred": True}
    quality = {"version": QUALITY_VERSION, "profile": "mobile", "coverage": "kover", "mutation": "mutkt",
               "snapshots": "roborazzi", "sonar": "community-main-only", "hooks": sorted(set(hooks) | set(cfg.get("quality", {}).get("hooks", [])))}
    if cfg.get("quality") == quality:
        report["already"].append(".tezca-android.json")
        return
    cfg["quality"] = quality
    if not dry:
        path.write_text(json.dumps(cfg, indent=2) + "\n")
    report["patched"].append({"file": ".tezca-android.json", "added": ["quality"]})


def merge_hooks_json(dest: Path, target: str, source: Path, dry: bool, report: dict) -> None:
    path = dest / target
    incoming = json.loads(source.read_text())
    current = json.loads(path.read_text()) if path.exists() else {}
    hooks = current.setdefault("hooks", {})
    added = []
    for event, groups in incoming["hooks"].items():
        existing = json.dumps(hooks.get(event, []))
        for group in groups:
            cmd = group["hooks"][0]["command"]
            if "agent_hook.py" in existing and cmd.split("agent_hook.py")[1] in existing:
                continue
            hooks.setdefault(event, []).append(group)
            added.append(event)
    if not added:
        report["already"].append(target)
        return
    if not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(current, indent=2) + "\n")
    report["patched"].append({"file": target, "added": added})


# ------------------------------------------------------------------ main

def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dest", required=True, type=Path)
    p.add_argument("--hooks", default="none", help="comma list: claude, codex, git, or none (opt-in)")
    p.add_argument("--codeowners", default="", help="owners for protected quality files: users or teams, e.g. '@acme/mobile-leads' or '@user' (never inferred)")
    p.add_argument("--runner-labels", default="ubuntu-latest",
                   help="runs-on for the quality jobs: 'ubuntu-latest' (default) or a comma list for a self-hosted runner, e.g. 'self-hosted,linux,x64,my-label'")
    p.add_argument("--repo-name", help="stable name for the Sonar key and the weekly slot (default: git remote / folder)")
    p.add_argument("--app-variant", default="devDebug", help="variant the gate builds in :app (default devDebug)")
    p.add_argument("--no-workflows", action="store_true", help="don't add .github/ (CI handled elsewhere)")
    p.add_argument("--allow-inferred", action="store_true", help="the user confirmed the mapping of a project not set up by start-android")
    p.add_argument("--staging", type=Path)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    dest = args.dest.expanduser().resolve()
    if not dest.is_dir():
        p.error(f"--dest {dest} is not a directory")
    info = detect(dest)
    if not info["settings"]:
        print(json.dumps({"detected": info, "error": "no settings.gradle.kts: not a Gradle Android project root"}, indent=2))
        return 2
    if not info["tezca"] and not args.allow_inferred:
        print(json.dumps({"detected": info, "stop": "Project not set up by start-android: confirm with the user how its modules and layers map to the Tezca rules, then re-run with --allow-inferred."}, indent=2))
        return 3

    hooks = [h.strip() for h in args.hooks.split(",") if h.strip() and h.strip() != "none"]
    unknown = set(hooks) - {"claude", "codex", "git"}
    if unknown:
        p.error(f"unknown hooks: {sorted(unknown)}")
    repo = args.repo_name or info["repo"]
    cron, cron_comment = weekly_cron(repo)
    # Never infer owners from the remote: an organization alone (@org) is not a valid code owner and GitHub
    # would silently ignore the lines. A placeholder shows up as a pending step instead.
    owners = args.codeowners.strip() or "@REPLACE-WITH-OWNER"
    labels = [l.strip() for l in args.runner_labels.split(",") if l.strip()]
    if not labels or any(not re.fullmatch(r"[A-Za-z0-9._-]+", l) for l in labels):
        p.error("--runner-labels: give runner labels separated by commas (letters, digits, '.', '_' or '-')")
    runs_on = labels[0] if len(labels) == 1 else "[" + ", ".join(labels) + "]"
    values = {"__WEEKLY_CRON__": cron, "__WEEKLY_CRON_COMMENT__": cron_comment, "__CODEOWNERS__": owners, "__RUNS_ON__": runs_on}
    flags = {"sdk"} if info["mode"] == "kmp-sdk" else {"native"}

    if args.staging and args.staging.exists() and (not args.staging.is_dir() or any(args.staging.iterdir())):
        p.error(f"--staging {args.staging} is not empty: pass a new or empty folder (nothing is ever deleted)")
    staging = args.staging or Path(tempfile.mkdtemp(prefix="tezca-quality-"))
    staging.mkdir(parents=True, exist_ok=True)
    render(staging, flags, values)

    report: dict = {"detected": info, "staging": str(staging), "dry_run": args.dry_run, "created": [], "identical": [],
                    "conflicts": [], "patched": [], "already": [], "appended": [], "manual": []}
    skip = {".github"} if args.no_workflows else set()
    if not info["buildLogic"]:
        skip.add("build-logic")
    install(staging, dest, args.dry_run, report, skip)
    merge_catalog(dest, args.dry_run, report)
    patch_build_logic(dest, args.dry_run, report)
    patch_root_build(dest, args.dry_run, report)
    append_lines(dest, ".gitignore", GITIGNORE_LINES, args.dry_run, report)
    append_lines(dest, "gradle.properties", [f"tezca.quality.appVariant={args.app_variant}", f"tezca.sonar.projectKey={repo}"], args.dry_run, report)
    update_config(dest, info, hooks, args.dry_run, report)
    if "claude" in hooks:
        merge_hooks_json(dest, ".claude/settings.json", TEMPLATES / "quality-tools/hooks/claude-settings.json", args.dry_run, report)
    if "codex" in hooks:
        merge_hooks_json(dest, ".codex/hooks.json", TEMPLATES / "quality-tools/hooks/codex-hooks.json", args.dry_run, report)
        report["manual"].append("Codex: review and trust the project hooks once with /hooks (trust is tied to the hook's hash).")
    if "git" in hooks:
        if info["git"] and not args.dry_run:
            out = subprocess.run(["bash", str(dest / "quality-tools/hooks/install-git-hooks.sh")], cwd=dest, capture_output=True, text=True)
            lines = [l for l in out.stdout.splitlines() if l.strip()]
            if out.returncode == 0 and lines and all(l.startswith("already") for l in lines):
                report["already"].append("git hooks")
            else:
                report["patched"].append({"file": "git hooks", "added": lines or [out.stderr.strip()]})
        elif not info["git"]:
            report["manual"].append("Git hooks: not a Git repository yet; run quality-tools/hooks/install-git-hooks.sh after `git init`.")

    # Follow-ups the agent must do or hand to the user.
    if not info["gradlew"]:
        report["manual"].append("No Gradle wrapper: ./quality calls ./gradlew; generate it (start-android step 1).")
    if any(w in info["workflows"] for w in ("dev.yml", "release.yml")):
        report["manual"].append("CD workflows exist: make dev.yml/release.yml ship only SHAs whose Quality run passed and drop duplicated test steps (references/ci-and-protection.md, CD).")
    if "ci.yml" in report["conflicts"] or ".github/workflows/ci.yml" in report["conflicts"]:
        report["manual"].append("An existing .github/workflows/ci.yml differs: merge it with the staged copy so there is one CI that runs ./quality ci (keep the project's extra jobs).")
    report["manual"] += [
        "Pin GitHub Actions to commit SHAs: python3 -I quality-tools/scripts/qt.py pin-actions (needs network), then review the diff.",
        "Run ./quality quick --fix once (ktlint import order depends on the base package), then ./quality check.",
        "Admin, outside the repo: SonarQube project + Tezca Mobile gate + SONAR_TOKEN secret + SONAR_HOST_URL variable; runner labels; ruleset requiring `quality / required` and code-owner review (docs/quality.md).",
    ]
    if owners == "@REPLACE-WITH-OWNER":
        report["manual"].append("CODEOWNERS has a placeholder owner: ask who owns the quality policy (a user or an @org/team, not an organization alone) and replace @REPLACE-WITH-OWNER (or re-run with --codeowners).")
    if runs_on == "ubuntu-latest":
        report["manual"].append("CI runs on GitHub-hosted ubuntu-latest. For a self-hosted runner, re-run with --runner-labels (or edit runs-on in a policy-approved PR).")
    if not info["tezca"]:
        report["manual"].append("Existing project: measure first. Create reviewed baselines (detektBaseline, ./quality architecture --baseline, lint-baseline.xml) with a remediation plan before enforcing.")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
