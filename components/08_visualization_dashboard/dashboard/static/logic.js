// Pure functions of the dashboard (no DOM, no network), so they can be tested with `node --test`.
// Rule: show what the API returned. Nothing here smooths, interpolates or fills a value.

const FLAGS = {
  0: { label: "not checked", shape: "square" },
  1: { label: "good", shape: "circle" },
  2: { label: "probably good", shape: "diamond" },
  3: { label: "probably bad", shape: "triangle" },
  4: { label: "bad", shape: "cross" },
  9: { label: "missing", shape: "ring" },
};

// Label and marker shape of a QC flag. An unknown value is named as unknown, never shown as good.
export function flagInfo(flag) {
  if (flag === null || flag === undefined || Number.isNaN(Number(flag))) return { code: null, label: "no flag", shape: "ring" };
  const f = FLAGS[Number(flag)];
  return f ? { code: Number(flag), ...f } : { code: Number(flag), label: `unknown flag ${Number(flag)}`, shape: "ring" };
}

export const isNum = (v) => typeof v === "number" && Number.isFinite(v);

// Text for a value: a missing value is said to be missing (never "0").
export function fmt(v, digits = 3) {
  if (!isNum(v)) return "no value";
  const a = Math.abs(v);
  if (a !== 0 && (a >= 1e6 || a < 1e-3)) return v.toExponential(digits - 1);
  return String(Number(v.toFixed(digits)));
}

// "Nice" axis: ticks at 1, 2, 5 times a power of ten that cover [min, max] with about n intervals.
export function niceAxis(min, max, n = 5) {
  if (!isNum(min) || !isNum(max)) return null;
  if (min === max) { const d = min === 0 ? 1 : Math.abs(min) * 0.1; min -= d; max += d; }
  const raw = (max - min) / n;
  const p = 10 ** Math.floor(Math.log10(raw));
  const m = raw / p;
  const step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
  const lo = Math.floor(min / step + 1e-9) * step;
  const hi = Math.ceil(max / step - 1e-9) * step;
  const ticks = [];
  for (let i = 0; lo + i * step <= hi + step * 1e-9; i++) ticks.push(Number((lo + i * step).toPrecision(12)));
  return { min: ticks[0], max: ticks[ticks.length - 1], step, ticks };
}

// Linear scale from a domain to a pixel range.
export function linear(d0, d1, r0, r1) {
  return (v) => (d1 === d0 ? (r0 + r1) / 2 : r0 + ((v - d0) / (d1 - d0)) * (r1 - r0));
}

// Split paired values into runs of points that all have numbers. A missing value ends a run, so the line has a gap there.
export function runs(xs, ys) {
  const out = [];
  let cur = [];
  for (let i = 0; i < xs.length; i++) {
    if (isNum(xs[i]) && isNum(ys[i])) cur.push([xs[i], ys[i]]);
    else if (cur.length) { out.push(cur); cur = []; }
  }
  if (cur.length) out.push(cur);
  return out;
}

// Runs for a band between two series (min and max): both must be numbers at the same index.
export function bandRuns(xs, lo, hi) {
  const out = [];
  let cur = [];
  for (let i = 0; i < xs.length; i++) {
    if (isNum(xs[i]) && isNum(lo[i]) && isNum(hi[i])) cur.push([xs[i], lo[i], hi[i]]);
    else if (cur.length) { out.push(cur); cur = []; }
  }
  if (cur.length) out.push(cur);
  return out;
}

export const extent = (values) => {
  const v = values.filter(isNum);
  return v.length ? [Math.min(...v), Math.max(...v)] : null;
};

// ---- longitude and boxes ------------------------------------------------------------------------------------------
// Longitudes are put in [-180, 180). A box with west > east crosses the 180 degree line.
function normLon(lon) {
  const x = ((((lon + 180) % 360) + 360) % 360) - 180;
  return x;
}

// The x-intervals a longitude range covers on a map from -180 to 180. min > max means it crosses 180: two pieces.
export function lonSpans(min, max) {
  const a = normLon(min), b = max === 180 && min !== 180 ? 180 : normLon(max);
  return a <= b ? [[a, b]] : [[a, 180], [-180, b]];
}

