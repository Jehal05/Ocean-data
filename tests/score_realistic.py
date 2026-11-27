#!/usr/bin/env python3
"""Run the QC framework over the REALISTIC synthetic set (data/realistic) and score it against its ground truth
(data/blind_errors/realistic/answer_key.csv, written by the generator). Reuses the matching rules of score_qc.py.

    python3 tests/score_realistic.py [--json reports/realistic_score.json]

Reports: counts per dataset, flags by value (per file group), recall per injected fault type, faults the QC does not cover
(expect=not_covered, reported honestly, not counted as misses), natural false positives (flag 3/4 outside any injected fault)
and ingest timings. Needs the local PostgreSQL stand-in (tests/db_stub.py) or SCORE_DATABASE_URL."""
from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

import score_qc as S
from scats_ingest import ingest_file
from scats_ingest.service import dataset_key_for
from scats_parsers import detect
from scats_qc import load_config

ROOT = S.ROOT
DATA = ROOT / "data/realistic"
KEY = ROOT / "data/blind_errors/realistic/answer_key.csv"


COLLATERAL = {"density_inversion": ("spike", "out_of_range", "density_inversion", "missing"),
              "timestamp_monotonic": ("timestamp_duplicate", "timestamp_jump_forward", "timestamp_non_monotonic")}


def is_collateral(test, rec, lvl, faults) -> bool:
    kinds = COLLATERAL.get(test)
    if not kinds:
        return False
    for frec, flvl, et in faults:
        if et not in kinds:
            continue
        if test == "timestamp_monotonic" and abs(rec - frec) <= 1:
            return True
        if test == "density_inversion" and rec == frec and (lvl < 0 or flvl < 0 or abs(lvl - flvl) <= 1):
            return True
    return False


def data_cells() -> dict:
    """Number of data cells per dataset key (values that can carry a flag), counted from the files themselves."""
    import numpy as np
    import pandas as pd
    import xarray as xr
    out = {}
    for f in sorted(DATA.rglob("*")):
        if "answer_key" in f.parts or f.name == "answer_key.csv":
            continue
        if f.suffix == ".nc" and "argo" in f.name:
            d = xr.open_dataset(f, decode_times=False)
            out[dataset_key_for(f)] = int(((d.TEMP.values < 90000).sum() + (d.PSAL.values < 90000).sum()))
        elif f.suffix == ".csv":
            df = pd.read_csv(f, comment="#")
            cols = [c for c in df.columns if c not in ("cast_id", "station", "timestamp", "time_utc", "lat", "lon", "depth_m")]
            out[dataset_key_for(f)] = int(np.isfinite(df[cols].to_numpy(float)).sum() - (df[cols].to_numpy(float) == -999).sum())
    return out


FAMILY = {"stuck_value": "stuck_value", "salinity_drift": "salinity_drift", "pressure_offset": "pressure_offset", "sensor_drift": "sea_temperature_drift"}


def family_range(r):
    """(test id, first record, last record, variables or None, first level, last level) of a fault the platform-level tests look for."""
    import re
    et, a = r["error_type"], int(r["record_index"])
    if et == "stuck_value":
        n = int(re.search(r"(\d+) ", r["notes"]).group(1))
        if r["record_kind"] == "profile_index":
            lv = int(r["level_index"])
            return ("stuck_value", a, a, ("temperature",), lv + 1, lv + n - 1)
        return ("stuck_value", a, a + n - 1, ("relative_humidity",), -1, -1)
    if et in ("salinity_drift", "pressure_offset"):
        lo, hi = (int(x) for x in re.search(r"profiles (\d+)\.\.(\d+)", r["notes"]).groups())
        return (FAMILY[et], lo, hi, ("salinity",) if et == "salinity_drift" else ("temperature", "salinity"), 0, 10**6)
    return ("sea_temperature_drift", a, 10**9, ("sea_surface_temperature",), -1, -1)


def in_range(cell, rng_):
    rec, var, lvl = cell
    _t, lo, hi, vars_, llo, lhi = rng_
    return lo <= rec <= hi and var in vars_ and (lvl < 0 or llo <= lvl <= lhi)


