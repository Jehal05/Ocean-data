// Unit tests for the pure dashboard logic. Every expected value below was worked out by hand.
import assert from "node:assert/strict";
import test from "node:test";

import {
  bandRuns, baseVariables, boxParam, brushRange, captionLine, cellReadout, columnsOf, citation, gapSpans, isoDay, nearestIndex, nextIndex, openLinks, pointReadout, shortSha, themeIsDark, themeNext, colour, dispositionName, errorText, extent, flagInfo, footprintNote, fmt, cornerBox, defaultSstBox, sstEstimate, squareBoxAround, boxCentre, defaultRange, rangeLimitText, rangeNote, pickerEntries, filterPlatform, groupedPage, entryLabel, lonSpans, monthRange, months, niceAxis,
  notices, oneProfile, parseBox, plusSeconds, profileList, query, runs, timeAxis, utc,
} from "../../components/08_visualization_dashboard/dashboard/static/logic.js";

test("flags: shape and label for every flag, unknown is never good", () => {
  assert.deepEqual(flagInfo(1), { code: 1, label: "good", shape: "circle" });
  assert.equal(flagInfo(2).shape, "diamond");
  assert.equal(flagInfo(3).shape, "triangle");
  assert.equal(flagInfo(4).shape, "cross");
  assert.equal(flagInfo(9).label, "missing");
  assert.equal(flagInfo(7).label, "unknown flag 7");
  assert.notEqual(flagInfo(7).label, "good");
  assert.equal(flagInfo(null).label, "no flag");
  assert.equal(flagInfo(undefined).code, null);
  const shapes = [1, 2, 3, 4].map((f) => flagInfo(f).shape);
  assert.equal(new Set(shapes).size, 4, "the shapes differ, so colour is not the only signal");
});

test("a missing value is said to be missing, never shown as zero", () => {
  assert.equal(fmt(null), "no value");
  assert.equal(fmt(undefined), "no value");
  assert.equal(fmt(NaN), "no value");
  assert.equal(fmt(0), "0");
  assert.equal(fmt(26.864316940307617, 3), "26.864");
  assert.equal(fmt(1539.935, 3), "1539.935");
  assert.equal(fmt(0.00001234, 3), "1.23e-5");
});

test("nice axis: 1, 2, 5 steps that cover the data", () => {
  assert.deepEqual(niceAxis(0, 100, 5).ticks, [0, 20, 40, 60, 80, 100]);
  const a = niceAxis(26.1, 27.4, 5);                       // raw step 0.26 -> 0.5
  assert.equal(a.step, 0.5);
  assert.deepEqual(a.ticks, [26, 26.5, 27, 27.5]);
  assert.equal(a.min, 26); assert.equal(a.max, 27.5);
  const d = niceAxis(0, 1, 5);                              // raw 0.2 -> exactly 0.2
  assert.deepEqual(d.ticks, [0, 0.2, 0.4, 0.6, 0.8, 1]);
  const flat = niceAxis(5, 5, 5);                           // one value: a range is made around it
  assert.ok(flat.min < 5 && flat.max > 5);
  assert.equal(niceAxis(null, 3), null);
  const neg = niceAxis(-3.2, 7.9, 4);                       // raw 2.775 -> 5
  assert.deepEqual(neg.ticks, [-5, 0, 5, 10]);
});

test("gaps: a missing value ends a run, nothing is joined across it", () => {
  assert.deepEqual(runs([0, 1, 2, 3, 4], [10, 11, null, 13, 14]), [[[0, 10], [1, 11]], [[3, 13], [4, 14]]]);
  assert.deepEqual(runs([0, 1, 2], [null, NaN, undefined]), []);
  assert.deepEqual(runs([0, 1], [5, 6]), [[[0, 5], [1, 6]]]);
  assert.deepEqual(runs([0, 1, 2], [0, null, 0]).length, 2, "zero is a value, null is a gap");
});

test("band runs need both ends", () => {
  assert.deepEqual(bandRuns([0, 1, 2], [1, 1, 1], [2, null, 3]), [[[0, 1, 2]], [[2, 1, 3]]]);
});

test("extent ignores missing values", () => {
  assert.deepEqual(extent([3, null, 1, NaN, 2]), [1, 3]);
  assert.equal(extent([null]), null);
});

