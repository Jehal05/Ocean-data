"""The 10 automated QC tests. Each one is independent of the others and of any earlier flags."""
from __future__ import annotations

import numpy as np
import pandas as pd

from scats_common import MODEL
from scats_common.flags import MISSING
from .base import QCTest, TestResult, has_levels, model_variables, py

__all__ = ["ALL_TESTS", "MissingValue", "FormatConsistency", "GlobalRange", "RegionalRange", "Spike",
           "PositionOnLand", "PositionRange", "TimestampValid", "TimestampMonotonic", "DensityInversion",
           "StuckValue", "SalinityDrift", "PressureOffset", "SeaTemperatureDrift"]


def _all(flags_like: np.ndarray) -> np.ndarray:
    return np.ones(flags_like.shape, dtype=bool)


class MissingValue(QCTest):
    test_id, category, severity = "missing_value", "missing", "hard"
    description = "Value is null, NaN or a fill value."

    def run(self, ds, cfg):
        res = TestResult()
        for name in model_variables(ds):
            vals = ds[name].values
            miss = np.isnan(vals)
            res.covered[name] = _all(vals)
            for idx in zip(*np.nonzero(miss)):
                res.findings.append(self.finding(cfg, name, idx, {"reason": "missing or fill value"}, flag=MISSING))
        for aux, arr in (("position", np.isnan(ds["latitude"].values) | np.isnan(ds["longitude"].values)
                          if "position_qc" in ds else None),
                         ("time", np.isnat(ds["time"].values) if "time_qc" in ds else None)):
            if arr is None:
                continue
            res.covered[aux] = _all(arr)
            for idx in zip(*np.nonzero(arr)):
                res.findings.append(self.finding(cfg, aux, idx, {"reason": "missing"}, flag=MISSING))
        return res


class FormatConsistency(QCTest):
    test_id, category, severity = "format_consistency", "format", "hard"
    description = "Field types, dimensions or units do not match the common data model."

    def run(self, ds, cfg):
        res = TestResult()
        for name in model_variables(ds):
            var, model = ds[name], MODEL.variables[name]
            res.covered[name] = _all(var.values)
            if str(var.attrs.get("units", "")) != model.units or f"{name}_qc" not in ds:
                for idx in np.ndindex(*var.shape):
                    res.findings.append(self.finding(cfg, name, idx, {
                        "reason": "units or flag variable do not match the data model",
                        "observed": str(var.attrs.get("units")), "expected": model.units}))
                continue
            bad = np.isinf(var.values)
            for idx in zip(*np.nonzero(bad)):
                res.findings.append(self.finding(cfg, name, idx, {"reason": "non-finite value",
                                                                  "observed": str(var.values[idx])}))
        return res


class GlobalRange(QCTest):
    test_id, category, severity = "global_range", "range", "hard"
    description = "Value outside the physically possible range."

    def run(self, ds, cfg):
        res = TestResult()
        for name in model_variables(ds):
            v, m = ds[name].values, MODEL.variables[name]
            with np.errstate(invalid="ignore"):
                out = (v < m.valid_min) | (v > m.valid_max)
            res.covered[name] = ~np.isnan(v)
            for idx in zip(*np.nonzero(out)):
                res.findings.append(self.finding(cfg, name, idx, {
                    "observed": py(v[idx]), "valid_min": m.valid_min, "valid_max": m.valid_max}))
        return res


class RegionalRange(QCTest):
    test_id, category, severity = "regional_range", "range", "soft"
    description = "Value outside the expected range for the region."

    def run(self, ds, cfg):
        res = TestResult()
        for name, spec in cfg["regional_range"].items():
            if name not in ds:
                continue
            v = ds[name].values
            with np.errstate(invalid="ignore"):
                out = (v < spec["min"]) | (v > spec["max"])
            res.covered[name] = ~np.isnan(v)
            for idx in zip(*np.nonzero(out)):
                res.findings.append(self.finding(cfg, name, idx, {
                    "observed": py(v[idx]), "min": spec["min"], "max": spec["max"], "region": cfg["region"]["name"]}))
        return res


