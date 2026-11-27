"""stuck_value, salinity_drift, pressure_offset and sea_temperature_drift (qc_config 0.3.0): hand-computed flags, and the cases
that must NOT fire (a physical plateau, a fill-value run, a rounded direction, a gap in time, a drift too small to see)."""
import numpy as np

from scats_qc import load_config, run_qc
from test_qc import T0, found, profile, series
from test_qc_each import drift_profiles, long_sst, offset_profiles

CFG = load_config()
REF = "2026-11-24T00:00:00Z"


def stuck(report, var=None):
    return sorted(f.index for f in found(report, "stuck_value", var))


# ---------------------------------------------------------------- stuck_value: must fire
def test_a_profile_run_of_exactly_min_run_temperatures_flags_every_value_but_the_first():
    n = CFG["stuck_value"]["profile"]["variables"]["temperature"]["min_run"]               # 6
    temp = [[29.0, 28.5, 20.0, 20.0, 20.0, 20.0, 20.0, 20.0, 15.0, 10.0]]
    r = run_qc(profile(temp=temp, pres=[[5, 10, 20, 30, 40, 50, 60, 70, 80, 90]]), reference_time=REF)
    assert n == 6 and stuck(r, "temperature") == [(0, 3), (0, 4), (0, 5), (0, 6), (0, 7)]      # run at levels 2..7: levels 3..7 flagged
    assert all(f.flag == 3 for f in found(r, "stuck_value"))


def test_a_series_run_of_exactly_min_run_hours_is_flagged_and_one_hour_less_is_not():
    n = CFG["stuck_value"]["timeseries"]["variables"]["air_pressure"]["min_run"]          # 12
    base = list(np.linspace(1000.0, 1012.0, 40))
    stuck_ds = series(air_pressure=base[:10] + [1005.5] * n + base[10 + n:])
    short_ds = series(air_pressure=base[:10] + [1005.5] * (n - 1) + base[10 + n - 1:])
    assert stuck(run_qc(stuck_ds, reference_time=REF), "air_pressure") == [(k,) for k in range(11, 10 + n)]
    assert stuck(run_qc(short_ds, reference_time=REF), "air_pressure") == []


# ---------------------------------------------------------------- stuck_value: must NOT fire
def test_a_mixed_layer_of_identical_rounded_values_shorter_than_the_limit_is_not_stuck():
    temp = [[28.0, 28.0, 28.0, 28.0, 28.0, 27.5, 26.0, 24.0]]                             # five identical: a mixed layer, below the limit of six
    sal = [[36.0 + 0.1 * k for k in range(8)]]                                              # salinity varies, so only the temperature plateau is in question
    assert stuck(run_qc(profile(temp=temp, sal=sal, pres=[[5, 10, 15, 20, 25, 30, 40, 50]]), reference_time=REF)) == []


def test_a_run_of_fill_values_is_missing_not_stuck():
    r = run_qc(series(air_pressure=[1000.0] * 5 + [np.nan] * 30 + [1001.0] * 5), reference_time=REF)
    assert stuck(r) == [] and len(found(r, "missing_value", "air_pressure")) == 30


def test_a_constant_direction_is_not_tested():
    r = run_qc(series(wind_direction=[360.0] * 100), reference_time=REF)
    assert stuck(r) == []                                                                  # directions are rounded and circular; the config does not list them


def test_identical_values_either_side_of_a_gap_in_time_are_not_one_run():
    t = [T0 + np.timedelta64(h, "h") for h in range(8)] + [T0 + np.timedelta64(h, "h") for h in range(60, 68)]
    r = run_qc(series(times=t, air_pressure=[1005.0] * 16), reference_time=REF)           # 8 + 8 identical, 52 hours apart: two runs of 8, each below 12
    assert stuck(r) == []


# ---------------------------------------------------------------- salinity_drift
def test_a_drifting_float_is_flagged_on_the_profiles_after_the_drift_exceeds_the_threshold():
    r = run_qc(drift_profiles(0.2), reference_time=REF)
    hit = found(r, "salinity_drift", "salinity")
    assert {f.index[0] for f in hit} == {4, 5, 6, 7, 8, 9} and len(hit) == 6 * 5           # float f0, cycles 4..9, all five levels
    assert not found(run_qc(drift_profiles(0.0), reference_time=REF), "salinity_drift")