test("longitude wrap at 180 degrees", () => {
  assert.deepEqual(lonSpans(60, 75), [[60, 75]]);
  assert.deepEqual(lonSpans(170, -170), [[170, 180], [-180, -170]]);
  assert.deepEqual(lonSpans(170, 190), [[170, 180], [-180, -170]]);
  assert.deepEqual(lonSpans(-10, 10), [[-10, 10]]);
  assert.deepEqual(lonSpans(190, 200), [[-170, -160]]);          // both edges wrapped into -180..180
  assert.deepEqual(lonSpans(540, 550), [[-180, -170]]);
});

test("box parsing: plain numbers, west > east means across 180", () => {
  assert.deepEqual(parseBox("60,5,80,25"), { west: 60, south: 5, east: 80, north: 25, wraps: false });
  const w = parseBox("170,-10,-170,10");
  assert.equal(w.wraps, true); assert.equal(w.west, 170); assert.equal(w.east, -170);
  assert.equal(parseBox("170,-10,190,10").east, -170);
  assert.equal(parseBox("-180,0,180,10").east, 180);
  assert.match(parseBox("1,2,3").error, /west,south,east,north/);
  assert.match(parseBox("a,b,c,d").error, /plain numbers/);
  assert.match(parseBox("1,5,2,3").error, /south must/);
  assert.match(parseBox("1,-95,2,3").error, /south must/);
  assert.match(parseBox("1,2,2000,3").error, /between -540 and 540/);
  assert.equal(parseBox("1e3,2,3,4").error !== undefined, true);
  assert.equal(boxParam(parseBox("60,5,80,25")), "60,5,80,25");
});

test("query string: sorted, empty values left out, no injection of extra parameters", () => {
  assert.equal(query({ b: "2", a: "1", c: "", d: null, e: undefined }), "?a=1&b=2");
  assert.equal(query({}), "");
  assert.equal(query({ q: "a&b=c" }), "?q=a%26b%3Dc");
  assert.equal(query({ q: " x " }), "?q=x");
  assert.equal(query({ n: 0 }), "?n=0");
});

test("error text keeps the API's own words and names the status", () => {
  assert.match(errorText(413, "the selection has 9000 rows (limit max_rows_subset = 5000)"), /^Too much data requested \(HTTP 413\): the selection has 9000 rows/);
  assert.match(errorText(429, "slow down"), /^Too many requests, wait a minute \(HTTP 429\): slow down/);
  assert.match(errorText(403, "the admin role is required"), /^Not allowed \(HTTP 403\): the admin role/);
  assert.equal(errorText(504, ""), "The request ran out of time (HTTP 504)");
  assert.equal(errorText(418, ""), "Request failed (418) (HTTP 418)");
  assert.match(errorText(502, "x"), /nothing was returned/);
});

test("file name only from the server's header, never invented", () => {
  assert.equal(dispositionName('attachment; filename="argo_subset_20250101.csv"'), "argo_subset_20250101.csv");
  assert.equal(dispositionName("attachment"), null);
  assert.equal(dispositionName('attachment; filename="../../etc/passwd"'), null);
  assert.equal(dispositionName(null), null);
  assert.equal(dispositionName('attachment; filename="a b.csv"'), null);
});

test("citation fields are always filled in words", () => {
  const c = citation({ data_version: "abc", product_version: null, qc_config_sha256: null, flags_used: [1, 2] });
  assert.deepEqual(c, { data_version: "abc", product_version: "none (a dataset)", qc_config_sha256: "not recorded", flags_used: "1, 2" });
  assert.equal(citation({ product_version: 3 }).product_version, "3");
  assert.equal(citation({ flags_used: "set by the quality parameter" }).flags_used, "set by the quality parameter");
});

test("notices: truncated and stale are said plainly", () => {
  const t = notices({ truncated: true, page: 1, page_size: 50, n_rows_selected: 120 });
  assert.equal(t.length, 1);
  assert.match(t[0], /page 1 of 3 \(120 selected\)/);
  assert.deepEqual(notices({ truncated: false, stale: false }), []);
  const s = notices({ stale: true, stale_reason: "its source dataset was re-reviewed" });
  assert.match(s[0], /stale: its source dataset was re-reviewed/);
  assert.match(notices({ truncated: true, page: 2, page_size: 100, total: 250 })[0], /page 2 of 3 \(250 selected\)/);
  assert.deepEqual(notices(null), []);
});