// "west,south,east,north" typed by the user -> a box, or an error text. Same limits as the API (it checks again).
export function parseBox(text) {
  const parts = String(text).split(",").map((s) => s.trim());
  if (parts.length !== 4 || parts.some((s) => !/^-?\d+(\.\d+)?$/.test(s))) return { error: "a box is west,south,east,north as plain numbers" };
  const [w, s, e, n] = parts.map(Number);
  if (s < -90 || n > 90 || s > n) return { error: "south must be at least -90, north at most 90, and south not above north" };
  if ([w, e].some((x) => x < -540 || x > 540)) return { error: "longitudes must be between -540 and 540" };
  return { west: normLon(w), south: s, east: e === 180 ? 180 : normLon(e), north: n, wraps: normLon(w) > (e === 180 ? 180 : normLon(e)) };
}

export const boxParam = (b) => `${b.west},${b.south},${b.east},${b.north}`;

// ---- requests and messages ----------------------------------------------------------------------------------------
// Query string from an object, skipping empty values; keys are sorted so the same filter always gives the same URL.
export function query(params) {
  const sp = new URLSearchParams();
  for (const k of Object.keys(params).sort()) {
    const v = params[k];
    if (v !== undefined && v !== null && String(v).trim() !== "") sp.set(k, String(v).trim());
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

// What the user reads when the API refuses. The API's own text is kept.
export function errorText(status, detail) {
  const d = typeof detail === "string" ? detail : detail && detail.detail ? String(detail.detail) : "";
  const head = {
    401: "Please log in again",
    403: "Not allowed",
    404: "Not found",
    409: "Refused: the data changed or is stale",
    413: "Too much data requested",
    422: "That filter was refused",
    429: "Too many requests, wait a minute",
    502: "The stored data failed its check, nothing was returned",
    503: "The service could not log or reach its database, nothing was returned",
    504: "The request ran out of time",
  }[status] || `Request failed (${status})`;
  return d ? `${head} (HTTP ${status}): ${d}` : `${head} (HTTP ${status})`;
}

// The file name the server chose, from Content-Disposition. Never built from user input here.
export function dispositionName(header) {
  const m = /filename="([A-Za-z0-9._-]{1,200})"/.exec(header || "");
  return m ? m[1] : null;
}

// ---- notices -------------------------------------------------------------------------------------------------------
export function citation(info) {
  return {
    data_version: info.data_version || "unknown",
    product_version: info.product_version === null || info.product_version === undefined ? "none (a dataset)" : String(info.product_version),
    qc_config_sha256: info.qc_config_sha256 || "not recorded",
    flags_used: Array.isArray(info.flags_used) ? info.flags_used.join(", ") : String(info.flags_used ?? "unknown"),
  };
}

export function notices(resp) {
  const out = [];
  if (resp && resp.truncated) {
    const total = resp.n_rows_selected ?? resp.total;
    out.push(`Only part of the selection is shown: page ${resp.page} of ${Math.ceil(total / resp.page_size)} (${total} selected). Go to the next page, narrow the filter, or download.`);
  }
  if (resp && resp.stale) out.push(`This product is stale: ${resp.stale_reason || "its source changed"}. Rebuild it before relying on it.`);
  return out;
}

// ---- grouping and colours -----------------------------------------------------------------------------------------
// One entry per profile (platform_id + source_record) from rows of a profile dataset.
export function profileList(rows) {
  const seen = new Map();
  for (const r of rows) {
    const k = `${r.platform_id}\u0000${r.source_record}`;
    if (!seen.has(k)) seen.set(k, { platform_id: r.platform_id, source_record: r.source_record, time: r.time, latitude: r.latitude, longitude: r.longitude });
  }
  return [...seen.values()].sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : a.source_record - b.source_record));
}

// The rows of one profile, shallowest first.
export const oneProfile = (rows, p) => rows.filter((r) => r.platform_id === p.platform_id && r.source_record === p.source_record).sort((a, b) => a.depth - b.depth);

