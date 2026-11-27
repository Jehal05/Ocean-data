"""What must never change in the QC framework, stated as a check instead of a file hash.

Until qc_config 0.2.0 the whole file was pinned by its sha256. Version 0.3.0 ADDS tests and sections, so the file hash moved on purpose.
What still must hold, and is checked here against git history (the Phase 3 commit):
  * every threshold section that existed in 0.2.0 is equal, value for value;
  * every top-level class and function of tests.py that existed at Phase 3 has byte-identical source (the new tests only add code);
  * the file now equals the recorded 0.3.0 hash, so any further edit is noticed.
"""
from __future__ import annotations

import ast
import hashlib
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PHASE3_COMMIT = "1dc9a84"
SHA_0_2_0 = "225bc3afe0a0ff0beddd693b22c7b23c2d4994c3bc1f3ebf2ba5268a1c9130f3"
SHA_0_3_0 = "660b13e71f4a8ee5de8664bd2bba29e68cc61b3d412b6694a784758a077054a0"
CONFIG = "components/03_qc_framework/scats_qc/qc_config.yaml"
TESTS = "components/03_qc_framework/scats_qc/tests.py"
OLD_SECTIONS = ("region", "regional_range", "spike", "density_inversion", "timestamp_valid")


def _git_show(path: str) -> str:
    return subprocess.run(["git", "show", f"{PHASE3_COMMIT}:{path}"], capture_output=True, text=True, cwd=ROOT, check=True).stdout


def _defs(src: str) -> dict[str, str]:
    tree = ast.parse(src)
    return {n.name: ast.get_source_segment(src, n) for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))}


def check() -> tuple[bool, str]:
    problems = []
    old, new = yaml.safe_load(_git_show(CONFIG)), yaml.safe_load((ROOT / CONFIG).read_text())
    for sec in OLD_SECTIONS:
        if old.get(sec) != new.get(sec):
            problems.append(f"config section '{sec}' changed")
    od, nd = _defs(_git_show(TESTS)), _defs((ROOT / TESTS).read_text())
    for name, src in od.items():
        if nd.get(name) != src:
            problems.append(f"tests.py: '{name}' changed or removed")
    sha = hashlib.sha256((ROOT / CONFIG).read_bytes()).hexdigest()
    if sha != SHA_0_3_0:
        problems.append(f"qc_config.yaml sha256 {sha} is not the recorded 0.3.0 value")
    return not problems, ("0.2.0 sections and the original test code are unchanged; qc_config sha256 " + sha) if not problems else "; ".join(problems)
