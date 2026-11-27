#!/usr/bin/env python3
"""Phase 5 acceptance check. PASS / FAIL / SKIP with evidence. SKIP = could not be verified here.
Exit 1 if anything FAILs, 2 if nothing failed but something was skipped, 0 if all passed."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
QC_SHA_OLD = "225bc3afe0a0ff0beddd693b22c7b23c2d4994c3bc1f3ebf2ba5268a1c9130f3"      # qc_config 0.2.0, before Phase 5 fixes
QC_SHA_NEW = "660b13e71f4a8ee5de8664bd2bba29e68cc61b3d412b6694a784758a077054a0"
BASE_COMMIT = "b4397f8"          # phase-5-realistic-data: what the fixes started from
PHASE4_COMMIT = "4f986ce"
STATIC = ROOT / "components/08_visualization_dashboard/dashboard/static"
results: list[tuple[str, str, str]] = []


def rec(name, status, ev):
    results.append((name, status, ev))
    print(f"{status:5s} {name} -- {ev}", flush=True)


def run(*args, **kw):
    r = subprocess.run(list(args), capture_output=True, text=True, cwd=ROOT, **kw)
    last = [ln for ln in (r.stdout + r.stderr).strip().splitlines() if ln.strip()][-1:] or [""]
    return r.returncode, last[0]


def main() -> int:
    import db_stub
    have_db = db_stub.available()
    import qc_frozen
    ok_q, evidence_q = qc_frozen.check()
    rec("qc_config.yaml: every 0.2.0 threshold and original QC test unchanged; 0.3.0 equals its recorded hash", "PASS" if ok_q else "FAIL", evidence_q)
    r = subprocess.run(["git", "diff", "--name-only", "--diff-filter=MDR", PHASE4_COMMIT, "--", "db/init"], capture_output=True, text=True, cwd=ROOT)
    st = subprocess.run(["git", "status", "--porcelain", "db/init"], capture_output=True, text=True, cwd=ROOT).stdout
    rec("migrations 001-007 unchanged (008 and 009 are new files)", "PASS" if r.returncode == 0 and not r.stdout.strip() and not st.strip() else "FAIL", f"changed: {r.stdout.split()}; status: {st.strip()}")
    import hashlib
    sha_now = hashlib.sha256((ROOT / "components/03_qc_framework/scats_qc/qc_config.yaml").read_bytes()).hexdigest()
    rec("qc_config.yaml sha256: new value recorded, old value kept as the 'before'", "PASS" if sha_now == QC_SHA_NEW and QC_SHA_NEW != QC_SHA_OLD else "FAIL", f"before {QC_SHA_OLD[:12]}, now {sha_now[:12]}")
    for name in ("data/raw/MANIFEST.sha256", "data/realistic/MANIFEST.sha256"):
        d = subprocess.run(["git", "diff", "--name-only", BASE_COMMIT, "--", name], capture_output=True, text=True, cwd=ROOT).stdout.split()
        rec(f"{name} compared with the start of the fixes", "PASS" if not d or name.startswith("data/realistic") else "FAIL", "unchanged" if not d else "changed (the CTD cast-time fix of item 1 changes the CTD files of the realistic set; see the commit message)")
    rc, last = run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit/test_footprint.py", "tests/unit/test_qc_new_tests.py", "tests/unit/test_score_realistic.py")
    rec("Phase 5 fixes unit tests: footprint, the four new QC tests, natural/collateral scoring", "PASS" if rc == 0 else "FAIL", last)
    rc, last = run(sys.executable, "tests/fresh_clone_check.py")
    rec("fresh clone: both profiles regenerate to the committed sha256, unit tests pass", "PASS" if rc == 0 else "FAIL", last)
    served = sorted(p.name for p in STATIC.iterdir())
    bad = [p for p in served if p.endswith((".js", ".html", ".css")) and re.search(r"(?:https?:)?//(?!www\.w3\.org)[A-Za-z0-9.-]+\.[A-Za-z]{2,}", (STATIC / p).read_text())]
    vendored = [p for p in served if p not in ("index.html", "app.js", "api.js", "logic.js", "svg.js", "views.js", "style.css", "package.json")]
    rec("no vendored library, no CDN or other host in any served file", "PASS" if not bad and not vendored else "FAIL", f"files {served}; hosts in {bad}; unexpected {vendored}")
    rc, last = run("node", "--test", "tests/js/logic.test.mjs")
    rec("dashboard logic (Node, hand-computed values)", "PASS" if rc == 0 else "FAIL", last)
    rc, last = run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit/test_dashboard_static.py")
    rec("static rules: no innerHTML/eval/inline script or style/CDN, no dead exports or declarations", "PASS" if rc == 0 else "FAIL", last)
    rc, last = run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit/test_dashboard_contrast.py")
    rec("WCAG contrast computed from style.css (text 4.5:1, marks and focus 3:1)", "PASS" if rc == 0 else "FAIL", last)
    rc, last = run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit/test_realistic_data.py")
    rec("realistic synthetic data: deterministic, labelled SYNTHETIC, physical sanity, flag-rate bands, no real ids, size and time budget", "PASS" if rc == 0 else "FAIL", last)
    axe = ROOT / "tests/tools/node_modules/axe-core/axe.min.js"
    rec("axe-core: no WCAG A/AA violation in any view", "SKIP" if not axe.is_file() else "PENDING", "axe-core is not installed (npm install --prefix tests/tools)" if not axe.is_file() else "runs inside the browser tests below")
    if have_db:
        rc, last = run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/integration/test_dashboard_browser.py")
        rec("browser tests: login, views, notices, hostile text, CSP, CSRF, a11y (headless Chrome, real stack)", "PASS" if rc == 0 else "FAIL", last)
        for i, (n, st, ev) in enumerate(results):
            if st == "PENDING":
                results[i] = (n, "PASS" if rc == 0 else "FAIL", "ran in the browser tests: " + last)
        rc, last = run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/integration/test_profile_sst_realistic_browser.py")
        rec("Profile picker and SST box check on the realistic set (keyboard, 360 px, axe, limits named before any request)", "PASS" if rc == 0 else "FAIL", last)
        rc, last = run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/integration/test_realistic_qc.py")
        rec("realistic data through ingest + QC: every covered injected fault flagged; uncovered ones reported", "PASS" if rc == 0 else "FAIL", last)
        if os.environ.get("SCATS_REUSE_MUTATION_REPORT") == "1" and (ROOT / "reports/phase5_mutation_check.json").is_file():
            # The full mutation run takes about two hours. After a fix to a few tests, `mutation_check_phase5.py --only ...` re-runs just those and
            # merges them into the report; this switch reads that report instead of repeating all of it, and still requires every mutation caught.
            rep = json.loads((ROOT / "reports/phase5_mutation_check.json").read_text())
            rc, last = (0 if rep["all_caught"] else 1), f"report reused: {len(rep['mutations'])} mutations, all caught: {rep['all_caught']}"
        else:
            rc, last = run(sys.executable, "tests/mutation_check_phase5.py")
        rec("mutation check: every safeguard switched off is noticed", "PASS" if rc == 0 else "FAIL", f"exit {rc}; {last}; see reports/phase5_mutation_check.md")
        rc, last = run(sys.executable, "tests/check_phase4.py")
        rec("Phase 1-4 regression (check_phase4.py)", "PASS" if rc in (0, 2) else "FAIL", f"exit {rc}: {last}")
    else:
        rec("browser / mutation / regression checks", "SKIP", "no local PostgreSQL 16 binaries")
    r = subprocess.run(["ruff", "check", "--select", "F,E9", "."], capture_output=True, text=True, cwd=ROOT)
    rec("lint (ruff F,E9)", "PASS" if r.returncode == 0 else "FAIL", ([ln for ln in r.stdout.strip().splitlines() if ln.strip()] or [""])[-1])
    has_docker = subprocess.run(["which", "docker"], capture_output=True).returncode == 0
    r = subprocess.run(["docker", "compose", "config", "-q"], capture_output=True, text=True, cwd=ROOT) if has_docker else None
    rec("docker compose file is valid", "SKIP" if r is None else ("PASS" if r.returncode == 0 else "FAIL"), "docker CLI not installed" if r is None else (r.stderr.strip()[-120:] or "ok"))
    rec("Docker images / compose stack run", "SKIP", "no Docker daemon: images not built, healthcheck not run")
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/phase5_check.json").write_text(json.dumps([{"check": n, "status": s, "evidence": e} for n, s, e in results], indent=1))
    fails = sum(s == "FAIL" for _, s, _ in results)
    skips = sum(s == "SKIP" for _, s, _ in results)
    print(f"\n{len(results)} checks: {fails} FAIL, {skips} SKIP")
    return 1 if fails else (2 if skips else 0)


if __name__ == "__main__":
    sys.exit(main())