def _spike_value(v: np.ndarray, axis: int) -> np.ndarray:
    """Argo test 9 quantity for the interior points along `axis`; NaN where a neighbour is missing."""
    v = np.moveaxis(v, axis, -1)
    out = np.full(v.shape, np.nan)
    v1, v2, v3 = v[..., :-2], v[..., 1:-1], v[..., 2:]
    out[..., 1:-1] = np.abs(v2 - (v1 + v3) / 2.0) - np.abs((v3 - v1) / 2.0)
    return np.moveaxis(out, -1, axis)


class Spike(QCTest):
    test_id, category, severity = "spike", "instrument", "soft"
    description = "Value departs sharply from its neighbours."

    def run(self, ds, cfg):
        res = TestResult()
        if has_levels(ds):
            self._profiles(ds, cfg, res)
        elif "record" in ds.dims:
            self._timeseries(ds, cfg, res)
        return res                                    # grids: no spike test in this phase

    def _profiles(self, ds, cfg, res):
        spec = cfg["spike"]["profile"]
        pres = ds["pressure"].values
        for name, thr in spec["variables"].items():
            if name not in ds:
                continue
            v = ds[name].values
            with np.errstate(invalid="ignore"):
                s = _spike_value(v, axis=1)
            limit = np.where(pres < spec["pressure_split_dbar"], thr["shallow"], thr["deep"])
            res.covered[name] = ~np.isnan(s)
            with np.errstate(invalid="ignore"):
                hit = s > limit
            for idx in zip(*np.nonzero(hit)):
                res.findings.append(self.finding(cfg, name, idx, {
                    "observed": py(v[idx]), "spike_value": py(s[idx]), "threshold": py(limit[idx]),
                    "pressure_dbar": py(pres[idx])}))

    def _timeseries(self, ds, cfg, res):
        for name, thr in cfg["spike"]["timeseries"].items():
            if name not in ds:
                continue
            v = ds[name].values
            with np.errstate(invalid="ignore"):
                s = _spike_value(v, axis=0)
                hit = s > thr["threshold"]
            res.covered[name] = ~np.isnan(s)
            for idx in zip(*np.nonzero(hit)):
                res.findings.append(self.finding(cfg, name, idx, {
                    "observed": py(v[idx]), "spike_value": py(s[idx]), "threshold": thr["threshold"]}))


class PositionRange(QCTest):
    test_id, category, severity = "position_range", "position", "hard"
    description = "Latitude/longitude outside valid limits."

    def run(self, ds, cfg):
        res = TestResult()
        if "position_qc" not in ds:
            return res
        lat, lon = ds["latitude"].values, ds["longitude"].values
        present = ~(np.isnan(lat) | np.isnan(lon))
        with np.errstate(invalid="ignore"):
            out = (np.abs(lat) > 90.0) | (np.abs(lon) > 180.0)
        res.covered["position"] = present
        for idx in zip(*np.nonzero(out & present)):
            res.findings.append(self.finding(cfg, "position", idx, {
                "observed_latitude": py(lat[idx]), "observed_longitude": py(lon[idx]),
                "valid": "latitude -90..90, longitude -180..180"}))
        return res


class PositionOnLand(QCTest):
    test_id, category, severity = "position_on_land", "position", "hard"
    description = "Latitude/longitude falls on land."

    def run(self, ds, cfg):
        from global_land_mask import globe
        res = TestResult()
        if "position_qc" not in ds:
            return res
        lat, lon = ds["latitude"].values, ds["longitude"].values
        with np.errstate(invalid="ignore"):
            usable = ~(np.isnan(lat) | np.isnan(lon)) & (np.abs(lat) <= 90) & (np.abs(lon) <= 180)
        land = np.zeros(lat.shape, dtype=bool)
        if usable.any():
            land[usable] = globe.is_land(lat[usable], lon[usable])
        res.covered["position"] = usable
        for idx in zip(*np.nonzero(land)):
            res.findings.append(self.finding(cfg, "position", idx, {
                "observed_latitude": py(lat[idx]), "observed_longitude": py(lon[idx]),
                "method": "global_land_mask, about 1 km resolution"}))
        return res