def score(url: str, stub=None) -> dict:
    cfg = load_config()
    if stub is not None:
        stub.reset_data()
    staging = Path(tempfile.mkdtemp(prefix="scats_real_"))
    files = sorted(p for p in DATA.rglob("*") if p.suffix in (".nc", ".csv") and "answer_key" not in p.parts and p.name != "answer_key.csv")
    timings = {}
    for f in files:
        t0 = time.time()
        ingest_file(f, db_url=url, staging_dir=staging, cfg=cfg, reference_time="2026-11-24T00:00:00Z")
        timings[f.name] = round(time.time() - t0, 2)
    flags, plat_rec = S.fetch_flags(url)
    import psycopg2
    con = psycopg2.connect(url)
    with con, con.cursor() as cur:
        cur.execute("SELECT d.dataset_key, q.flag, count(*) FROM qc_flag_current q JOIN observation o USING (observation_id) JOIN dataset d USING (dataset_id) GROUP BY 1, 2")
        by_flag: dict = defaultdict(dict)
        for k, fl, n in cur.fetchall():
            by_flag[k][int(fl)] = n
        cur.execute("SELECT d.dataset_key, count(*) FROM observation o JOIN dataset d USING (dataset_id) GROUP BY 1")
        obs = dict(cur.fetchall())
    con.close()
    rows = list(csv.DictReader(open(KEY)))
    per_type = defaultdict(lambda: {"total": 0, "detected": 0})
    not_covered = defaultdict(int)
    misses, expected_cells = [], defaultdict(set)
    fam_ranges, share = defaultdict(list), defaultdict(list)
    faults = defaultdict(list)                                           # per dataset: (record, level, error_type) of every injected fault, covered or not
    for r in rows:
        path = DATA / r["file"] if (DATA / r["file"]).exists() else next(DATA.rglob(r["file"]))
        dkey, pc = dataset_key_for(path), detect(path)
        names = S.common_name(pc, r["variable"])
        rec = plat_rec[dkey].get(r["cast_id"]) if r["cast_id"] else int(r["record_index"])
        lvl = int(r["level_index"]) if r["level_index"] else -1
        et = r["error_type"]
        faults[dkey].append((rec, lvl, et))
        if et in FAMILY and r["expect"] == "detect":
            rg = family_range(r)
            fam_ranges[dkey].append(rg)
            cells = [c for c, (fl, t) in flags[dkey].items() if t == rg[0] and fl in S.BAD_FLAGS and in_range(c, rg)]
            total_cells = (rg[2] - rg[1] + 1) if r["record_kind"] == "profile_index" and rg[3] != ("temperature",) else None
            profiles_hit = len({c[0] for c in cells})
            per_type[et]["total"] += 1
            per_type[et]["detected"] += bool(cells)
            share[et].append(round(profiles_hit / total_cells, 2) if total_cells else None)
            if not cells:
                misses.append({"error_id": r["error_id"], "type": et, "file": r["file"], "record": rec, "variable": r["variable"]})
            continue
        if r["expect"] == "not_covered":
            not_covered[et] += 1
            continue
        cands = S.candidates_for(et, rec, names, lvl)
        expected_cells[dkey].update(cands)
        if et == "density_inversion":
            expected_cells[dkey].update((rec, v, l) for v in ("temperature", "salinity", "density") for l in (lvl - 1, lvl, lvl + 1))
        hit = [c for c in cands if c in flags[dkey] and flags[dkey][c][0] in S.DETECTED]
        per_type[et]["total"] += 1
        per_type[et]["detected"] += bool(hit)
        if not hit:
            misses.append({"error_id": r["error_id"], "type": et, "file": r["file"], "record": rec, "level": lvl, "variable": r["variable"]})
    unexpected = {"collateral": defaultdict(int), "natural": defaultdict(lambda: defaultdict(int)), "provider_flag": defaultdict(int)}
    for dkey, cells in flags.items():
        for (rec, var, lvl), (flag, test) in cells.items():
            if flag not in S.BAD_FLAGS or (rec, var, lvl) in expected_cells[dkey]:
                continue
            if test in FAMILY.values() and any(rg[0] == test and in_range((rec, var, lvl), rg) for rg in fam_ranges[dkey]):
                continue                                                 # inside the range of the fault this test is meant to find
            if test == "provider_flag":                                  # the provider's own flag, carried into the store
                unexpected["provider_flag"][dkey] += 1
            elif is_collateral(test, rec, lvl, faults[dkey]):
                unexpected["collateral"][test] += 1
            else:
                unexpected["natural"][dkey][test] += 1
    cells_n = data_cells()
    natural = {}
    for dkey, per_test in unexpected["natural"].items():
        for test, n in per_test.items():
            denom = cells_n.get(dkey, 0)
            natural.setdefault(test, {})[dkey] = {"count": n, "per_10000_cells": round(10000 * n / denom, 3) if denom else None}
    total = sum(v["total"] for v in per_type.values())
    det = sum(v["detected"] for v in per_type.values())
    return {"observations": obs, "flags_by_value": {k: dict(sorted(v.items())) for k, v in by_flag.items()}, "per_type": dict(per_type),
            "recall": f"{det}/{total}", "share_of_drifted_profiles_flagged": {k: v for k, v in share.items() if k != "stuck_value" and k != "sensor_drift"}, "misses": misses, "not_covered_by_qc": dict(not_covered),
            "unexpected_flag_3_4": {"provider_flag_by_dataset": dict(unexpected["provider_flag"]), "collateral_by_test": dict(unexpected["collateral"]),
                                    "natural_by_test_and_dataset": natural,
                                    "natural_total_by_test": {t: sum(v["count"] for v in d.values()) for t, d in natural.items()},
                                    "rule": "collateral = raised by the test that explains it, within +-1 level or +-1 record of an injected fault of the family that test reacts to; natural = every other flag 3/4 that is not the provider's"},
            "data_cells": cells_n, "ingest_seconds": timings}


def main() -> int:
    global DATA, KEY
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path, default=ROOT / "reports/realistic_score.json")
    ap.add_argument("--data", type=Path, default=DATA, help="a realistic set made with --seed N --out DIR (default: the published set)")
    ap.add_argument("--key", type=Path, default=None, help="its answer key (default: DIR/answer_key/answer_key.csv for another set)")
    a = ap.parse_args()
    DATA = a.data
    KEY = a.key or (KEY if a.data == ROOT / "data/realistic" else a.data / "answer_key/answer_key.csv")
    url, how, stub = S.connect_db()
    if url is None:
        print("SKIP: no PostgreSQL available")
        return 2
    try:
        res = score(url, stub)
    finally:
        if stub:
            stub.stop()
    a.json.parent.mkdir(exist_ok=True)
    a.json.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