test("profiles: one entry per platform and record, in time order; rows of one profile by depth", () => {
  const rows = [
    { platform_id: "B", source_record: 0, time: "2025-01-02T00:00:00Z", latitude: 1, longitude: 2, depth: 5 },
    { platform_id: "A", source_record: 1, time: "2025-01-01T00:00:00Z", latitude: 3, longitude: 4, depth: 20 },
    { platform_id: "A", source_record: 1, time: "2025-01-01T00:00:00Z", latitude: 3, longitude: 4, depth: 10 },
    { platform_id: "A", source_record: 0, time: "2025-01-01T00:00:00Z", latitude: 3, longitude: 4, depth: 7 },
  ];
  const l = profileList(rows);
  assert.equal(l.length, 3);
  assert.deepEqual(l.map((p) => `${p.platform_id}${p.source_record}`), ["A0", "A1", "B0"]);
  assert.deepEqual(oneProfile(rows, { platform_id: "A", source_record: 1 }).map((r) => r.depth), [10, 20]);
});

test("colour scale: ends, middle, no value gives no colour", () => {
  assert.equal(colour(0, 0, 10), "rgb(68,1,84)");
  assert.equal(colour(10, 0, 10), "rgb(253,231,37)");
  assert.equal(colour(5, 0, 10), "rgb(33,145,140)");
  assert.equal(colour(-5, 0, 10), "rgb(68,1,84)");
  assert.equal(colour(99, 0, 10), "rgb(253,231,37)");
  assert.equal(colour(null, 0, 10), null);
  assert.equal(colour(NaN, 0, 10), null);
  assert.equal(colour(3, 3, 3), "rgb(33,145,140)");
});

test("months and ranges", () => {
  assert.deepEqual(monthRange("2025-02"), ["2025-02-01", "2025-02-28"]);
  assert.deepEqual(monthRange("2024-02"), ["2024-02-01", "2024-02-29"]);
  assert.deepEqual(monthRange("2025-12"), ["2025-12-01", "2025-12-31"]);
  assert.equal(monthRange("2025-13"), null);
  assert.equal(monthRange("x"), null);
  assert.deepEqual(months("2025-01-01T00:00:00Z", "2025-03-21T00:00:00Z"), ["2025-01", "2025-02", "2025-03"]);
  assert.deepEqual(months("2024-11-15", "2025-02-01"), ["2024-11", "2024-12", "2025-01", "2025-02"]);
  assert.deepEqual(months(null, null), []);
});

test("times are always said in UTC, whatever offset the API sent", () => {
  assert.equal(utc("2025-01-01T11:21:10+05:30"), "2025-01-01T05:51:10Z");
  assert.equal(utc("2025-01-01T05:51:10Z"), "2025-01-01T05:51:10Z");
  assert.equal(utc(null), "no value");
  assert.equal(utc("not a time"), "not a time");
});

test("one profile is asked for with a one second window", () => {
  assert.equal(plusSeconds("2025-01-01T05:51:10Z", 1), "2025-01-01T05:51:11Z");
  assert.equal(plusSeconds("2025-01-01T23:59:59Z", 1), "2025-01-02T00:00:00Z");
  assert.equal(plusSeconds("nonsense", 1), null);
});

test("series variables: base names without the statistic suffix, each once, in order", () => {
  assert.deepEqual(baseVariables(["wind_speed_count", "wind_speed_max", "wind_speed_mean", "wind_speed_min", "wind_direction_count", "wind_direction_mean"]), ["wind_speed", "wind_direction"]);
  assert.deepEqual(baseVariables(["temperature"]), ["temperature"]);
  assert.deepEqual(baseVariables(null), []);
  assert.deepEqual(baseVariables(["mean_flow_mean"]), ["mean_flow"]);
});

test("the columns of a base variable, only those the product has, in a fixed order", () => {
  const all = ["wind_direction_count", "wind_direction_mean", "wind_speed_count", "wind_speed_max", "wind_speed_mean", "wind_speed_min"];
  assert.deepEqual(columnsOf(all, "wind_speed"), ["wind_speed_mean", "wind_speed_min", "wind_speed_max", "wind_speed_count"]);
  assert.deepEqual(columnsOf(all, "wind_direction"), ["wind_direction_mean", "wind_direction_count"]);
  assert.deepEqual(columnsOf(all, "nothing"), []);
  assert.deepEqual(columnsOf(null, "x"), []);
});