class TimestampValid(QCTest):
    test_id, category, severity = "timestamp_valid", "timestamp", "hard"
    description = "Timestamp unparseable or outside plausible window."

    def run(self, ds, cfg):
        res = TestResult()
        if "time_qc" not in ds:
            return res
        t = ds["time"].values.astype("datetime64[ns]")
        spec = cfg["timestamp_valid"]
        earliest = np.datetime64(spec["earliest"], "ns")
        # The reference time is an INPUT (recorded with the run), never read from the clock here, so the same file
        # and the same reference time always give the same result.
        ref = cfg.get("_reference_time") or spec["latest_without_reference"]
        latest = (pd.Timestamp(ref).tz_localize(None) if pd.Timestamp(ref).tzinfo is None else
                  pd.Timestamp(ref).tz_convert("UTC").tz_localize(None)) + pd.Timedelta(days=spec["future_days"] if cfg.get("_reference_time") else 0)
        latest = latest.to_datetime64()
        ok = ~np.isnat(t)
        res.covered["time"] = ok
        out = ok & ((t < earliest) | (t > latest))
        for idx in zip(*np.nonzero(out)):
            res.findings.append(self.finding(cfg, "time", idx, {
                "observed": str(t[idx]), "earliest": spec["earliest"], "latest_allowed": str(latest)[:10],
                "reference_time": cfg.get("_reference_time") or "none given: absolute fallback used"}))
        return res


class TimestampMonotonic(QCTest):
    """Finds the record that breaks time order, not just the place where the order breaks.

    For each adjacent pair (p, i) in a platform group with t_i <= t_p, the outer neighbours decide who is wrong:
    pp (before p) and n (after i). A record is *consistent* if it lies strictly between them.
      duplicate (t_i == t_p)               -> later record flagged (kind duplicate)
      p consistent, i not                  -> i flagged   (backward step)
      i consistent, p not                  -> p flagged   (forward jump)
      both or neither consistent           -> BOTH flagged, detail.ambiguous = true
    Cannot resolve: two or more consecutive wrong records, swapped pairs; a forward jump on the last record,
    or a wrong first record that is still earlier than the second, break no order and are invisible.
    """
    test_id, category, severity = "timestamp_monotonic", "timestamp", "hard"
    description = "Timestamps duplicated or not increasing."

    def run(self, ds, cfg):
        res = TestResult()
        if "time_qc" not in ds:
            return res
        t = ds["time"].values.astype("datetime64[ns]")
        if t.ndim != 1:
            return res
        groups = ds["platform_group"].values.astype(str) if "platform_group" in ds else np.array([""] * t.size)
        order = ds["source_record"].values if "source_record" in ds else np.arange(t.size)
        covered = np.zeros(t.size, dtype=bool)
        for g in dict.fromkeys(groups.tolist()):
            m = np.flatnonzero(groups == g)
            m = m[np.argsort(order[m], kind="stable")]
            m = m[~np.isnat(t[m])]
            covered[m[1:]] = True
            flagged: dict[int, dict] = {}
            for k in range(1, len(m)):
                p, i = m[k - 1], m[k]
                if t[i] > t[p]:
                    continue
                pp = m[k - 2] if k >= 2 else None
                n = m[k + 1] if k + 1 < len(m) else None
                def consistent(x):
                    return (pp is None or t[x] > t[pp]) and (n is None or t[x] < t[n])
                if t[i] == t[p]:
                    flagged[i] = {"kind": "duplicate", "ambiguous": False}
                elif consistent(p) and not consistent(i):
                    flagged[i] = {"kind": "decreasing", "ambiguous": False}
                elif consistent(i) and not consistent(p):
                    flagged[p] = {"kind": "jump_forward", "ambiguous": False}
                else:
                    for x in (p, i):
                        flagged[x] = {"kind": "out_of_order", "ambiguous": True}
            for x, info in flagged.items():
                res.findings.append(self.finding(cfg, "time", (x,), {
                    **info, "observed": str(t[x]), "group": g,
                    "note": "cannot tell which of two records is wrong" if info["ambiguous"] else "identified from the outer neighbours"}))
        res.covered["time"] = covered
        return res


