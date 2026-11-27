#!/usr/bin/env python3
"""Fresh-clone check: clone the repository into an empty folder, regenerate both synthetic profiles there, compare every file's
sha256 with the committed MANIFEST, run the unit tests, and report what the clone weighs. Offline: the clone is made from this
working copy. Exit 0 when every hash matches and the unit tests pass.

    python3 tests/fresh_clone_check.py [--branch NAME]"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text().splitlines():
        if line.strip():
            digest, name = line.split(None, 1)
            out[name.strip()] = digest
    return out


def size_mb(path: Path) -> float:
    return round(sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6, 1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--branch", default=subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip())
    args = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="scats_fresh_clone_"))
    clone = work / "clone"
    report: dict = {"branch": args.branch}
    try:
        subprocess.run(["git", "clone", "-q", "--no-local", "--branch", args.branch, "--single-branch", f"file://{ROOT}", str(clone)], check=True)
        report["head"] = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=clone).stdout.strip()
        report["clone_mb"] = size_mb(clone)
        report["git_dir_mb"] = size_mb(clone / ".git")
        report["working_tree_mb"] = round(report["clone_mb"] - report["git_dir_mb"], 1)
        ok = True
        for profile, args_, committed in (("small", [], "data/raw"), ("realistic", ["--profile", "realistic"], "data/realistic")):
            out = work / f"gen_{profile}"
            t = time.monotonic()
            subprocess.run([sys.executable, "components/01_data_sources/make_synthetic_data.py", *args_, "--out", str(out)], check=True, cwd=clone, capture_output=True)
            want = manifest(clone / committed / "MANIFEST.sha256")
            got = {n: sha(out / n) for n in want if (out / n).is_file()}
            bad = sorted(n for n in want if got.get(n) != want[n])
            committed_ok = sorted(n for n in want if (clone / committed / n).is_file() and sha(clone / committed / n) == want[n])
            report[profile] = {"files": len(want), "regenerated_match": len(want) - len(bad), "mismatch": bad, "committed_files_match_manifest": len(committed_ok),
                               "seconds": round(time.monotonic() - t, 1)}
            ok &= not bad and len(committed_ok) == len(want)
        t = time.monotonic()
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit"], cwd=clone, capture_output=True, text=True)
        tail = [ln for ln in r.stdout.strip().splitlines() if ln.strip()][-1:] or [""]
        report["unit_tests"] = {"exit": r.returncode, "last_line": tail[0], "seconds": round(time.monotonic() - t, 1)}
        ok &= r.returncode == 0
        report["ok"] = ok
        print(json.dumps(report, indent=1))
        return 0 if ok else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