test("time axis: ticks on whole days inside the data, no more than about n", () => {
  const D = 86400000;
  const a = timeAxis(Date.UTC(2025, 0, 1), Date.UTC(2025, 0, 11), 6);           // 10 days: 1 day gives 10 ticks (too many), 2 days gives 5
  assert.equal(a.step, 2 * D);
  assert.deepEqual(a.ticks, [2, 4, 6, 8, 10].map((d) => Date.UTC(2025, 0, d)));  // 2 January 2025 is epoch day 20090, even
  const hours = timeAxis(Date.UTC(2025, 0, 1, 0), Date.UTC(2025, 0, 1, 12), 6);   // 12 hours: 3 hour steps give 4 intervals
  assert.equal(hours.step, 3 * 3600000);
  assert.deepEqual(hours.ticks.map((t) => new Date(t).toISOString().slice(11, 13)), ["00", "03", "06", "09", "12"]);
  assert.equal(timeAxis(null, 5), null);
  const same = timeAxis(1000, 1000);
  assert.ok(same.max > same.min);
  assert.ok(a.ticks.every((t) => t >= a.min && t <= a.max));
});

test("a checksum is shortened to 12 characters with an ellipsis, a short or missing one is not", () => {
  assert.equal(shortSha("225bc3afe0a0ff0beddd693b22c7b23c2d4994c3bc1f3ebf2ba5268a1c9130f3"), "225bc3afe0a0…");
  assert.equal(shortSha("abc"), "abc");
  assert.equal(shortSha("abcdefghijkl"), "abcdefghijkl");           // exactly 12: nothing to cut
  assert.equal(shortSha(null), "not recorded");
});

test("the figure caption line names the view, the key, the versions and the flags, and says when the data is synthetic", () => {
  const info = { data_version: "d1", product_version: 3, qc_config_sha256: "ab12", flags_used: [1, 2] };
  assert.equal(captionLine("Series", "series_hourly__buoy", info, false), "Series, series_hourly__buoy. data_version d1; product_version 3; qc_config_sha256 ab12; flags used: 1 good, 2 probably good.");
  assert.equal(captionLine("Series", "k", { ...info, product_version: null }, true), "Series, k. data_version d1; product_version none (a dataset); qc_config_sha256 ab12; flags used: 1 good, 2 probably good. The data is synthetic (made for testing, not real ocean data).");
});

test("a brush gives the time range between two pixel positions, earliest first, kept inside the axis", () => {
  assert.deepEqual(brushRange(402, 64, 64, 740, 0, 1000), [0, 500]);     // (402-64)/676 = 0.5 of the axis
  assert.deepEqual(brushRange(64, 402, 64, 740, 0, 1000), [0, 500]);
  assert.deepEqual(brushRange(10, 900, 64, 740, 0, 1000), [0, 1000]);   // dragged past both ends
  assert.equal(isoDay(Date.UTC(2025, 0, 5, 23, 59)), "2025-01-05");
});

test("play moves to the next month and stops after the last", () => {
  assert.equal(nextIndex(0, 3), 1);
  assert.equal(nextIndex(1, 3), 2);
  assert.equal(nextIndex(2, 3), null);
  assert.equal(nextIndex(0, 0), null);
});

test("runs of empty bins become gap spans of half a bin on each side", () => {
  const H = 3600e3;
  assert.deepEqual(gapSpans([0, H, 2 * H, 3 * H], [2, 1, 0, 1]), [[1.5 * H, 2.5 * H]]);
  assert.deepEqual(gapSpans([0, H, 2 * H, 3 * H], [0, 0, 1, 0]), [[-0.5 * H, 1.5 * H], [2.5 * H, 3.5 * H]]);
  assert.deepEqual(gapSpans([0, H, 2 * H], [1, 2, 3]), []);
  assert.deepEqual(gapSpans([0, H, 2 * H], [0, 0, 0]), [[-0.5 * H, 2.5 * H]]);
  assert.deepEqual(gapSpans([0, H, 2 * H], [1, null, 1]), []);       // no count is not a count of zero
});