const STOPS = [[68, 1, 84], [59, 82, 139], [33, 145, 140], [94, 201, 98], [253, 231, 37]];   // viridis, 5 stops
export function colour(v, lo, hi) {
  if (!isNum(v) || !isNum(lo) || !isNum(hi)) return null;                      // no value: no colour, the cell stays empty
  const t = hi === lo ? 0.5 : Math.min(1, Math.max(0, (v - lo) / (hi - lo)));
  const x = t * (STOPS.length - 1), i = Math.min(STOPS.length - 2, Math.floor(x)), f = x - i;
  const c = STOPS[i].map((a, k) => Math.round(a + (STOPS[i + 1][k] - a) * f));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

// First and last day of "YYYY-MM" for time_from / time_to.
export function monthRange(ym) {
  const m = /^(\d{4})-(\d{2})$/.exec(ym);
  if (!m) return null;
  const y = Number(m[1]), mo = Number(m[2]);
  if (mo < 1 || mo > 12) return null;
  const last = new Date(Date.UTC(y, mo, 0)).getUTCDate();
  return [`${m[1]}-${m[2]}-01`, `${m[1]}-${m[2]}-${String(last).padStart(2, "0")}`];
}

export const months = (start, end) => {
  const out = [];
  if (!start || !end) return out;
  let y = Number(start.slice(0, 4)), m = Number(start.slice(5, 7));
  const ey = Number(end.slice(0, 4)), em = Number(end.slice(5, 7));
  while (y < ey || (y === ey && m <= em)) { out.push(`${y}-${String(m).padStart(2, "0")}`); if (++m > 12) { m = 1; y++; } }
  return out;
};

// A time as UTC text. The API may send an offset (+05:30); the dashboard always says UTC.
export function utc(text) {
  if (text === null || text === undefined) return "no value";
  const t = Date.parse(text);
  return Number.isFinite(t) ? new Date(t).toISOString().replace(".000Z", "Z") : String(text);
}

// The API shows times to the second but keeps finer ones, so one profile is asked for with a window of one second.
export function plusSeconds(text, n) {
  const t = Date.parse(text);
  return Number.isFinite(t) ? new Date(t + n * 1000).toISOString().replace(".000Z", "Z") : null;
}

// A series product lists columns (wind_speed_mean, wind_speed_min ...); the user chooses the base variable (wind_speed).
export function baseVariables(names) {
  const out = [];
  for (const n of names || []) {
    const b = n.replace(/_(mean|min|max|count)$/, "");
    if (!out.includes(b)) out.push(b);
  }
  return out;
}

// The columns of one base variable, as the product lists them (the API wants these names in `variable`).
export function columnsOf(names, base) {
  return ["mean", "min", "max", "count"].map((s) => `${base}_${s}`).filter((c) => (names || []).includes(c));
}

// Time axis: ticks on whole hours or days (UTC) that fall inside [min, max] (milliseconds), at most about n of them.
export function timeAxis(min, max, n = 6) {
  if (!isNum(min) || !isNum(max)) return null;
  const H = 3600000, D = 24 * H;
  const steps = [H, 3 * H, 6 * H, 12 * H, D, 2 * D, 5 * D, 7 * D, 10 * D, 14 * D, 30 * D, 60 * D, 90 * D, 180 * D, 365 * D];
  const step = steps.find((s) => (max - min) / s <= n) || 365 * D;
  const ticks = [];
  for (let t = Math.ceil(min / step) * step; t <= max; t += step) ticks.push(t);
  return { min, max: max === min ? min + H : max, step, ticks };
}

// ---- chart room additions -----------------------------------------------------------------------------------------
// A checksum is long: show its first characters and keep the whole thing for the title and the Copy button.
export function shortSha(sha, n = 12) {
  if (typeof sha !== "string" || !sha) return "not recorded";
  return sha.length > n ? `${sha.slice(0, n)}…` : sha;
}

// The one line that goes under a figure in a report: what it is, where it came from, which version, which flags.
export function captionLine(title, key, info, synthetic) {
  const c = citation(info);
  const flags = Array.isArray(info.flags_used) ? info.flags_used.map((f) => `${f} ${flagInfo(f).label}`).join(", ") : c.flags_used;
  const line = `${title}, ${key}. data_version ${c.data_version}; product_version ${c.product_version}; qc_config_sha256 ${c.qc_config_sha256}; flags used: ${flags}.`;
  return synthetic ? `${line} The data is synthetic (made for testing, not real ocean data).` : line;
}

// A brush is dragged between two pixel positions; this is the time range it stands for, earliest first and kept inside the axis.
export function brushRange(px0, px1, pxL, pxR, tMin, tMax) {
  const at = (px) => tMin + ((Math.min(pxR, Math.max(pxL, px)) - pxL) / (pxR - pxL)) * (tMax - tMin);
  const a = at(px0), b = at(px1);
  return a <= b ? [a, b] : [b, a];
}

export const isoDay = (ms) => new Date(ms).toISOString().slice(0, 10);

// Play steps through the months one by one and stops after the last (null).
export const nextIndex = (i, n) => (i + 1 < n ? i + 1 : null);

// Runs of bins that have no good values (count 0), as time spans: from half a bin before the first to half a bin after the last.
export function gapSpans(times, counts) {
  const step = times.length > 1 ? Math.min(...times.slice(1).map((t, i) => t - times[i]).filter((d) => d > 0)) : 0;
  const out = [];
  let from = null;
  for (let i = 0; i <= times.length; i++) {
    const empty = i < times.length && counts[i] === 0;
    if (empty && from === null) from = i;
    if (!empty && from !== null) { out.push([times[from] - step / 2, times[i - 1] + step / 2]); from = null; }
  }
  return out;
}

// The point nearest to a pointer position, by horizontal distance (ties go to the earlier one). -1 when there are no points.
export function nearestIndex(xs, px) {
  let best = -1;
  xs.forEach((x, i) => { if (isNum(x) && (best < 0 || Math.abs(x - px) < Math.abs(xs[best] - px))) best = i; });
  return best;
}

export const cellReadout = (c, v, unit) => `latitude ${fmt(c.latitude, 5)}, longitude ${fmt(c.longitude, 5)}: ${fmt(c[v], 4)}${unit ? ` ${unit}` : ""}, ${c[`${v}_n_obs`] === undefined ? "observation count not given" : `${c[`${v}_n_obs`]} observations`}`;

export const pointReadout = (variable, value, unit, depth, flag) => `${variable} ${fmt(value, 4)}${unit ? ` ${unit}` : ""} at ${fmt(depth, 4)} m, flag ${flag === null || flag === undefined ? "none" : `${flag} ${flagInfo(flag).label}`}`;

// Theme: system -> light -> dark -> system. The page is dark when chosen so, or when "system" and the system is dark.
export const themeNext = (t) => ({ system: "light", light: "dark", dark: "system" })[t] || "system";
export const themeIsDark = (choice, systemDark) => (choice === "dark" ? true : choice === "light" ? false : Boolean(systemDark));

// Where a dataset can be opened: the view that fits its kind, then Explore.
export function openLinks(d) {
  const key = encodeURIComponent(d.dataset_key);
  const links = [];
  if (d.dataset_type === "profile") links.push({ label: "Open profile", href: `#/profile?key=${key}` });
  else if (d.dataset_type === "timeseries") links.push({ label: "Open series", href: `#/series?key=series_hourly__${key}` });
  else if (Array.isArray(d.variables) && d.variables.some((v) => /temperature/.test(v.name || v))) links.push({ label: "Open SST", href: `#/sst?key=sst_monthly_mean__${key}` });
  links.push({ label: "Explore", href: `#/explore?type=dataset&key=${key}` });
  return links;
}

// The footprint leaves out positions that carry QC flag 3 or 4; say so, with the count, whenever any were left out.
export function footprintNote(d) {
  const n = Number(d.excluded_positions);
  return Number.isFinite(n) && n > 0 ? `Footprint excludes ${n} flagged position${n === 1 ? "" : "s"}.` : "";
}

// ---- Profile view: default range and a picker that scales ---------------------------------------------------------
const DEFAULT_DAYS = 90;        // what the Profile view asks for when it opens
export const LIMIT_DAYS = 366;         // max_time_span_days of the access API; the view says so, it never raises it
const DAY_MS = 86400000;
const dayMs = (text) => (/^\d{4}-\d{2}-\d{2}$/.test(String(text)) ? Date.parse(`${text}T00:00:00Z`) : NaN);

// The latest `days` days of a dataset's own time extent, as dates. A dataset shorter than that is shown whole.
export function defaultRange(timeStart, timeEnd, days = DEFAULT_DAYS) {
  const end = Date.parse(timeEnd);
  if (!Number.isFinite(end)) return null;
  const last = Math.floor(end / DAY_MS) * DAY_MS;
  const start = Date.parse(timeStart);
  const first = Number.isFinite(start) ? Math.floor(start / DAY_MS) * DAY_MS : last - (days - 1) * DAY_MS;
  const from = Math.max(first, last - (days - 1) * DAY_MS);
  return { from: isoDay(from), to: isoDay(last), days: Math.round((last - from) / DAY_MS) + 1, clipped: from > first };
}

// Days a date range covers, both ends included (a date alone means the whole day); null if either end is not a date.
function rangeDays(from, to) {
  const a = dayMs(from), b = dayMs(to);
  return Number.isNaN(a) || Number.isNaN(b) || b < a ? null : Math.round((b - a) / DAY_MS) + 1;
}

function rangeSentence(range) {
  if (!range) return "";
  return range.clipped
    ? `Showing the latest ${range.days} days. The access limit is ${LIMIT_DAYS} days per request.`
    : `Showing the whole dataset (${range.days} day${range.days === 1 ? "" : "s"}). The access limit is ${LIMIT_DAYS} days per request.`;
}

// The sentence that stops a request before it is sent, or "" when the range is inside the limit.
export function rangeLimitText(from, to) {
  const n = rangeDays(from, to);
  return n !== null && n > LIMIT_DAYS ? `That range is ${n} days. The access limit is ${LIMIT_DAYS} days per request; shorten the range.` : "";
}

// profileList plus the number of flagged values (flag 3 or 4 in any *_qc column) among the rows listed for each profile.
export function pickerEntries(rows) {
  const list = profileList(rows);
  const flagged = new Map();
  for (const r of rows) {
    let n = 0;
    for (const [k, v] of Object.entries(r)) if (k.endsWith("_qc") && k !== "position_qc" && k !== "time_qc" && (v === 3 || v === 4)) n += 1;
    const k = `${r.platform_id}\u0000${r.source_record}`;
    flagged.set(k, (flagged.get(k) || 0) + n);
  }
  return list.map((p) => ({ ...p, flagged: flagged.get(`${p.platform_id}\u0000${p.source_record}`) || 0 }));
}

// Type-ahead on the platform id: every entry whose id contains the text, case ignored. Nothing typed: everything.
export function filterPlatform(entries, text) {
  const t = String(text || "").trim().toLowerCase();
  return t ? entries.filter((p) => String(p.platform_id).toLowerCase().includes(t)) : entries;
}

// Entries grouped by platform (platforms in name order, each platform's profiles in time order), then cut into pages.
export function groupedPage(entries, page, size = 50) {
  const sorted = [...entries].sort((a, b) => (a.platform_id < b.platform_id ? -1 : a.platform_id > b.platform_id ? 1 : a.time < b.time ? -1 : a.time > b.time ? 1 : a.source_record - b.source_record));
  const pages = Math.max(1, Math.ceil(sorted.length / size));
  const at = Math.min(pages, Math.max(1, page));
  const items = sorted.slice((at - 1) * size, at * size);
  const groups = [];
  for (const p of items) {
    if (!groups.length || groups[groups.length - 1].platform_id !== p.platform_id) groups.push({ platform_id: p.platform_id, items: [] });
    groups[groups.length - 1].items.push(p);
  }
  return { page: at, pages, total: sorted.length, first: items.length ? (at - 1) * size + 1 : 0, last: (at - 1) * size + items.length, groups };
}

// One line of the picker. The platform id is the group heading above it, so the line (record, date and time, position, flagged values) fits a phone.
export function entryLabel(p) {
  const n = p.flagged || 0;
  const t = String(p.time).replace("T", " ").replace(/:\d\dZ$/, "Z");
  return `#${p.source_record}  ${t}  (${Number(p.latitude).toFixed(2)}, ${Number(p.longitude).toFixed(2)})  ${n} flagged`;
}

// What the note under the dates says: the default sentence, or the range that was chosen with the limit repeated.
export function rangeNote(from, to, def) {
  if (def && from === def.from && to === def.to) return rangeSentence(def);
  const n = rangeDays(from, to);
  return n === null ? "" : `Showing ${from} to ${to} (${n} day${n === 1 ? "" : "s"}). The access limit is ${LIMIT_DAYS} days per request.`;
}

// ---- SST view: what a box costs before the request is sent ---------------------------------------------------------
const SST_BOX_DEGREES = 4;                 // the default box, and the one "Use a 4x4 box" offers

// Grid cells a box can hold at a given step (degrees): the cell centres that fit across and up, counting both edges. An upper bound.
function cellsIn(box, step) {
  if (!box || box.error || !(step > 0)) return null;
  const width = box.wraps ? box.east + 360 - box.west : box.east - box.west;
  const nx = Math.floor(width / step + 1e-9) + 1, ny = Math.floor((box.north - box.south) / step + 1e-9) + 1;
  return { nx, ny, cells: nx * ny };
}

// The check that runs before a month is requested. `months` is how many months the request covers (the view asks for one at a time).
export function sstEstimate(box, step, months, drawCap, apiCap) {
  const c = cellsIn(box, step);
  if (!c) return null;
  const rows = c.cells * months;
  const ok = c.cells <= drawCap && rows <= apiCap;
  const text = ok
    ? `This box holds up to ${c.nx} × ${c.ny} = ${c.cells} cells. For ${months} month at a time that is ${rows} rows; the view draws at most ${drawCap} cells and the access limit is ${apiCap} rows per request.`
    : `This box holds about ${c.cells} cells (${c.nx} × ${c.ny}) for ${months} month, ${rows} rows. The view draws at most ${drawCap} cells and the access limit is ${apiCap} rows per request, so nothing was requested. Use a smaller box.`;
  return { ...c, months, rows, ok, text };
}

// A square box of `size` degrees centred on (lon, lat), moved (never shrunk) to stay inside the extent; a smaller extent gives the whole extent.
export function squareBoxAround(lon, lat, ext, size = SST_BOX_DEGREES) {
  const fit = (c, lo, hi) => (hi - lo <= size ? [lo, hi] : [Math.min(Math.max(c - size / 2, lo), hi - size), Math.min(Math.max(c - size / 2, lo), hi - size) + size]);
  const [w, e] = fit(lon, ext.lon_min, ext.lon_max), [s, n] = fit(lat, ext.lat_min, ext.lat_max);
  return `${w},${s},${e},${n}`;
}

// The centre of a parsed box (a box that crosses 180 has its centre on the far side of the line).
export function boxCentre(box) {
  const e = box.wraps ? box.east + 360 : box.east;
  const lon = (box.west + e) / 2;
  return { lon: lon > 180 ? lon - 360 : lon, lat: (box.south + box.north) / 2 };
}

// The box the SST view opens on: 4 x 4 degrees at the centre of the product's extent. An extent that crosses 180 (lon_min > lon_max), or one with
// a missing edge, gets a 4-degree-wide strip from its south-west corner instead, so the box always lies inside the data.
export function defaultSstBox(ext) {
  const ok = [ext.lat_min, ext.lat_max, ext.lon_min, ext.lon_max].every(isNum);
  if (!ok) return "";
  if (ext.lon_min > ext.lon_max) {
    const e = ext.lon_min + SST_BOX_DEGREES;
    return `${ext.lon_min},${ext.lat_min},${e > 180 ? e - 360 : e},${Math.min(ext.lat_max, ext.lat_min + SST_BOX_DEGREES)}`;
  }
  return squareBoxAround((ext.lon_min + ext.lon_max) / 2, (ext.lat_min + ext.lat_max) / 2, ext);
}

// The fallback when the centre of an extent holds no cells (an extent is a plain min and max, so a product can have gaps inside it):
// 4 degrees from the south-west corner, which is where the data starts.
export const cornerBox = (ext) => `${ext.lon_min},${ext.lat_min},${Math.min(ext.lon_max, ext.lon_min + SST_BOX_DEGREES)},${Math.min(ext.lat_max, ext.lat_min + SST_BOX_DEGREES)}`;
