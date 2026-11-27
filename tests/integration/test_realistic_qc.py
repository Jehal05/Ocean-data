"""The whole realistic set through the real ingest + QC, scored against its ground truth (tests/score_realistic.py).
Faults the framework has no test for (stuck values, drift, an offset) are listed in the key as not_covered: they are reported, never counted as misses."""
import warnings

import pytest

import db_stub
import score_realistic as R

warnings.filterwarnings("ignore")
pytestmark = pytest.mark.skipif(not db_stub.available(), reason="no local PostgreSQL 16 binaries")


@pytest.fixture(scope="module")
def result():
    db_stub.start(fresh=True)
    try:
        yield R.score(db_stub.INGEST_URL, db_stub)
    finally:
        db_stub.stop()


def test_every_covered_fault_is_flagged_3_4_or_9(result):
    assert result["misses"] == [], result["misses"]
    n, d = (int(x) for x in result["recall"].split("/"))
    assert n == d and d == 99


def test_the_four_families_that_were_not_covered_before_qc_0_3_0_are_found_and_the_key_has_no_uncovered_fault_left(result):
    assert result["not_covered_by_qc"] == {}
    for fam, n in (("stuck_value", 8), ("salinity_drift", 2), ("pressure_offset", 1), ("sensor_drift", 1)):
        assert result["per_type"][fam] == {"total": n, "detected": n}, (fam, result["per_type"][fam])
    # a drift is seen only after it exceeds the threshold, so not every drifted profile is flagged; the share is reported, never hidden
    assert all(0.3 < x < 1.0 for v in result["share_of_drifted_profiles_flagged"].values() for x in v), result["share_of_drifted_profiles_flagged"]


def test_flags_by_value_include_the_provider_codes_and_every_dataset_loaded(result):
    assert len(result["observations"]) == 16
    argo = [v for k, v in result["flags_by_value"].items() if k.startswith("argo_")]
    assert all({2, 3, 4, 9} <= set(v) for v in argo)


def test_natural_false_positives_are_zero_and_the_collateral_is_named(result):
    u = result["unexpected_flag_3_4"]
    # Measured: 0 natural flags 3/4 of about 1.3 million Argo, CTD and buoy values. The clean physics must not trip any test, so the bound is 0.
    assert u["natural_total_by_test"] == {}, u["natural_by_test_and_dataset"]
    # Collateral: the inversion test also flags the levels next to an injected spike or inversion, never anything else.
    assert set(u["collateral_by_test"]) <= {"density_inversion", "timestamp_monotonic"}, u["collateral_by_test"]
    assert 0 < u["collateral_by_test"].get("density_inversion", 0) < 400
    assert result["data_cells"] and all(v > 0 for v in result["data_cells"].values())


def test_ingest_is_fast_enough(result):
    assert max(result["ingest_seconds"].values()) < 120 and sum(result["ingest_seconds"].values()) < 300