test("the nearest point to a pointer is found by horizontal distance, a tie goes to the earlier one", () => {
  assert.equal(nearestIndex([10, 20, 30], 24), 1);
  assert.equal(nearestIndex([10, 20], 15), 0);
  assert.equal(nearestIndex([null, 20], 0), 1);
  assert.equal(nearestIndex([], 5), -1);
});

test("readouts say exactly what is at the point", () => {
  assert.equal(cellReadout({ latitude: 8, longitude: 60.25, sea_surface_temperature: 26.8643, sea_surface_temperature_n_obs: 12 }, "sea_surface_temperature", "degC"), "latitude 8, longitude 60.25: 26.8643 degC, 12 observations");
  assert.equal(cellReadout({ latitude: 8, longitude: 60, v: null }, "v", ""), "latitude 8, longitude 60: no value, observation count not given");
  assert.equal(pointReadout("temperature", 12, "degC", 2, 2), "temperature 12 degC at 2 m, flag 2 probably good");
  assert.equal(pointReadout("temperature", null, "", 6, null), "temperature no value at 6 m, flag none");
});

test("the theme choice cycles system, light, dark and an unknown choice falls back to system", () => {
  assert.deepEqual(["system", "light", "dark", "dark"].map(themeNext), ["light", "dark", "system", "system"]);
  assert.equal(themeNext("nonsense"), "system");
  assert.deepEqual([["dark", false], ["light", true], ["system", true], ["system", false]].map(([c, d]) => themeIsDark(c, d)), [true, false, true, false]);
});

test("a dataset opens in the view that fits it, then in Explore", () => {
  assert.deepEqual(openLinks({ dataset_key: "a b", dataset_type: "profile" }).map((l) => l.label), ["Open profile", "Explore"]);
  assert.equal(openLinks({ dataset_key: "a b", dataset_type: "profile" })[0].href, "#/profile?key=a%20b");
  assert.deepEqual(openLinks({ dataset_key: "b", dataset_type: "timeseries" }).map((l) => l.href), ["#/series?key=series_hourly__b", "#/explore?type=dataset&key=b"]);
  assert.deepEqual(openLinks({ dataset_key: "s", dataset_type: "grid", variables: ["sea_surface_temperature"] }).map((l) => l.label), ["Open SST", "Explore"]);
  assert.deepEqual(openLinks({ dataset_key: "g", dataset_type: "grid", variables: ["elevation"] }).map((l) => l.label), ["Explore"]);
});

test("footprint note: says how many flagged positions the footprint leaves out, nothing when none", () => {
  assert.equal(footprintNote({ excluded_positions: 3 }), "Footprint excludes 3 flagged positions.");
  assert.equal(footprintNote({ excluded_positions: 1 }), "Footprint excludes 1 flagged position.");
  assert.equal(footprintNote({ excluded_positions: 0 }), "");
  assert.equal(footprintNote({}), "");
  assert.equal(footprintNote({ excluded_positions: null }), "");
});

test("default range: the latest 90 days of the dataset's own extent, or all of a shorter dataset", () => {
  // end 2025-12-31 12:00: 90 days ending on that day begin on 2025-10-03 (Oct 29 + Nov 30 + Dec 31 = 90: Oct 3..31 is 29 days)
  assert.deepEqual(defaultRange("2024-01-01T00:00:00Z", "2025-12-31T12:00:00Z"), { from: "2025-10-03", to: "2025-12-31", days: 90, clipped: true });
  assert.deepEqual(defaultRange("2025-12-01T06:00:00Z", "2025-12-31T12:00:00Z"), { from: "2025-12-01", to: "2025-12-31", days: 31, clipped: false });
  assert.deepEqual(defaultRange("2025-10-03T00:00:00Z", "2025-12-31T00:00:00Z"), { from: "2025-10-03", to: "2025-12-31", days: 90, clipped: false });   // exactly 90 days: whole dataset
  assert.equal(defaultRange("2025-01-01T00:00:00Z", null), null);
  const d90 = defaultRange("2024-01-01T00:00:00Z", "2025-12-31T12:00:00Z");
  assert.equal(rangeNote(d90.from, d90.to, d90), "Showing the latest 90 days. The access limit is 366 days per request.");
  const d1 = defaultRange("2025-12-31T01:00:00Z", "2025-12-31T12:00:00Z");
  assert.equal(rangeNote(d1.from, d1.to, d1), "Showing the whole dataset (1 day). The access limit is 366 days per request.");
});