class DensityInversion(QCTest):
    test_id, category, severity = "density_inversion", "cross_variable", "soft"
    description = "Density decreases with depth beyond tolerance."

    def run(self, ds, cfg):
        import gsw
        res = TestResult()
        if not has_levels(ds) or "temperature" not in ds or "salinity" not in ds:
            return res
        tol = cfg["density_inversion"]["tolerance_kg_m3"]
        T, S, P = ds["temperature"].values, ds["salinity"].values, ds["pressure"].values
        lat = np.clip(np.nan_to_num(ds["latitude"].values, nan=0.0), -90, 90)[:, None]
        lon = np.nan_to_num(ds["longitude"].values, nan=0.0)[:, None]
        with np.errstate(invalid="ignore"):
            pm = (P[:, :-1] + P[:, 1:]) / 2.0                     # reference every pair at its mid pressure
            lat2, lon2 = np.broadcast_to(lat, pm.shape), np.broadcast_to(lon, pm.shape)
            def rho(s, t):
                sa = gsw.SA_from_SP(s, pm, lon2, lat2)
                return gsw.rho(sa, gsw.CT_from_t(sa, t, pm), pm)
            drho = rho(S[:, :-1], T[:, :-1]) - rho(S[:, 1:], T[:, 1:])    # upper minus lower: should be <= 0
        valid = ~np.isnan(drho)
        cov = np.zeros(T.shape, dtype=bool)
        cov[:, :-1] |= valid
        cov[:, 1:] |= valid
        res.covered["temperature"] = cov
        res.covered["salinity"] = cov
        with np.errstate(invalid="ignore"):
            hit = drho > tol
        for i, k in zip(*np.nonzero(hit)):
            detail = {"drho_kg_m3": float(drho[i, k]), "tolerance": tol, "levels": [int(k), int(k) + 1],
                      "note": "cannot tell which level of the pair is wrong, so both are flagged"}
            for lvl in (k, k + 1):
                for name in ("temperature", "salinity"):
                    res.findings.append(self.finding(cfg, name, (i, lvl), dict(detail, observed=py(ds[name].values[i, lvl]))))
        return res


def _runs(values: np.ndarray, breaks: np.ndarray | None = None):
    """Yield (start, stop) of every run of identical finite values; `breaks[i]` True means a run cannot continue from i-1 to i."""
    n = values.size
    i = 0
    while i < n:
        j = i + 1
        if np.isfinite(values[i]):
            while j < n and np.isfinite(values[j]) and values[j] == values[i] and not (breaks is not None and breaks[j]):
                j += 1
        if j - i > 1:
            yield i, j
        i = j


class StuckValue(QCTest):
    """A sensor that repeats the same reading. N or more identical consecutive values (N per variable, from the data, in the config)
    are flagged 3 on every value of the run except the first. Missing values never count (NaN is not a value), a gap in time of
    more than max_gap_hours ends a run, and variables that are rounded or circular (directions) or slow and quantised (waves, currents)
    are not listed in the config and so are not tested."""
    test_id, category, severity = "stuck_value", "instrument", "soft"
    description = "The same value repeated for longer than natural variability allows."

    def run(self, ds, cfg):
        res = TestResult()
        if "stuck_value" not in cfg:
            return res
        spec = cfg["stuck_value"]
        if has_levels(ds):
            for name, lim in spec["profile"]["variables"].items():
                if name not in ds:
                    continue
                v = ds[name].values
                for i in range(v.shape[0]):
                    for a, b in _runs(v[i]):
                        if b - a >= lim["min_run"]:
                            for k in range(a + 1, b):
                                res.findings.append(self.finding(cfg, name, (i, k), {"observed": py(v[i, a]), "run_length": b - a, "first_level": a, "min_run": lim["min_run"]}))
        elif "record" in ds.dims and "time" in ds:
            t = ds["time"].values.astype("datetime64[s]").astype("int64") / 3600.0
            groups = ds["platform_group"].values.astype(str) if "platform_group" in ds else np.array([""] * t.size)
            for g in dict.fromkeys(groups.tolist()):
                m = np.flatnonzero(groups == g)
                gap = np.zeros(m.size, dtype=bool)
                gap[1:] = np.diff(t[m]) > spec["timeseries"]["max_gap_hours"]
                for name, lim in spec["timeseries"]["variables"].items():
                    if name not in ds:
                        continue
                    v = ds[name].values[m]
                    for a, b in _runs(v, gap):
                        if b - a >= lim["min_run"]:
                            for k in range(a + 1, b):
                                res.findings.append(self.finding(cfg, name, (int(m[k]),), {"observed": py(v[a]), "run_length": b - a, "first_record": int(m[a]), "min_run": lim["min_run"]}))
        return res


