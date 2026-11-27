"""The map footprint leaves out positions with QC flag 3 or 4. Every number is worked out by hand."""
import math

import numpy as np
import xarray as xr

from scats_qc.engine import set_footprint


def _ds(lat, lon, flag):
    ds = xr.Dataset({"latitude": ("profile", np.array(lat, float)), "longitude": ("profile", np.array(lon, float)),
                     "position_qc": ("profile", np.array(flag, dtype="int8"))})
    ds.attrs.update(geospatial_lat_min=min(lat), geospatial_lat_max=max(lat), geospatial_lon_min=min(lon), geospatial_lon_max=max(lon))
    return ds


def test_flagged_positions_do_not_stretch_the_footprint():
    # five good positions in 10-20 N, 60-70 E and one land position flagged 4 at 57 N, 15 E
    ds = _ds([10, 12, 15, 18, 20, 57], [60, 62, 65, 68, 70, 15], [1, 1, 2, 1, 1, 4])
    assert set_footprint(ds) == 1
    assert (ds.attrs["geospatial_lat_min"], ds.attrs["geospatial_lat_max"]) == (10.0, 20.0)
    assert (ds.attrs["geospatial_lon_min"], ds.attrs["geospatial_lon_max"]) == (60.0, 70.0)
    assert ds.attrs["geospatial_excluded_positions"] == 1


def test_flag_3_is_excluded_too_and_flag_0_2_are_kept():
    ds = _ds([0, 5, 30, 40], [10, 20, 80, 90], [0, 2, 3, 4])
    assert set_footprint(ds) == 2
    assert (ds.attrs["geospatial_lat_min"], ds.attrs["geospatial_lat_max"]) == (0.0, 5.0)
    assert (ds.attrs["geospatial_lon_min"], ds.attrs["geospatial_lon_max"]) == (10.0, 20.0)


def test_nothing_flagged_leaves_the_extent_alone_and_records_zero():
    ds = _ds([1, 2], [3, 4], [1, 1])
    assert set_footprint(ds) == 0
    assert (ds.attrs["geospatial_lat_min"], ds.attrs["geospatial_lon_max"]) == (1.0, 4.0)
    assert ds.attrs["geospatial_excluded_positions"] == 0


def test_every_position_flagged_gives_no_footprint_not_a_zero_box():
    ds = _ds([1, 2], [3, 4], [4, 3])
    assert set_footprint(ds) == 2
    assert all(math.isnan(ds.attrs[k]) for k in ("geospatial_lat_min", "geospatial_lat_max", "geospatial_lon_min", "geospatial_lon_max"))


def test_running_twice_gives_the_same_footprint():
    ds = _ds([10, 20, 57], [60, 70, 15], [1, 1, 4])
    set_footprint(ds)
    first = dict(ds.attrs)
    set_footprint(ds)
    assert dict(ds.attrs) == first


def test_positions_near_180_are_kept_as_they_are():
    # a platform east and west of the date line: the plain min/max stays (the API reads lon_min > lon_max as crossing, a plain extent is unchanged)
    ds = _ds([0, 1, 2], [170, 179, -179], [1, 1, 1])
    set_footprint(ds)
    assert (ds.attrs["geospatial_lon_min"], ds.attrs["geospatial_lon_max"]) == (-179.0, 179.0)


def test_datasets_without_a_position_flag_are_untouched():
    ds = xr.Dataset({"latitude": ("lat", [1.0, 2.0])})
    ds.attrs["geospatial_lat_min"] = 1.0
    assert set_footprint(ds) == 0
    assert "geospatial_excluded_positions" not in ds.attrs