test("range days count both ends; a range over the limit is named before any request", () => {
  const days = (a, b) => rangeNote(a, b, null);
  assert.equal(days("2025-01-01", "2025-01-01"), "Showing 2025-01-01 to 2025-01-01 (1 day). The access limit is 366 days per request.");
  assert.match(days("2025-01-01", "2025-12-31"), /\(365 days\)/);
  assert.match(days("2024-01-01", "2024-12-31"), /\(366 days\)/);                              // leap year: exactly the limit
  assert.equal(days("2025-02-01", "2025-01-01"), "");                                           // the end before the start: no sentence
  assert.equal(days("", "2025-01-01"), "");
  assert.equal(rangeLimitText("2024-01-01", "2024-12-31"), "");
  assert.equal(rangeLimitText("2024-01-01", "2025-01-01"), "That range is 367 days. The access limit is 366 days per request; shorten the range.");
  assert.equal(rangeLimitText("2025-02-01", "2025-01-01"), "");
  assert.equal(rangeNote("2025-03-01", "2025-03-10", { from: "2025-01-01", to: "2025-03-31" }), "Showing 2025-03-01 to 2025-03-10 (10 days). The access limit is 366 days per request.");
});

test("picker: flagged values counted per profile, type-ahead, grouped by platform, 50 per page", () => {
  const rows = [
    { platform_id: "B2", source_record: 0, time: "2025-01-02T00:00:00Z", latitude: 1, longitude: 2, temperature_qc: 1, salinity_qc: 4, position_qc: 4 },
    { platform_id: "B2", source_record: 0, time: "2025-01-02T00:00:00Z", latitude: 1, longitude: 2, temperature_qc: 3, salinity_qc: 1 },
    { platform_id: "A1", source_record: 5, time: "2025-01-03T00:00:00Z", latitude: 3, longitude: 4, temperature_qc: 1, salinity_qc: 2 },
  ];
  const e = pickerEntries(rows);
  assert.deepEqual(e.map((p) => [p.platform_id, p.flagged]), [["B2", 2], ["A1", 0]]);                 // flags 3 and 4 in value columns only: 4 + 3 = 2 values; position_qc is not a value
  assert.equal(entryLabel(e[0]), "#0  2025-01-02 00:00Z  (1.00, 2.00)  2 flagged");
  assert.equal(entryLabel(e[1]), "#5  2025-01-03 00:00Z  (3.00, 4.00)  0 flagged");
  assert.deepEqual(filterPlatform(e, "b").map((p) => p.platform_id), ["B2"]);
  assert.equal(filterPlatform(e, "  ").length, 2);
  assert.equal(filterPlatform(e, "zz").length, 0);
  const many = Array.from({ length: 120 }, (_, i) => ({ platform_id: `P${String(i % 3)}`, source_record: i, time: `2025-01-01T00:${String(i % 60).padStart(2, "0")}:00Z`, flagged: 0 }));
  const p1 = groupedPage(many, 1, 50), p3 = groupedPage(many, 3, 50), p9 = groupedPage(many, 9, 50);
  assert.deepEqual([p1.pages, p1.total, p1.first, p1.last], [3, 120, 1, 50]);
  assert.deepEqual([p3.page, p3.first, p3.last], [3, 101, 120]);
  assert.equal(p9.page, 3);                                                                              // past the end: the last page
  assert.deepEqual(p1.groups.map((g) => [g.platform_id, g.items.length]), [["P0", 40], ["P1", 10]]);       // 40 profiles of P0, then the first 10 of P1: grouped, not interleaved
  assert.deepEqual(groupedPage([], 1, 50), { page: 1, pages: 1, total: 0, first: 0, last: 0, groups: [] });
});