def _platform_groups(ds):
    pid = ds["platform_id"].values.astype(str)
    t = ds["time"].values.astype("datetime64[s]").astype("int64")
    out = {}
    for p in dict.fromkeys(pid.tolist()):
        m = np.flatnonzero(pid == p)
        out[p] = m[np.argsort(t[m], kind="stable")]
    return out


def _persistent(exceed: np.ndarray, n: int) -> np.ndarray:
    """True where `exceed` is True inside a run of at least n consecutive True values."""
    ok = np.zeros(exceed.size, dtype=bool)
    for a, b in _bool_runs(exceed):
        if b - a >= n:
            ok[a:b] = True
    return ok


def _bool_runs(x: np.ndarray):
    i = 0
    while i < x.size:
        if x[i]:
            j = i
            while j < x.size and x[j]:
                j += 1
            yield i, j
            i = j
        else:
            i += 1


class SalinityDrift(QCTest):
    """Slow salinity sensor drift of a float. Deep water (pressure between deep_min and deep_max dbar) is the most stable water there
    is, so the mean deep salinity of one profile is compared with the median of every profile of the dataset within +-window_days of it
    (the same region and season). A float whose profiles stay more than threshold_psu away for min_consecutive profiles in a row is flagged 3
    (salinity, every level) on those profiles. Limits: the reference is the dataset itself, so a drift shared by all floats, or a dataset of one
    float, cannot be seen; a drift smaller than the natural spread of deep salinity is invisible."""
    test_id, category, severity = "salinity_drift", "instrument", "soft"
    description = "Deep salinity of a platform drifts away from its neighbours."

    def run(self, ds, cfg):
        res = TestResult()
        if not has_levels(ds) or "salinity" not in ds or "platform_id" not in ds or "salinity_drift" not in cfg:
            return res
        sp = cfg["salinity_drift"]
        P, S = ds["pressure"].values, ds["salinity"].values
        with np.errstate(invalid="ignore"):
            deep = (P >= sp["deep_min_dbar"]) & (P <= sp["deep_max_dbar"]) & np.isfinite(S)
            n_deep = deep.sum(axis=1)
            mean = np.where(n_deep >= sp["min_deep_levels"], np.nansum(np.where(deep, S, 0.0), axis=1) / np.maximum(n_deep, 1), np.nan)
        day = ds["time"].values.astype("datetime64[s]").astype("int64") / 86400.0
        ref = np.full(mean.size, np.nan)
        ok = np.isfinite(mean) & np.isfinite(day)
        for i in np.flatnonzero(ok):
            near = ok & (np.abs(day - day[i]) <= sp["window_days"])
            if near.sum() >= sp["min_reference_profiles"]:
                ref[i] = np.median(mean[near])
        resid = mean - ref
        for p, m in _platform_groups(ds).items():
            with np.errstate(invalid="ignore"):
                exceed = np.abs(resid[m]) > sp["threshold_psu"]
            for k in np.flatnonzero(_persistent(np.where(np.isnan(resid[m]), False, exceed), sp["min_consecutive"])):
                i = int(m[k])
                for lvl in np.flatnonzero(np.isfinite(S[i])):
                    res.findings.append(self.finding(cfg, "salinity", (i, int(lvl)), {"platform": p, "deep_mean_psu": py(mean[i]), "reference_psu": py(ref[i]), "residual_psu": py(resid[i]), "threshold_psu": sp["threshold_psu"]}))
        return res


