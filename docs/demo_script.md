# Demo script (about 10 minutes)

All data is synthetic (see `docs/data_sources.md`). The stand-ins are PostgreSQL 16 without PostGIS and moto instead of SeaweedFS. No Docker is needed.

## Start (one command)

```bash
python3 tests/dash_stack.py --port 18080
```

It starts the database stand-in and an S3 stand-in, publishes the 16 files of the realistic synthetic set (`data/realistic`, 2024–2025; `--data small` loads the five small files of `data/raw`) through the real review flow, about 95 s, builds the products, serves the API, and prints `READY http://127.0.0.1:18080`. Open `http://127.0.0.1:18080/app`. Stop with Ctrl-C. Needs the Python packages of components 02-07 and local PostgreSQL 16 binaries (the same ones the tests use).

## Steps

1. **Login.** The page warns that development passwords are in use. Show the theme button (system, light, dark). Sign in as `viewer` (a development account; its published password is in `db/init/003_*`). Point out: a wrong password gives a plain message; five wrong ones lock the account for 15 minutes.
2. **Map.** Sixteen footprints on a graticule (the Argo footprints leave out positions that QC flagged 3 or 4; the card says "Footprint excludes 3 flagged positions": a good moment to explain QC) (no coastline: none is licensed in the repo). Filter by platform type `argo`; type a bad box such as `10,20` to show the plain-words refusal. Point at a footprint (card), Tab to one, Enter, Escape. Footer: "synthetic".
3. **Profile.** Dataset `argo_synthetic_arabian_sea_2024_2025`. It opens by itself on the latest 90 days and says so (\"Showing the latest 90 days. The access limit is 366 days per request.\"). Type `a002` in the platform box, press Next and Previous (50 profiles a page), choose a profile with the arrow keys. Type a range of two years: the page names the limit and sends nothing.
4. **Series.** `series_daily` of a buoy (`AS02`), 2024-04-01 to 2024-09-30: the June cyclone shows as a pressure dip, outages as hatched gaps. `series_hourly` works for a month or two: line, min-max band, count bars; a hatched strip where no good value exists. Drag across the chart to zoom. Direction variables show a circular mean and no band.
5. **SST.** It opens on a 4 by 4 degree box in the middle of the grid and says what a box costs (cells x 1 month against 2000 drawn and 5000 rows). Type `50,0,70,20`: the page refuses before asking, and **Use a 4x4 box here** fixes it. Then the month slider and Play over 24 monthly means.
6. **Explore.** Pick a dataset, apply a filter (a platform such as `SYN-A001` and a date range keep it under 5000 rows), preview the first page ("page 1 of N" notice), download CSV and NetCDF. The file name is chosen by the server.
7. **Provenance strip** under any chart: data_version, product_version, qc_config_sha256, flags used. This is what an analyst quotes; "Copy figure caption" puts it on one line. Finish with the narrow window (360 px: bottom bar) and dark theme.
8. **Roles.** As viewer, an admin-only API route such as `/health/audit` is refused with 403 and the reason "the admin role is required".

## What to say about limits

PostgreSQL without PostGIS, moto instead of SeaweedFS, no Docker run, synthetic data only, tested in headless Chrome 153 only.