test("SST box estimate: cells counted from the grid step, checked against both limits before any request", () => {
  const box = (w, so, e, n) => parseBox(`${w},${so},${e},${n}`);
  // 3 degrees at 0.25: centres at 0, 0.25 ... 3 = 13 across and 13 up
  const cells = (b, step) => { const e = sstEstimate(b, step, 1, 1e9, 1e9); return e && { nx: e.nx, ny: e.ny, cells: e.cells }; };
  assert.deepEqual(cells(box(50, -5, 53, -2), 0.25), { nx: 13, ny: 13, cells: 169 });
  assert.deepEqual(cells(box(50, -5, 54, -1), 0.25), { nx: 17, ny: 17, cells: 289 });
  assert.deepEqual(cells(box(10, 0, 10, 0), 0.25), { nx: 1, ny: 1, cells: 1 });
  assert.deepEqual(cells(box(170, 0, -170, 4), 1), { nx: 21, ny: 5, cells: 105 });                      // crosses 180: 20 degrees wide
  assert.equal(cells(parseBox("1,2,3"), 0.25), null);
  assert.equal(cells(box(0, 0, 1, 1), 0), null);
  const ok = sstEstimate(box(50, -5, 54, -1), 0.25, 1, 2000, 5000);
  assert.equal(ok.ok, true); assert.equal(ok.rows, 289);
  assert.match(ok.text, /up to 17 \u00d7 17 = 289 cells.*289 rows.*at most 2000 cells.*5000 rows per request/);
  // 20 x 20 degrees = 81 x 81 = 6561 cells: over both the drawing cap (2000) and the access limit (5000)
  const big = sstEstimate(box(50, 0, 70, 20), 0.25, 1, 2000, 5000);
  assert.equal(big.ok, false); assert.equal(big.cells, 6561);
  assert.match(big.text, /nothing was requested/);
  // 40 x 40 cells = 1681 cells... 10 x 10 degrees = 41 x 41 = 1681: fine; 12 x 12 = 49 x 49 = 2401: over the drawing cap but under the access limit
  assert.equal(sstEstimate(box(0, 0, 10, 10), 0.25, 1, 2000, 5000).ok, true);
  assert.equal(sstEstimate(box(0, 0, 12, 12), 0.25, 1, 2000, 5000).ok, false);
  assert.equal(sstEstimate(box(0, 0, 12, 12), 0.25, 1, 5000, 5000).ok, true);                          // only the access limit
  assert.equal(sstEstimate(box(0, 0, 12, 12), 0.25, 3, 5000, 5000).ok, false);                         // three months: 7203 rows
});

test("SST small box: 4 x 4 degrees, moved to stay inside the extent, never shrunk", () => {
  const ext = { lon_min: 50, lon_max: 100, lat_min: -5, lat_max: 25 };
  assert.equal(squareBoxAround(75, 10, ext), "73,8,77,12");
  assert.equal(squareBoxAround(50, -5, ext), "50,-5,54,-1");                                           // a corner: shifted inside
  assert.equal(squareBoxAround(100, 25, ext), "96,21,100,25");
  assert.equal(squareBoxAround(75, 10, { lon_min: 70, lon_max: 72, lat_min: 0, lat_max: 30 }), "70,8,72,12");   // narrower than 4: the whole width
  assert.deepEqual(boxCentre(parseBox("50,-5,54,-1")), { lon: 52, lat: -3 });
  assert.deepEqual(boxCentre(parseBox("178,0,-178,4")), { lon: 180, lat: 2 });
});

test("SST default box: 4 x 4 at the centre of the extent; a strip from the corner when the extent crosses 180 or has a missing edge", () => {
  assert.equal(defaultSstBox({ lon_min: 50, lon_max: 100, lat_min: -5, lat_max: 25 }), "73,8,77,12");
  assert.equal(defaultSstBox({ lon_min: 170, lon_max: -170, lat_min: 0, lat_max: 10 }), "170,0,174,4");
  assert.equal(defaultSstBox({ lon_min: 178, lon_max: -170, lat_min: 0, lat_max: 2 }), "178,0,-178,2");
  assert.equal(defaultSstBox({ lon_min: 60, lon_max: null, lat_min: 0, lat_max: 10 }), "");
});

test("SST corner box: 4 degrees from the south-west corner, cut off at the extent", () => {
  assert.equal(cornerBox({ lon_min: 50, lon_max: 100, lat_min: -5, lat_max: 25 }), "50,-5,54,-1");
  assert.equal(cornerBox({ lon_min: -179, lon_max: 179, lat_min: 10, lat_max: 10.25 }), "-179,10,-175,10.25");
  assert.equal(cornerBox({ lon_min: 60, lon_max: 62, lat_min: 8, lat_max: 24 }), "60,8,62,12");
});