class PressureOffset(QCTest):
    """A float whose pressure sensor reads high or low. Full-depth profiles of one float end at nearly the same pressure, so the deepest
    pressure of a profile is compared with the median of the float's first `reference_cycles` full-depth profiles. More than threshold_dbar
    away for min_consecutive profiles in a row flags temperature and salinity (every level) of those profiles 3: a wrong pressure puts the
    values at the wrong depth. Limits: a float with fewer than `reference_cycles` full-depth profiles is not tested, and an offset present from the
    first cycle is invisible. Pressure itself carries no flag in the data model, so the flag goes on the values that depend on it."""
    test_id, category, severity = "pressure_offset", "instrument", "soft"
    description = "Deepest pressure of a platform shifts against its own earlier profiles."

    def run(self, ds, cfg):
        res = TestResult()
        if not has_levels(ds) or "platform_id" not in ds or "pressure_offset" not in cfg:
            return res
        sp = cfg["pressure_offset"]
        P = ds["pressure"].values
        with np.errstate(invalid="ignore"):
            bottom = np.where(np.isfinite(P).any(axis=1), np.nanmax(np.where(np.isfinite(P), P, -np.inf), axis=1), np.nan)
        for p, m in _platform_groups(ds).items():
            b = bottom[m]
            full = np.isfinite(b) & (b >= np.nanmedian(b) - sp["full_depth_tolerance_dbar"]) if np.isfinite(b).any() else np.zeros(b.size, bool)
            idx = np.flatnonzero(full)
            if idx.size < sp["reference_cycles"] + sp["min_consecutive"]:
                continue
            reference = np.median(b[idx[: sp["reference_cycles"]]])
            exceed = np.zeros(b.size, dtype=bool)
            exceed[idx] = np.abs(b[idx] - reference) > sp["threshold_dbar"]
            for k in np.flatnonzero(_persistent(exceed, sp["min_consecutive"])):
                i = int(m[k])
                for name in ("temperature", "salinity"):
                    if name in ds:
                        for lvl in np.flatnonzero(np.isfinite(ds[name].values[i])):
                            res.findings.append(self.finding(cfg, name, (i, int(lvl)), {"platform": p, "bottom_pressure_dbar": py(b[k]), "reference_dbar": py(reference), "threshold_dbar": sp["threshold_dbar"]}))
        return res


class SeaTemperatureDrift(QCTest):
    """Slow drift of a moored sea-temperature sensor. The daily mean of the second half of a long record is compared with the mean of the
    same day of the year in the FIRST half of the same record. A value more than threshold_degC away for min_consecutive_days days in a row
    is flagged 3 on every record of those days. Limits, stated plainly: a record shorter than min_span_days is not tested; a drift that
    starts in the first half is part of the reference and is partly invisible; real year-to-year variability (El Nino, a late monsoon) can
    exceed the threshold, so a flag here is a reason to look, not a verdict."""
    test_id, category, severity = "sea_temperature_drift", "instrument", "soft"
    description = "Sea temperature of a moored sensor drifts away from its own first half-record."

    def run(self, ds, cfg):
        res = TestResult()
        if "sea_temperature_drift" not in cfg or "record" not in ds.dims or "time" not in ds or "sea_surface_temperature" not in ds:
            return res
        sp = cfg["sea_temperature_drift"]
        t = pd.to_datetime(ds["time"].values)
        v = ds["sea_surface_temperature"].values
        groups = ds["platform_group"].values.astype(str) if "platform_group" in ds else np.array([""] * len(t))
        for g in dict.fromkeys(groups.tolist()):
            m = np.flatnonzero((groups == g) & np.isfinite(v) & ~pd.isna(t))
            if m.size == 0:
                continue
            s = pd.Series(v[m], index=t[m])
            if (s.index.max() - s.index.min()).days < sp["min_span_days"]:
                continue
            mid = s.index.min() + (s.index.max() - s.index.min()) / 2
            ref = s[s.index <= mid].groupby(s[s.index <= mid].index.dayofyear).mean()
            late = s[s.index > mid]
            daily = late.groupby(late.index.normalize()).mean()
            r = daily.values - ref.reindex(daily.index.dayofyear).values
            exceed = np.where(np.isnan(r), False, np.abs(r) > sp["threshold_degC"])
            flagged_days = set(daily.index[_persistent(exceed, sp["min_consecutive_days"])])
            for k in m:
                if t[k].normalize() in flagged_days:
                    res.findings.append(self.finding(cfg, "sea_surface_temperature", (int(k),), {"observed": py(v[k]), "threshold_degC": sp["threshold_degC"], "platform": g}))
        return res


ALL_TESTS = [MissingValue, FormatConsistency, GlobalRange, RegionalRange, Spike, PositionOnLand, PositionRange,
             TimestampValid, TimestampMonotonic, DensityInversion, StuckValue, SalinityDrift, PressureOffset, SeaTemperatureDrift]
