#!/usr/bin/env python3
"""Tezca quality tools: report normalisation and the checks that need no Gradle.

Called by the `./quality` wrapper (run it as `python3 -I quality-tools/scripts/qt.py ...`).
Standard library only. Every step writes quality-reports/<step>/result.json:

    {"schemaVersion": 1, "step", "status": PASS|FAIL|NOT_APPLICABLE|UNAVAILABLE,
     "commit", "baseSha", "scope", "tools": [{"name", "version"}], "durationSeconds",
     "summary": {...}, "findings": [{"ruleId", "severity", "status", "tool", "path", "line",
     "message", "evidence"}], "artifacts": [paths], "reason"}

UNAVAILABLE means a tool could not run or produced no report: a mandatory step that is
UNAVAILABLE fails `check`/`ci`. NOT_APPLICABLE needs a reason (e.g. "no UI change").

Subcommands:
  changed     list changed files vs the base and their categories (json)
  graph       module graph checks: B1 B3 B4 B5 B7 Q9 S5 S6
  quick       normalise detekt.xml (+ graph) into quick/result.json
  architecture normalise konsist.json + fixture tests
  tests       normalise JUnit XML of every module
  lint        normalise Android Lint XML reports
  coverage    diff coverage of changed executable lines from a JaCoCo/Kover XML
  mutation    normalise MutKt (Stryker schema) reports, score = killed/(killed+survived+no-coverage)
  snapshots   normalise Roborazzi compare output
  dependencies  Dependabot ecosystems + GitHub Actions pinned to SHAs
  policy      protected paths, lowered thresholds, new suppressions (POL1-3)
  summary     aggregate every result.json, print markdown, exit 1 on failure
  baseline-architecture   write config/quality/architecture-baseline.txt from konsist.json
  pin-actions resolve `uses: owner/repo@tag` to commit SHAs (needs network)
  clean <step> delete a step's old reports before Gradle runs, so a stale report never counts

Steps that run Gradle take --gradle-exit <code>: a non-zero exit that no FAIL finding explains
(e.g. a module that did not compile) makes the step UNAVAILABLE instead of PASS.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

SCHEMA_VERSION = 1
ROOT = Path(os.environ.get("TEZCA_PROJECT_ROOT", Path(__file__).resolve().parents[2]))
REPORTS = ROOT / "quality-reports"
SECRET_RE = re.compile(r"(?i)(token|password|secret|api[_-]?key|authorization)(\s*[:=]\s*|\s+)([^\s\"']{6,})")
GRADLE_EXIT: int | None = None     # set from --gradle-exit by main()
SOURCE_SUFFIXES = (".kt", ".kts", ".java", ".xml", ".toml", ".properties", ".pro", ".json", ".yml", ".yaml")


# ---------------------------------------------------------------- helpers

def git(*args: str, check: bool = False) -> str:
    try:
        out = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=check)
        return out.stdout.strip() if out.returncode == 0 else ""
    except FileNotFoundError:
        return ""


def redact(text: str) -> str:
    return SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}***", text or "")


def rel(path: str | Path) -> str:
    p = str(path)
    root = str(ROOT.resolve())
    return p[len(root) + 1:] if p.startswith(root + "/") else p


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def rules_catalog() -> dict:
    return load_json(ROOT / "config/quality/rules.json", {"rules": [], "detektRuleMap": {}})


def thresholds() -> dict:
    return load_json(ROOT / "config/quality/thresholds.json", {})


def base_sha(explicit: str | None = None) -> str:
    """Merge-base with the target branch: TEZCA_BASE_REF, GITHUB_BASE_REF, origin/main, main."""
    candidates = [explicit, os.environ.get("TEZCA_BASE_REF"), os.environ.get("GITHUB_BASE_REF")]
    candidates = [c for c in candidates if c]
    expanded = []
    for c in candidates:
        expanded += [c, f"origin/{c}"]
    expanded += ["origin/main", "main", "origin/master", "master"]
    for ref in expanded:
        sha = git("merge-base", "HEAD", ref)
        if sha:
            return sha
    return ""


def changed_files(base: str) -> list[str]:
    files: set[str] = set()
    if base:
        files.update(filter(None, git("diff", "--name-only", f"{base}...HEAD").splitlines()))
    files.update(filter(None, git("diff", "--name-only", "HEAD").splitlines()))           # unstaged + staged
    files.update(filter(None, git("ls-files", "--others", "--exclude-standard").splitlines()))  # untracked
    return sorted(f for f in files if not f.startswith("quality-reports/"))


def excluded_from_lint(path: str) -> bool:
    """Same exclusions as the detekt run (quality-tools/build.gradle.kts)."""
    parts = path.split("/")
    return any(p in ("build", ".gradle", "quality-tools", "quality-reports", "generated", ".claude", ".agents") for p in parts)


def categorize(path: str) -> set[str]:
    cats: set[str] = set()
    if matches_protected(path):
        cats.add("policy")
    if "/src/test/" in path or "/src/androidTest/" in path:
        cats.add("test")
    elif "/src/main/" in path:
        cats.add("source")
        if path.endswith(".kt") and ("/presentation/" in path or "/ui/" in path or "Screen" in path):
            cats.add("ui")
        if "/res/" in path:
            cats.add("ui")
    if path.endswith((".gradle.kts", ".toml", ".properties")) or path.startswith("build-logic/"):
        cats.add("build")
    if path.startswith(".github/"):
        cats.add("ci")
    return cats


def protected_globs() -> list[str]:
    f = ROOT / "config/quality/protected-paths.txt"
    if not f.exists():
        return []
    return [l.strip() for l in f.read_text().splitlines() if l.strip() and not l.startswith("#")]


def matches_protected(path: str) -> bool:
    for g in protected_globs():
        if fnmatch.fnmatch(path, g) or (g.startswith("**/") and fnmatch.fnmatch(path, g[3:])):
            return True
    return False


def module_of(path: str) -> str | None:
    """`feature/orders/src/main/...` -> `:feature:orders`."""
    if "/src/" not in path:
        return None
    return ":" + path.split("/src/", 1)[0].replace("/", ":")


def write_result(step: str, status: str, findings: list[dict], *, tools=None, summary=None,
                 artifacts=None, reason: str = "", scope: str = "", started: float | None = None,
                 base: str = "") -> dict:
    if GRADLE_EXIT not in (None, 0) and status != "UNAVAILABLE" and not (status == "FAIL" and any(f.get("status") == "FAIL" for f in findings)):
        status = "UNAVAILABLE"
        reason = (f"Gradle exited with {GRADLE_EXIT} and no finding explains it (a module may not have compiled, or a task "
                  "crashed): reports may be partial. Read the Gradle output above." + (f" Before that: {reason}" if reason else ""))
    result = {
        "schemaVersion": SCHEMA_VERSION,
        "step": step,
        "status": status,
        "commit": git("rev-parse", "HEAD"),
        "baseSha": base,
        "scope": scope,
        "tools": tools or [],
        "durationSeconds": round(time.time() - started, 1) if started else None,
        "summary": summary or {},
        "findings": [{**f, "message": redact(f.get("message", "")), "evidence": redact(f.get("evidence", ""))} for f in findings],
        "artifacts": [rel(a) for a in (artifacts or [])],
        "reason": reason,
    }
    out = REPORTS / step / "result.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def enforced(rule_id: str) -> bool:
    for r in rules_catalog().get("rules", []):
        if r["id"] == rule_id:
            return bool(r.get("enforce"))
    return True


def finding(rule_id, path, line, message, tool, severity=None, evidence="", status=None) -> dict:
    sev = severity or next((r["severity"] for r in rules_catalog().get("rules", []) if r["id"] == rule_id), "P2")
    return {"ruleId": rule_id, "severity": sev, "status": status or ("FAIL" if enforced(rule_id) else "WARN"),
            "tool": tool, "path": rel(path) if path else "", "line": int(line or 0), "message": message, "evidence": evidence}


def status_of(findings: list[dict]) -> str:
    return "FAIL" if any(f["status"] == "FAIL" for f in findings) else "PASS"


def emit(result: dict) -> int:
    print(json.dumps({k: result[k] for k in ("step", "status", "summary", "reason")}, ensure_ascii=False))
    for f in result["findings"][:200]:
        if f["status"] in ("FAIL", "WARN"):
            loc = f"{f['path']}:{f['line']}" if f["path"] else ""
            print(f"  [{f['ruleId']}] {f['status']} {loc} {f['message']}")
    return 0 if result["status"] in ("PASS", "NOT_APPLICABLE") else 1


# ---------------------------------------------------------------- changed

def cmd_changed(args) -> int:
    base = base_sha(args.base)
    files = changed_files(base)
    cats: dict[str, list[str]] = {}
    for f in files:
        for c in categorize(f):
            cats.setdefault(c, []).append(f)
    modules = sorted({m for f in files if (m := module_of(f)) and "/src/main/" in f})
    out = {"baseSha": base, "files": files, "categories": cats, "modules": modules,
           "kotlin": [f for f in files if f.endswith((".kt", ".kts")) and (ROOT / f).exists() and not excluded_from_lint(f)]}
    print(json.dumps(out, indent=2))
    return 0


# ---------------------------------------------------------------- graph

INCLUDE_CALL_RE = re.compile(r'\binclude\(([^)]*)\)')       # include(":a") and include(":a", ":b")
MODULE_PATH_RE = re.compile(r'"(:[^"]+)"')


def included_modules(settings_text: str) -> list[str]:
    text = re.sub(r"/\*.*?\*/", "", settings_text, flags=re.S)          # commented-out includes don't count
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    return list(dict.fromkeys(m for call in INCLUDE_CALL_RE.findall(text) for m in MODULE_PATH_RE.findall(call)))
PROJECT_DEP_RE = re.compile(r'(\w+)\(\s*project\(\s*"(:[^"]+)"\s*\)\s*\)')
TYPESAFE_DEP_RE = re.compile(r'(\w+)\(\s*projects\.([A-Za-z0-9_.]+)\s*\)')
HARDCODED_COORD_RE = re.compile(r'(implementation|api|ksp|kapt|testImplementation|debugImplementation|compileOnly|runtimeOnly)\(\s*"[\w.\-]+:[\w.\-]+:[\w.\-+]+"\s*\)')


def typesafe_to_path(accessor: str, modules: list[str]) -> str:
    """`feature.userProfile` -> `:feature:user-profile` (matched against settings includes)."""
    flat = accessor.replace(".", ":").lower()
    for m in modules:
        if m.replace("-", "").replace("_", "").lower() == ":" + flat.replace("-", "").replace("_", ""):
            return m
    return ":" + accessor.replace(".", ":")


def module_graph() -> tuple[list[str], dict[str, set[str]], list[dict]]:
    settings = ROOT / "settings.gradle.kts"
    modules = included_modules(settings.read_text()) if settings.exists() else []
    edges: dict[str, set[str]] = {m: set() for m in modules}
    findings: list[dict] = []
    for m in modules:
        script = ROOT / m.strip(":").replace(":", "/") / "build.gradle.kts"
        if not script.exists():
            continue
        text = script.read_text()
        for no, line in enumerate(text.splitlines(), 1):
            code = line.split("//", 1)[0]
            for _, target in PROJECT_DEP_RE.findall(code):
                edges[m].add(target)
            for _, acc in TYPESAFE_DEP_RE.findall(code):
                edges[m].add(typesafe_to_path(acc, modules))
            if re.search(r"\bkapt\b|kotlin-kapt", code):
                findings.append(finding("B1", script, no, f"{m} uses kapt: use ksp.", "graph"))
            if re.search(r"(dataBinding|viewBinding)\s*=\s*true", code):
                findings.append(finding("B3", script, no, f"{m} enables data/view binding in a Compose project.", "graph"))
            if HARDCODED_COORD_RE.search(code):
                findings.append(finding("B4", script, no, f"{m} declares a dependency version inline: use libs.versions.toml.", "graph", evidence=code.strip()))
        if m == ":app" and re.search(r"release\s*\{[^}]*isMinifyEnabled\s*=\s*false", text, re.S):
            findings.append(finding("B7", script, 0, ":app release build is not minified.", "graph"))
    # Feature -> feature (B5), core -> feature/app (S5)
    for src, targets in edges.items():
        for t in targets:
            if src.startswith(":feature:") and t.startswith(":feature:"):
                findings.append(finding("B5", ROOT / src.strip(":").replace(":", "/") / "build.gradle.kts", 0, f"{src} depends on {t}: features are independent (callbacks through :app).", "graph"))
            if src.startswith(":core:") and (t.startswith(":feature:") or t == ":app"):
                findings.append(finding("S5", ROOT / src.strip(":").replace(":", "/") / "build.gradle.kts", 0, f"{src} depends on {t}: core never depends on features or the app.", "graph"))
    # Cycles (S6)
    seen, stack, cycles = set(), [], []

    def visit(n: str) -> None:
        if n in stack:
            cycles.append(stack[stack.index(n):] + [n])
            return
        if n in seen:
            return
        seen.add(n)
        stack.append(n)
        for t in sorted(edges.get(n, ())):
            visit(t)
        stack.pop()

    for n in sorted(edges):
        visit(n)
    for c in cycles:
        findings.append(finding("S6", ROOT / "settings.gradle.kts", 0, "Module cycle: " + " -> ".join(c), "graph"))
    # Q9: cleartext traffic, committed secrets
    for manifest in ROOT.glob("**/src/main/AndroidManifest.xml"):
        if "/build/" in str(manifest):
            continue
        if 'usesCleartextTraffic="true"' in manifest.read_text():
            findings.append(finding("Q9", manifest, 0, "usesCleartextTraffic=\"true\": use HTTPS only.", "graph"))
    tracked = git("ls-files").splitlines()
    for f in tracked:
        name = f.rsplit("/", 1)[-1]
        if name.endswith((".jks", ".keystore")) or name in ("google-services.json", "service-account.json") or name.endswith("-service-account.json"):
            findings.append(finding("Q9", f, 0, f"{f} is committed: keep keystores and service credentials out of Git.", "graph"))
    return modules, edges, findings


def cmd_graph(args) -> int:
    started = time.time()
    modules, edges, findings = module_graph()
    if not modules:
        return emit(write_result("graph", "UNAVAILABLE", [], reason="settings.gradle.kts has no include(...) entries", started=started))
    summary = {"modules": len(modules), "edges": sum(len(v) for v in edges.values())}
    return emit(write_result("graph", status_of(findings), findings, tools=[{"name": "qt-graph", "version": str(SCHEMA_VERSION)}],
                             summary=summary, started=started))


# ---------------------------------------------------------------- detekt (quick)

def parse_checkstyle(xml_path: Path, tool: str, rule_map: dict[str, str], default_rule: str) -> list[dict]:
    findings = []
    root = ET.parse(xml_path).getroot()
    for file_el in root.iter("file"):
        for err in file_el.iter("error"):
            source = err.get("source", "")               # detekt.HardcodedDispatcher / detekt.ImportOrdering
            name = source.split(".")[-1]
            msg = err.get("message", "")
            m = re.match(r"\[([A-Z]+\d*)\]", msg)
            rule_id = m.group(1) if m else rule_map.get(name) or default_rule
            findings.append(finding(rule_id, file_el.get("name", ""), err.get("line", 0), f"{name}: {msg}", tool))
    return findings


FORMATTING_RULES = {
    "ImportOrdering", "ArgumentListWrapping", "Wrapping", "NoEmptyClassBody", "Indentation", "MaximumLineLength",
    "TrailingCommaOnCallSite", "TrailingCommaOnDeclarationSite", "NoWildcardImports", "NoUnusedImports",
    "ParameterListWrapping", "MultiLineIfElse", "NoMultipleSpaces", "SpacingAroundCurly", "FinalNewline",
    "NoBlankLineBeforeRbrace", "NoConsecutiveBlankLines", "ChainWrapping", "CommentSpacing", "FunctionSignature",
}


def cmd_quick(args) -> int:
    started = time.time()
    report = REPORTS / "quick" / "detekt.xml"
    _, _, graph_findings = module_graph()
    if not report.exists():
        return emit(write_result("quick", "UNAVAILABLE", graph_findings, reason="detekt produced no report (did quality-tools build fail?)", started=started))
    rule_map = rules_catalog().get("detektRuleMap", {})
    detekt = parse_checkstyle(report, "detekt", rule_map, "DETEKT")
    for f in detekt:
        if f["ruleId"] == "DETEKT" and f["message"].split(":", 1)[0] in FORMATTING_RULES:
            f["ruleId"] = "FMT"
    findings = graph_findings + detekt
    summary = {"detekt": len(detekt), "graph": len(graph_findings),
               "byRule": {r: sum(1 for f in findings if f["ruleId"] == r) for r in sorted({f["ruleId"] for f in findings})}}
    return emit(write_result("quick", status_of(findings), findings, summary=summary, artifacts=[report, REPORTS / "quick/detekt.sarif"],
                             tools=[{"name": "detekt", "version": catalog_version("detekt")}, {"name": "qt-graph", "version": str(SCHEMA_VERSION)}],
                             started=started, scope=args.scope or "project"))


def catalog_version(key: str) -> str:
    toml = ROOT / "gradle/libs.versions.toml"
    if toml.exists():
        m = re.search(rf'^{re.escape(key)}\s*=\s*"([^"]+)"', toml.read_text(), re.M)
        if m:
            return m.group(1)
    return "unknown"


# ---------------------------------------------------------------- architecture

def junit_results(paths: list[Path]) -> tuple[int, int, int, list[dict]]:
    total = failed = skipped = 0
    failures = []
    for xml_path in paths:
        try:
            root = ET.parse(xml_path).getroot()
        except ET.ParseError:
            continue
        for case in root.iter("testcase"):
            total += 1
            if case.find("skipped") is not None:
                skipped += 1
            problem = case.find("failure") if case.find("failure") is not None else case.find("error")
            if problem is not None:
                failed += 1
                failures.append({"class": case.get("classname", ""), "name": case.get("name", ""),
                                 "message": (problem.get("message") or problem.text or "")[:2000], "file": str(xml_path)})
    return total, failed, skipped, failures


def cmd_architecture(args) -> int:
    started = time.time()
    data = load_json(REPORTS / "architecture/konsist.json")
    fixture_xml = list((ROOT / "quality-tools").glob("*/build/test-results/test/*.xml"))
    total, failed, _, failures = junit_results([p for p in fixture_xml if "Fixture" in p.name])
    findings: list[dict] = []
    for f in failures:
        findings.append(finding("POL1", "quality-tools", 0, f"Validator self-test failed ({f['class']}.{f['name']}): the gate itself is broken.", "fixtures", severity="P0", evidence=f["message"]))
    if data is None:
        return emit(write_result("architecture", "UNAVAILABLE", findings, reason="konsist.json missing: the architecture tests did not run", started=started))
    for v in data.get("violations", []):
        st = "BASELINED" if v.get("baselined") else None
        findings.append(finding(v["rule"], v["path"], v.get("line", 0), v["message"], "konsist", evidence=v.get("symbol", ""), status=st))
    summary = {"violations": sum(1 for f in findings if f["status"] == "FAIL"), "warnings": sum(1 for f in findings if f["status"] == "WARN"),
               "baselined": sum(1 for f in findings if f["status"] == "BASELINED"), "fixtureTests": total}
    return emit(write_result("architecture", status_of(findings), findings, summary=summary, started=started,
                             tools=[{"name": "konsist", "version": catalog_version("konsist")}],
                             artifacts=[REPORTS / "architecture/konsist.json"]))


def cmd_baseline_architecture(args) -> int:
    data = load_json(REPORTS / "architecture/konsist.json", {"violations": []})
    target = ROOT / "config/quality/architecture-baseline.txt"
    header = [l for l in (target.read_text().splitlines() if target.exists() else []) if l.startswith("#")]
    keys = sorted({f"{v['rule']}\t{v['path']}\t{v['symbol']}" for v in data["violations"]})
    target.write_text("\n".join(header + keys) + "\n")
    print(f"{len(keys)} violation(s) written to {rel(target)}: review them and add a remediation plan before committing.")
    return 0


# ---------------------------------------------------------------- tests / lint

def cmd_tests(args) -> int:
    started = time.time()
    xmls = [p for p in ROOT.glob("**/build/test-results/**/*.xml") if "/quality-tools/" not in str(p)]
    if not xmls:
        return emit(write_result("test", "UNAVAILABLE", [], reason="no JUnit XML found: did the Gradle test tasks run?", started=started))
    total, failed, skipped, failures = junit_results(xmls)
    findings = [finding("TEST", f["file"], 0, f"{f['class']}.{f['name']}: {f['message'].splitlines()[0] if f['message'] else 'failed'}", "junit", evidence=f["message"]) for f in failures]
    if total == 0:
        return emit(write_result("test", "FAIL", [finding("TEST", "", 0, "No tests were executed.", "junit")], started=started))
    return emit(write_result("test", status_of(findings), findings, summary={"tests": total, "failed": failed, "skipped": skipped},
                             tools=[{"name": "junit", "version": "4"}], started=started, artifacts=xmls[:50]))


def cmd_lint(args) -> int:
    started = time.time()
    xmls = [p for p in ROOT.glob("**/build/reports/lint-results-*.xml") if "/quality-tools/" not in str(p)]
    if not xmls:
        return emit(write_result("lint", "UNAVAILABLE", [], reason="no Android Lint XML report found", started=started))
    findings = []
    for x in xmls:
        for issue in ET.parse(x).getroot().iter("issue"):
            sev = issue.get("severity", "")
            if sev not in ("Error", "Fatal"):
                continue
            loc = issue.find("location")
            rid = "B6" if issue.get("id") == "ExpiredTargetSdkVersion" else ("Q4" if issue.get("id") in ("HardcodedText", "MissingTranslation") else "LINT")
            findings.append(finding(rid, loc.get("file", "") if loc is not None else "", loc.get("line", 0) if loc is not None else 0,
                                    f"{issue.get('id')}: {issue.get('message')}", "android-lint"))
    return emit(write_result("lint", status_of(findings), findings, summary={"errors": len(findings), "reports": len(xmls)},
                             tools=[{"name": "android-lint", "version": catalog_version("agp")}], started=started, artifacts=xmls))


# ---------------------------------------------------------------- coverage

def changed_lines(base: str) -> dict[str, set[int]]:
    """Added/modified line numbers per file in HEAD (plus working tree) relative to base."""
    out: dict[str, set[int]] = {}
    diff = git("diff", "-U0", "--no-color", base) if base else ""
    current = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@") and current:
            m = re.search(r"\+(\d+)(?:,(\d+))?", line)
            if m:
                start, count = int(m.group(1)), int(m.group(2) or 1)
                out.setdefault(current, set()).update(range(start, start + count))
    for untracked in git("ls-files", "--others", "--exclude-standard").splitlines():
        p = ROOT / untracked
        if p.suffix == ".kt" and p.exists():
            out[untracked] = set(range(1, len(p.read_text(errors="ignore").splitlines()) + 1))
    return out


def jacoco_lines(xml_path: Path) -> dict[str, dict[int, bool]]:
    """`package/File.kt` -> {line: covered} for executable lines (mi/ci counts)."""
    result: dict[str, dict[int, bool]] = {}
    root = ET.parse(xml_path).getroot()
    for pkg in root.iter("package"):
        pname = pkg.get("name", "")
        for sf in pkg.iter("sourcefile"):
            key = f"{pname}/{sf.get('name')}" if pname else sf.get("name", "")
            lines = result.setdefault(key, {})
            for ln in sf.iter("line"):
                nr, mi, ci = int(ln.get("nr", 0)), int(ln.get("mi", 0)), int(ln.get("ci", 0))
                if mi + ci > 0:
                    lines[nr] = lines.get(nr, False) or ci > 0
    return result


def cmd_coverage(args) -> int:
    started = time.time()
    xml_path = Path(args.xml) if args.xml else REPORTS / "coverage/coverage.xml"
    base = base_sha(args.base)
    limit = float(args.min if args.min is not None else thresholds().get("coverage", {}).get("diffMinPercent", 70))
    if not xml_path.exists():
        return emit(write_result("coverage", "UNAVAILABLE", [], reason=f"coverage XML not found: {rel(xml_path)}", started=started, base=base))
    lines = jacoco_lines(xml_path)
    covered_global = sum(1 for f in lines.values() for c in f.values() if c)
    total_global = sum(len(f) for f in lines.values())
    if args.full or not base:
        pct = 100.0 * covered_global / total_global if total_global else 0.0
        return emit(write_result("coverage", "PASS", [], summary={"globalPercent": round(pct, 1), "lines": total_global, "informational": True},
                                 reason="global coverage is informational; the gate is diff coverage" + ("" if base else " (no base: diff not computed)"),
                                 tools=[{"name": "kover", "version": catalog_version("kover")}], started=started, artifacts=[xml_path], scope="global", base=base))
    diff = changed_lines(base)
    executable = covered = 0
    findings = []
    for path, nrs in diff.items():
        if not path.endswith(".kt") or "/src/main/" not in path:
            continue
        sub = path.split("/src/main/", 1)[1]
        sub = sub.split("/", 1)[1] if "/" in sub else sub              # drop kotlin/ or java/
        file_lines = lines.get(sub)
        if file_lines is None:
            continue                                                    # file not measured (excluded or generated)
        exe = [n for n in nrs if n in file_lines]
        miss = sorted(n for n in exe if not file_lines[n])
        executable += len(exe)
        covered += len(exe) - len(miss)
        if miss:
            findings.append({"ruleId": "COV", "severity": "P1", "status": "INFO", "tool": "kover", "path": path, "line": miss[0],
                             "message": f"{len(miss)} changed executable line(s) not covered: {miss[:20]}", "evidence": ""})
    if executable == 0:
        return emit(write_result("coverage", "NOT_APPLICABLE", findings, reason="no changed executable lines in measured sources",
                                 summary={"changedExecutableLines": 0, "globalPercent": round(100.0 * covered_global / total_global, 1) if total_global else None},
                                 started=started, base=base, scope="diff", artifacts=[xml_path]))
    pct = 100.0 * covered / executable
    ok = pct + 1e-9 >= limit
    if not ok:
        findings.insert(0, finding("COV", "", 0, f"Diff coverage {pct:.1f}% < {limit:.0f}% ({covered}/{executable} changed executable lines).", "kover"))
    status = "PASS" if ok or not thresholds().get("coverage", {}).get("enforceDiff", True) else "FAIL"
    return emit(write_result("coverage", status, findings, summary={"diffPercent": round(pct, 1), "threshold": limit, "changedExecutableLines": executable, "covered": covered},
                             tools=[{"name": "kover", "version": catalog_version("kover")}], started=started, base=base, scope="diff", artifacts=[xml_path]))


# ---------------------------------------------------------------- mutation

def cmd_mutation(args) -> int:
    started = time.time()
    reports = [p for p in ROOT.glob("**/build/reports/mutkt/mutation-report.json") if "/quality-tools/" not in str(p)]
    cfg = thresholds().get("mutation", {})
    limit = float(cfg.get("minScorePercent", 60))
    if args.not_applicable:
        return emit(write_result("mutation", "NOT_APPLICABLE", [], reason=args.not_applicable, started=started))
    if not reports:
        return emit(write_result("mutation", "UNAVAILABLE", [], reason="no MutKt report: the mutkt task did not run or is incompatible (escalate; do not swap tools)", started=started))
    counts = {"Killed": 0, "Survived": 0, "NoCoverage": 0, "Timeout": 0, "RuntimeError": 0, "CompileError": 0, "Ignored": 0}
    findings = []
    for rep in reports:
        data = load_json(rep, {})
        for path, f in (data.get("files") or {}).items():
            for m in f.get("mutants", []):
                st = m.get("status", "")
                counts[st] = counts.get(st, 0) + 1
                if st in ("Survived", "NoCoverage"):
                    loc = (m.get("location") or {}).get("start", {})
                    findings.append({"ruleId": "MUT", "severity": "P1", "status": "INFO", "tool": "mutkt", "path": path, "line": loc.get("line", 0),
                                     "message": f"{st}: {m.get('mutatorName', '')} {m.get('description', '')}".strip(), "evidence": m.get("replacement", "")})
    denominator = counts["Killed"] + counts["Survived"] + counts["NoCoverage"]
    incomplete = counts["Timeout"] + counts["RuntimeError"] + counts["CompileError"]
    if denominator == 0:
        return emit(write_result("mutation", "NOT_APPLICABLE", findings, reason="no mutants generated for the scope (not 100%)",
                                 summary={**counts, "reports": len(reports)}, started=started))
    score = 100.0 * counts["Killed"] / denominator
    ok = score + 1e-9 >= limit
    if not ok:
        findings.insert(0, finding("MUT", "", 0, f"Mutation score {score:.1f}% < {limit:.0f}% (killed {counts['Killed']} / {denominator}).", "mutkt"))
    status = "FAIL" if (not ok and cfg.get("enforce", False)) else "PASS"
    reason = "" if cfg.get("enforce", False) else "measure-first: mutation threshold reported, not enforced until approved"
    return emit(write_result("mutation", status, findings, reason=reason,
                             summary={**counts, "scorePercent": round(score, 1), "threshold": limit, "incomplete": incomplete,
                                      "formula": "killed/(killed+survived+no-coverage)", "reports": len(reports)},
                             tools=[{"name": "mutkt", "version": catalog_version("mutkt")}], started=started, artifacts=reports))


# ---------------------------------------------------------------- snapshots

def snapshot_test_modules() -> list[str]:
    """Modules whose JVM tests call captureRoboImage (the Roborazzi snapshot API)."""
    modules = set()
    for path in ROOT.glob("**/src/test/**/*.kt"):
        r = rel(path)
        if r.startswith(("quality-tools/", "build-logic/")) or "/build/" in r:
            continue
        try:
            if "captureRoboImage" in path.read_text(encoding="utf-8", errors="ignore"):
                modules.add(module_of(r) or r)
        except OSError:
            continue
    return sorted(modules)


def cmd_snapshots(args) -> int:
    started = time.time()
    if args.not_applicable:
        return emit(write_result("snapshots", "NOT_APPLICABLE", [], reason=args.not_applicable, started=started))
    tools = [{"name": "roborazzi", "version": catalog_version("roborazzi")}]
    results = [p for p in ROOT.glob("**/build/test-results/roborazzi/results-summary.json") if "/quality-tools/" not in str(p)]
    compare_dirs = [p for p in ROOT.glob("**/build/outputs/roborazzi") if p.is_dir()]
    if not results and not compare_dirs:
        if not snapshot_test_modules():
            # Not a broken tool: the project has no snapshot test yet (e.g. a fresh project with no screen).
            miss = finding("SNAP", "", 0, "UI changed but the project has no snapshot test (captureRoboImage) yet. Add one for the "
                                          "screen or component you changed (add-tests, Snapshots section) and record its golden.",
                           "roborazzi", status="WARN")
            return emit(write_result("snapshots", "PASS", [miss], summary={"snapshots": 0, "snapshotTestModules": 0},
                                     reason="no snapshot tests in the project yet: nothing to compare", tools=tools, started=started))
        return emit(write_result("snapshots", "UNAVAILABLE", [], reason="no Roborazzi output although snapshot tests exist: did verifyRoborazzi run?", started=started))
    findings, changed, total = [], 0, 0
    for r in results:
        data = load_json(r, {})
        for item in (data.get("results") or []):
            total += 1
            if item.get("type") in ("changed", "added"):
                changed += 1
                findings.append(finding("SNAP", item.get("golden_file_path", ""), 0,
                                        f"Snapshot {item.get('type')}: {Path(item.get('golden_file_path', '')).name}. Review the diff; record only with human approval (./quality snapshots --record).",
                                        "roborazzi", evidence=item.get("compare_file_path", "")))
    diffs = [p for d in compare_dirs for p in d.glob("**/*_compare.png")]
    enforce = thresholds().get("snapshots", {}).get("enforce", True)
    if not enforce:
        for f in findings:
            f["status"] = "WARN"
    return emit(write_result("snapshots", status_of(findings), findings, summary={"snapshots": total, "changed": changed, "diffImages": len(diffs)},
                             tools=tools, started=started, artifacts=diffs[:100],
                             reason="" if enforce else "snapshots.enforce is false: changes are reported, not blocking"))


# ---------------------------------------------------------------- dependencies

USES_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)", re.M)


def cmd_dependencies(args) -> int:
    started = time.time()
    findings = []
    dep = ROOT / ".github/dependabot.yml"
    if not dep.exists():
        findings.append(finding("DEP", dep, 0, "No .github/dependabot.yml: Gradle and GitHub Actions updates are not tracked.", "qt"))
    else:
        text = dep.read_text()
        for eco in ("gradle", "github-actions"):
            if not re.search(rf'package-ecosystem:\s*"?{eco}"?', text):
                findings.append(finding("DEP", dep, 0, f"dependabot.yml has no {eco} ecosystem.", "qt"))
    for wf in sorted((ROOT / ".github/workflows").glob("*.y*ml")):
        for m in USES_RE.finditer(wf.read_text()):
            ref = m.group(1)
            if ref.startswith("./") or ref.startswith("docker://"):
                continue
            version = ref.split("@", 1)[1] if "@" in ref else ""
            if not re.fullmatch(r"[0-9a-f]{40}", version):
                line = wf.read_text()[:m.start()].count("\n") + 1
                findings.append(finding("DEP", wf, line, f"{ref} is not pinned to a commit SHA (run: python3 -I quality-tools/scripts/qt.py pin-actions).", "qt"))
    toml = ROOT / "gradle/libs.versions.toml"
    if not toml.exists():
        findings.append(finding("DEP", toml, 0, "No version catalog: versions can't be audited in one place.", "qt"))
    return emit(write_result("dependencies", status_of(findings), findings, tools=[{"name": "qt-deps", "version": str(SCHEMA_VERSION)}], started=started))


def cmd_pin_actions(args) -> int:
    changed = 0
    for wf in sorted((ROOT / ".github/workflows").glob("*.y*ml")):
        text = wf.read_text()

        def repl(m: re.Match) -> str:
            nonlocal changed
            ref = m.group(2)
            if "@" not in ref or re.fullmatch(r".*@[0-9a-f]{40}", ref) or ref.startswith("./"):
                return m.group(0)
            action, tag = ref.rsplit("@", 1)
            repo = "/".join(action.split("/")[:2])
            out = subprocess.run(["git", "ls-remote", f"https://github.com/{repo}", f"refs/tags/{tag}^{{}}", f"refs/tags/{tag}", f"refs/heads/{tag}"],
                                 capture_output=True, text=True)
            shas = [l.split()[0] for l in out.stdout.splitlines() if l.strip()]
            peeled = [l.split()[0] for l in out.stdout.splitlines() if l.endswith("^{}")]
            sha = (peeled or shas or [None])[0]
            if not sha:
                print(f"! could not resolve {ref}", file=sys.stderr)
                return m.group(0)
            changed += 1
            return f"{m.group(1)}{action}@{sha} # {tag}"

        new = re.sub(r"^(\s*-?\s*uses:\s*)([^\s#]+)(?:\s*#.*)?$", repl, text, flags=re.M)
        if new != text:
            wf.write_text(new)
    print(f"{changed} action reference(s) pinned. Review the diff: these SHAs are now the reviewed versions.")
    return 0


# ---------------------------------------------------------------- policy

SUPPRESSION_RE = re.compile(r"@Suppress(Lint)?\(|ktlint-disable|detekt:disable|tools:ignore=|@file:Suppress")


def cmd_policy(args) -> int:
    started = time.time()
    base = base_sha(args.base)
    if not base:
        return emit(write_result("policy", "NOT_APPLICABLE", [], reason="no base commit to compare with (first commit or shallow clone)", started=started))
    approved = args.approved or os.environ.get("TEZCA_POLICY_APPROVED") == "true"
    findings = []
    files = [f for f in git("diff", "--name-only", f"{base}...HEAD").splitlines() if f]
    files += [f for f in git("diff", "--name-only", "HEAD").splitlines() if f and f not in files]
    for f in files:
        if matches_protected(f):
            findings.append(finding("POL1", f, 0, f"Protected quality file changed: {f}. Needs CODEOWNERS review + label quality-policy-approved.", "qt",
                                    status="APPROVED" if approved else None))
    # POL2: thresholds lowered / rules disabled
    old = git("show", f"{base}:config/quality/thresholds.json")
    if old:
        try:
            before, after = json.loads(old), thresholds()
            for section, key in (("coverage", "diffMinPercent"), ("mutation", "minScorePercent"), ("sonar", "newCodeCoveragePercent")):
                b, a = before.get(section, {}).get(key), after.get(section, {}).get(key)
                if isinstance(b, (int, float)) and isinstance(a, (int, float)) and a < b:
                    findings.append(finding("POL2", "config/quality/thresholds.json", 0, f"{section}.{key} lowered {b} -> {a}.", "qt", status="APPROVED" if approved else None))
            for section, key in (("coverage", "enforceDiff"), ("snapshots", "enforce"), ("mutation", "enforce")):
                if before.get(section, {}).get(key) is True and after.get(section, {}).get(key) is False:
                    findings.append(finding("POL2", "config/quality/thresholds.json", 0, f"{section}.{key} turned off.", "qt", status="APPROVED" if approved else None))
        except ValueError:
            findings.append(finding("POL2", "config/quality/thresholds.json", 0, "thresholds.json is not valid JSON.", "qt"))
    old_rules = git("show", f"{base}:config/quality/rules.json")
    if old_rules:
        try:
            was = {r["id"]: r.get("enforce") for r in json.loads(old_rules).get("rules", [])}
            for r in rules_catalog().get("rules", []):
                if was.get(r["id"]) is True and not r.get("enforce"):
                    findings.append(finding("POL2", "config/quality/rules.json", 0, f"Rule {r['id']} no longer enforced.", "qt", status="APPROVED" if approved else None))
            removed = set(was) - {r["id"] for r in rules_catalog().get("rules", [])}
            for rid in sorted(removed):
                findings.append(finding("POL2", "config/quality/rules.json", 0, f"Rule {rid} removed from the catalog.", "qt", status="APPROVED" if approved else None))
        except ValueError:
            pass
    # POL3: new suppressions in added lines
    diff = git("diff", "-U0", "--no-color", base)
    current = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and not line.startswith("+++") and current and SUPPRESSION_RE.search(line):
            findings.append(finding("POL3", current, 0, f"New suppression: {line[1:].strip()[:160]}", "qt", status="APPROVED" if approved else None))
    return emit(write_result("policy", status_of(findings), findings, summary={"approved": approved, "changedFiles": len(files)},
                             started=started, base=base, tools=[{"name": "qt-policy", "version": str(SCHEMA_VERSION)}]))


# ---------------------------------------------------------------- summary

def cmd_summary(args) -> int:
    steps = args.steps.split(",") if args.steps else []
    rows, failed = [], False
    for step in steps:
        data = load_json(REPORTS / step / "result.json")
        if data is None:
            rows.append((step, "UNAVAILABLE", "step did not run"))
            failed = True
            continue
        status = data["status"]
        if status in ("FAIL", "UNAVAILABLE"):
            failed = True
        detail = data.get("reason") or ", ".join(f"{k}={v}" for k, v in list((data.get("summary") or {}).items())[:4] if not isinstance(v, dict))
        rows.append((step, status, detail))
    md = ["| Step | Status | Detail |", "|---|---|---|"] + [f"| {s} | {st} | {d} |" for s, st, d in rows]
    text = "\n".join(md)
    (REPORTS / "summary.md").parent.mkdir(parents=True, exist_ok=True)
    (REPORTS / "summary.md").write_text(text + "\n")
    (REPORTS / "summary.json").write_text(json.dumps({"schemaVersion": SCHEMA_VERSION, "commit": git("rev-parse", "HEAD"),
                                                       "steps": [{"step": s, "status": st, "detail": d} for s, st, d in rows],
                                                       "status": "FAIL" if failed else "PASS"}, indent=2) + "\n")
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write("## Tezca quality\n\n" + text + "\n")
    return 1 if failed else 0


# ---------------------------------------------------------------- clean

def cmd_clean(args) -> int:
    """Delete a step's previous reports so a module that fails before writing one can't be read as green."""
    app = lambda pattern: [p for p in ROOT.glob(pattern) if "/quality-tools/" not in str(p)]
    targets = {
        "quick": lambda: [REPORTS / "quick/detekt.xml", REPORTS / "quick/detekt.sarif"],
        "architecture": lambda: [REPORTS / "architecture/konsist.json", *(ROOT / "quality-tools").glob("*/build/test-results/test/*.xml")],
        "test": lambda: [p for p in app("**/build/test-results/**/*.xml")],
        "lint": lambda: app("**/build/reports/lint-results-*.xml"),
        "coverage": lambda: [REPORTS / "coverage/coverage.xml"],
        "mutation": lambda: app("**/build/reports/mutkt/mutation-report.json"),
        "snapshots": lambda: [*app("**/build/test-results/roborazzi/results-summary.json"), *app("**/build/outputs/roborazzi/**/*_compare.png")],
    }[args.step]()
    for p in targets:
        try:
            if p.is_file():
                p.unlink()
        except OSError as e:
            print(f"quality: could not delete old report {rel(p)}: {e}", file=sys.stderr)
            return 1
    return 0


# ---------------------------------------------------------------- main

def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("changed", "graph", "architecture", "tests", "lint", "dependencies", "pin-actions", "baseline-architecture"):
        s = sub.add_parser(name)
        s.add_argument("--base")
    s = sub.add_parser("quick"); s.add_argument("--scope")
    s = sub.add_parser("coverage"); s.add_argument("--xml"); s.add_argument("--base"); s.add_argument("--min", type=float); s.add_argument("--full", action="store_true")
    s = sub.add_parser("mutation"); s.add_argument("--not-applicable")
    s = sub.add_parser("snapshots"); s.add_argument("--not-applicable")
    s = sub.add_parser("clean"); s.add_argument("step", choices=["quick", "architecture", "test", "lint", "coverage", "mutation", "snapshots"])
    for name in ("quick", "architecture", "tests", "lint", "coverage", "mutation", "snapshots"):
        sub.choices[name].add_argument("--gradle-exit", type=int)
    s = sub.add_parser("policy"); s.add_argument("--base"); s.add_argument("--approved", action="store_true")
    s = sub.add_parser("summary"); s.add_argument("--steps", required=True)
    args = p.parse_args(argv)
    global GRADLE_EXIT
    GRADLE_EXIT = getattr(args, "gradle_exit", None)
    handlers = {
        "changed": cmd_changed, "graph": cmd_graph, "quick": cmd_quick, "architecture": cmd_architecture,
        "tests": cmd_tests, "lint": cmd_lint, "coverage": cmd_coverage, "mutation": cmd_mutation,
        "snapshots": cmd_snapshots, "dependencies": cmd_dependencies, "policy": cmd_policy,
        "summary": cmd_summary, "baseline-architecture": cmd_baseline_architecture, "pin-actions": cmd_pin_actions,
        "clean": cmd_clean,
    }
    return handlers[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
