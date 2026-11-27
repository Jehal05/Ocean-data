"""One passing and one failing case for EACH of the QC tests (fourteen since qc_config 0.3.0). check_phase2.py runs these nodes by name
(test_each[<test_id>_pass] and test_each[<test_id>_fail]); a test without both cases fails the acceptance check."""
import numpy as np
import pytest

from scats_qc import ALL_TESTS, run_qc
from test_qc import T0, found, profile, series

REF = "2026-11-24T00:00:00Z"
H = lambda k: T0 + np.timedelta64(k, "h")                                      # noqa: E731
NS = np.datetime64


def cases():
    clean_t = [H(i) for i in range(6)]
    jump_t = list(clean_t); jump_t[3] = H(100)
    return {
        "missing_value": (lambda: series(wind_speed=[1.0, 2.0, 3.0]), lambda: series(wind_speed=[1.0, np.nan, 3.0])),
        "format_consistency": (lambda: series(wind_speed=[1.0, 2.0]), lambda: series(wind_speed=[1.0, np.inf])),
        "global_range": (lambda: series(wind_speed=[1.0, 75.0]), lambda: series(wind_speed=[1.0, 75.5])),
        "regional_range": (lambda: series(air_temperature=[25.0, 45.0]), lambda: series(air_temperature=[25.0, 50.0])),
        "spike": (lambda: series(air_temperature=[20, 20, 20, 30, 30, 30]), lambda: series(air_temperature=[25, 25, 25, 33, 25, 25])),
        "position_on_land": (lambda: profile(lat=(15.0,), lon=(65.0,)), lambda: profile(lat=(21.0,), lon=(78.0,))),
        "position_range": (lambda: profile(lat=(90.0,), lon=(180.0,)), lambda: profile(lat=(95.0,), lon=(65.0,))),
        "timestamp_valid": (lambda: series(times=[NS("2025-01-01", "ns")] * 2, wind_speed=[1.0, 1.0]),
                            lambda: series(times=[NS("2090-01-01", "ns")] * 2, wind_speed=[1.0, 1.0])),
        "timestamp_monotonic": (lambda: series(times=clean_t, wind_speed=[1.0] * 6), lambda: series(times=jump_t, wind_speed=[1.0] * 6)),
        "stuck_value": (lambda: series(air_temperature=[25.0, 25.0, 25.0, 25.5, 26.0, 26.5, 27.0, 27.5, 28.0, 28.5, 29.0, 29.5, 30.0, 30.5]),
                        lambda: series(air_temperature=[25.0] * 13 + [26.0])),
        "salinity_drift": (lambda: drift_profiles(0.0), lambda: drift_profiles(0.2)),
        "pressure_offset": (lambda: offset_profiles(0.0), lambda: offset_profiles(5.0)),
        "sea_temperature_drift": (lambda: long_sst(0.0), lambda: long_sst(2.0)),
        "density_inversion": (lambda: profile(temp=[[29, 28, 27, 26]], pres=[[5, 10, 20, 50]]),
                              lambda: profile(temp=[[28.0, 28.0, 33.0, 28.0]], pres=[[5, 10, 20, 50]])),
    }


def drift_profiles(drift):
    """12 floats x 10 cycles, deep salinity 34.72 everywhere; float f0 drifts by `drift` psu from cycle 4 on."""
    n_f, n_c = 12, 10
    pres = np.tile(np.array([[5.0, 1000.0, 1200.0, 1500.0, 1800.0]]), (n_f * n_c, 1))
    sal = np.full(pres.shape, 34.72)
    sal[:, 0] = 36.0
    for c in range(4, n_c):
        sal[c, 1:] += drift                                                           # rows 0..9 are float f0
    ds = profile(sal=sal, pres=pres, lat=(15.0,) * (n_f * n_c), lon=(65.0,) * (n_f * n_c), times=[T0 + np.timedelta64(c * 10 + 3 * f, "D") for f in range(n_f) for c in range(n_c)])
    ds["platform_id"].values[:] = [f"f{f}" for f in range(n_f) for c in range(n_c)]
    return ds


def offset_profiles(offset):
    """One float, 12 profiles reaching 1960 dbar; from the 7th on the sensor reads `offset` dbar high."""
    pres = np.tile(np.array([[5.0, 500.0, 1000.0, 1960.0]]), (12, 1))
    pres[6:, :] += offset
    ds = profile(pres=pres, lat=(15.0,) * 12, lon=(65.0,) * 12, times=[T0 + np.timedelta64(c * 10, "D") for c in range(12)])
    ds["platform_id"].values[:] = "f0"
    return ds


def long_sst(drift):
    """900 days of daily sea temperature; from day 600 it warms by `drift` degC (a ramp reaching it by the end)."""
    n = 900 * 24
    t = [T0 + np.timedelta64(h, "h") for h in range(n)]
    v = 28.0 + 1.0 * np.sin(2 * np.pi * np.arange(n) / (365.25 * 24))
    v[600 * 24:] += np.linspace(0, drift, n - 600 * 24)
    return series(times=t, sea_surface_temperature=v)


CASES = cases()


def test_every_qc_test_has_a_pair_of_cases():
    assert set(CASES) == {t.test_id for t in ALL_TESTS}


@pytest.mark.parametrize("test_id,kind", [(i, k) for i in CASES for k in ("pass", "fail")],
                         ids=[f"{i}_{k}" for i in CASES for k in ("pass", "fail")])
def test_each(test_id, kind):
    ds = CASES[test_id][0 if kind == "pass" else 1]()
    hits = found(run_qc(ds, reference_time=REF), test_id)
    assert (len(hits) == 0) if kind == "pass" else (len(hits) >= 1), f"{test_id} {kind}: {len(hits)} findings"