def test_a_drift_smaller_than_the_threshold_is_not_seen():
    assert not found(run_qc(drift_profiles(0.04), reference_time=REF), "salinity_drift")   # 0.04 < 0.05: the stated limit of the test


def test_a_one_float_dataset_has_no_reference_so_nothing_is_flagged():
    ds = drift_profiles(0.2)
    one = ds.isel(profile=slice(0, 10))                                                      # float f0 only: the median includes its own drift
    assert not found(run_qc(one, reference_time=REF), "salinity_drift")


def test_one_odd_profile_is_not_a_drift():
    ds = drift_profiles(0.0)
    ds["salinity"].values[55, 1:] += 0.3                                                      # one profile of one float, far above the threshold, alone
    assert not found(run_qc(ds, reference_time=REF), "salinity_drift")


# ---------------------------------------------------------------- pressure_offset
def test_a_float_whose_pressure_reads_high_is_flagged_on_temperature_and_salinity_of_those_profiles():
    r = run_qc(offset_profiles(5.0), reference_time=REF)
    hit = found(r, "pressure_offset")
    assert {f.index[0] for f in hit} == {6, 7, 8, 9, 10, 11} and len(hit) == 6 * 4 * 2
    assert {f.variable for f in hit} == {"temperature", "salinity"}
    assert not found(run_qc(offset_profiles(1.5), reference_time=REF), "pressure_offset")  # 1.5 dbar is inside the 2.0 threshold


def test_a_float_with_too_few_full_depth_profiles_is_not_tested():
    ds = offset_profiles(5.0).isel(profile=slice(0, 7))                                     # five reference cycles + two shifted: fewer than min_consecutive
    assert not found(run_qc(ds, reference_time=REF), "pressure_offset")


# ---------------------------------------------------------------- sea_temperature_drift
def test_a_warming_sensor_is_flagged_only_in_the_second_half_and_only_once_the_drift_is_large_enough():
    r = run_qc(long_sst(2.0), reference_time=REF)
    idx = sorted(f.index[0] for f in found(r, "sea_temperature_drift"))
    assert idx and idx[0] >= 600 * 24                                                         # nothing before the drift starts
    assert idx[0] > 600 * 24 + 24 * 30                                                       # a 2 degC ramp over 300 days passes 0.5 degC after about 75 days
    assert not found(run_qc(long_sst(0.0), reference_time=REF), "sea_temperature_drift")


def test_a_record_just_under_min_span_days_is_not_tested_even_with_a_huge_drift():
    n = 399 * 24                                                                              # 399 days: the last 34 days overlap the first days of the year, and warm by up to 5 degC
    t = [T0 + np.timedelta64(h, "h") for h in range(n)]
    v = np.full(n, 28.0)
    v[300 * 24:] += np.linspace(0, 5.0, n - 300 * 24)
    assert not found(run_qc(series(times=t, sea_surface_temperature=v), reference_time=REF), "sea_temperature_drift")


def test_the_new_sections_carry_a_rationale_and_a_source():
    for key in ("stuck_value", "salinity_drift", "pressure_offset", "sea_temperature_drift"):
        assert CFG[key]["rationale"] and CFG[key]["source"], key
    for sec in (CFG["stuck_value"]["profile"]["variables"], CFG["stuck_value"]["timeseries"]["variables"]):
        assert all(v["rationale"] and v["source"] for v in sec.values())
    assert CFG["version"] == "0.3.0"


def test_a_config_without_the_new_sections_still_runs_the_old_tests():
    cfg = {k: v for k, v in CFG.items() if k not in ("stuck_value", "salinity_drift", "pressure_offset", "sea_temperature_drift")}
    r = run_qc(series(air_pressure=[1000.0] * 40), cfg, reference_time=REF)
    assert not found(r, "stuck_value")
