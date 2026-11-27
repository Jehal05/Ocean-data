"""Phase 5 mutation check: switch ONE dashboard safeguard off at a time and require that a test notices.

Text of a source file is changed in place (always restored), then the tests that guard it are run: the Node logic
tests, the static test, or the browser tests (headless Chrome, real stack). A mutation no test notices means the
safeguard is not really tested. Writes reports/phase5_mutation_check.{json,md}.
Exit 0 when every mutation was caught, 1 otherwise, 2 when the database stand-in is missing.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import db_stub  # noqa: E402

S = "components/08_visualization_dashboard/dashboard/static"
B = "tests/integration/test_dashboard_browser.py"
STATIC = "tests/unit/test_dashboard_static.py"
CONTRAST = "tests/unit/test_dashboard_contrast.py"
NODE = "tests/js/logic.test.mjs"
ACC = "components/07_data_access_api/access_api"
API = "tests/integration/test_access_api.py"
G = "components/01_data_sources/realistic_data.py"
R = "tests/unit/test_realistic_data.py"
SC = "tests/unit/test_score_realistic.py"
RQ = "tests/integration/test_realistic_qc.py"
QN = "tests/unit/test_qc_new_tests.py"
QT = "components/03_qc_framework/scats_qc/tests.py"
QC = "components/03_qc_framework/scats_qc/qc_config.yaml"
ENG = "components/03_qc_framework/scats_qc/engine.py"
FP = "tests/unit/test_footprint.py"
PB = "tests/integration/test_profile_sst_realistic_browser.py"

# (name, file, old text (must occur once), new text, guarding tests: pytest ids, or "node")
MUTATIONS = [
    ("API strings are inserted as text, not markup", f"{S}/svg.js", "e.append(c instanceof Node ? c : document.createTextNode(String(c)))",
     "e.append(c instanceof Node ? c : (() => { const t = document.createElement('template'); t.innerHTML = String(c); return t.content; })())",
     [f"{B}::test_hostile_titles_and_platform_ids_are_text_and_run_nothing", f"{STATIC}::test_no_inner_html_outer_html_insert_adjacent_html_document_write_or_eval"]),
    ("CSRF header sent on every request", f"{S}/api.js", 'const HEADERS = { "X-Requested-With": "scats-ui" };', "const HEADERS = {};",
     [f"{B}::test_logout_needs_the_csrf_header_and_really_ends_the_session", f"{STATIC}::test_state_changing_calls_send_the_csrf_header"]),
    ("page Content-Security-Policy", f"{ACC}/main.py", "headers={\"Content-Security-Policy\": PAGE_CSP})", "headers={})",
     [f"{B}::test_csp_is_enforced_on_the_pages_and_no_view_causes_a_violation"]),
    ("truncation notice", f"{S}/logic.js", "  if (resp && resp.truncated) {\n    const total", "  if (false) {\n    const total",
     [NODE, f"{B}::test_a_truncated_page_says_so_and_offers_the_next_page"]),
    ("stale notice", f"{S}/logic.js", "  if (resp && resp.stale) out.push(", "  if (false) out.push(",
     [NODE, f"{B}::test_a_stale_product_is_refused_with_the_reason_and_shown_with_a_notice_when_asked"]),
    ("a missing value is a gap, not a zero (line)", f"{S}/logic.js", "    if (isNum(xs[i]) && isNum(ys[i])) cur.push([xs[i], ys[i]]);",
     "    if (isNum(xs[i])) cur.push([xs[i], isNum(ys[i]) ? ys[i] : 0]);",
     [NODE, f"{B}::test_series_band_line_gap_and_counts_match_the_hand_computed_hours"]),
    ("flag shown with its label", f"{S}/views.js", "`${f.code} ${f.label}`", "`${f.code}`",
     [f"{B}::test_profile_with_all_values_shows_the_flag_by_shape_and_label"]),
    ("unknown flag is never shown as good", f"{S}/logic.js", "label: `unknown flag ${Number(flag)}`", "label: \"good\"", [NODE]),
    ("footprint that crosses 180 is drawn in two pieces", f"{S}/logic.js", "  return a <= b ? [[a, b]] : [[a, 180], [-180, b]];", "  return [[a, b]];",
     [NODE, f"{B}::test_a_footprint_and_a_box_that_cross_180_degrees_are_each_drawn_in_two_pieces"]),
    ("box that crosses 180 is drawn in two pieces", f"{S}/views.js", "    const spans = box.wraps ? [[box.west, 180], [-180, box.east]] : [[box.west, box.east]];\n    for (const [a, b] of spans) svg.append",
     "    const spans = [[box.west, box.east]];\n    for (const [a, b] of spans) svg.append", [f"{B}::test_a_footprint_and_a_box_that_cross_180_degrees_are_each_drawn_in_two_pieces"]),
    ("session expiry sends the user to login", f"{S}/views.js", 'dispatchEvent(new CustomEvent("scats-unauthorised"))', "void 0",
     [f"{B}::test_an_expired_session_sends_the_user_back_to_the_login_page"]),
    ("products are asked without the quality parameter", f"{S}/views.js", 'quality: type === "product" ? "" : val("quality")', 'quality: val("quality")',
     [f"{B}::test_a_stale_product_is_refused_with_the_reason_and_shown_with_a_notice_when_asked"]),
    ("only the newest request draws (map)", f"{S}/views.js", "      if (mine !== seq) return;\n      clear(out);\n      msg.notes(notices(r));\n      drawMap(", "      clear(out);\n      msg.notes(notices(r));\n      drawMap(",
     [f"{B}::test_an_older_answer_arriving_late_never_overwrites_the_newer_one"]),

    ("/health: only a loopback caller is told about default passwords", f"{ACC}/main.py", "    if not _is_loopback(request):\n        return None\n", "",
     [f"{API}::test_only_a_loopback_caller_is_told_about_default_passwords_and_a_forwarded_header_changes_nothing"]),
    ("/health: a relayed request (forwarding header) is not the console", f"{ACC}/main.py", '    return not any(k.startswith("x-forwarded-") or k in ("forwarded", "x-real-ip") for k in (h.lower() for h in request.headers))', "    return True",
     [f"{API}::test_only_a_loopback_caller_is_told_about_default_passwords_and_a_forwarded_header_changes_nothing"]),
    ("/health: the default-password answer is cached", f"{ACC}/main.py", '    if _dp_cache["at"] is not None and now - _dp_cache["at"] < DEFAULT_PASSWORDS_CACHE_S:\n        return _dp_cache["value"]\n', "",
     [f"{API}::test_default_password_answer_is_cached_and_a_failure_is_not"]),
    ("/health: a failed lookup is not cached", f"{ACC}/main.py", "    except Exception:  # noqa: BLE001\n        return None\n    _dp_cache.update(at=now, value=value)",
     "    except Exception:  # noqa: BLE001\n        _dp_cache.update(at=now, value=None)\n        return None\n    _dp_cache.update(at=now, value=value)",
     [f"{API}::test_default_password_answer_is_cached_and_a_failure_is_not"]),
    ("login page shows no warning unless the server says true", f"{S}/app.js", "(await r.json()).default_passwords === true", "(await r.json()).default_passwords !== undefined",
     [f"{B}::test_login_page_shows_no_password_warning_when_the_server_says_null_or_false"]),
    ("an export nobody imports is dead code", f"{S}/logic.js", "function normLon(lon) {", "export function neverUsed() { return 1; }\nfunction normLon(lon) {", [f"{STATIC}::test_every_export_of_logic_and_svg_is_imported_by_another_app_file"]),
    ("SST row cap", f"{S}/views.js", "      while (resp.truncated && rows.length < ctx.maxSeriesRows) {\n        resp = await page(resp.next_page);\n        if (mine !== seq) return;",
     "      while (resp.truncated) {\n        resp = await page(resp.next_page);\n        if (mine !== seq) return;", [f"{B}::test_sst_reading_stops_at_the_cap_says_so_and_asks_for_no_more_pages"]),
    ("SST partial-draw notice", f"{S}/views.js", "      if (resp.truncated) out.append(h(\"p\", { class: \"notice\", role: \"status\" }, `Only the first ${rows.length} of ${r.n_rows_selected} cells",
     "      if (false) out.append(h(\"p\", { class: \"notice\", role: \"status\" }, `Only the first ${rows.length} of ${r.n_rows_selected} cells", [f"{B}::test_sst_reading_stops_at_the_cap_says_so_and_asks_for_no_more_pages"]),
    ("series row cap", f"{S}/views.js", "  while (resp.truncated && rows.length < ctx.maxSeriesRows) {\n    resp = await page(resp.next_page);\n    if (cancelled()) return;",
     "  while (resp.truncated) {\n    resp = await page(resp.next_page);\n    if (cancelled()) return;", [f"{B}::test_series_stops_at_the_row_cap_says_so_and_asks_for_no_more_pages"]),
    ("series partial-draw notice", f"{S}/views.js", "  if (resp.truncated) out.append(h(\"p\", { class: \"notice\", role: \"status\" }, `Only the first ${rows.length} of ${r.n_rows_selected} rows",
     "  if (false) out.append(h(\"p\", { class: \"notice\", role: \"status\" }, `Only the first ${rows.length} of ${r.n_rows_selected} rows", [f"{B}::test_series_stops_at_the_row_cap_says_so_and_asks_for_no_more_pages"]),
    ("band outline", f"{S}/style.css", "stroke: var(--band-edge); stroke-width: 1; }", "stroke: none; stroke-width: 1; }", [f"{CONTRAST}::test_the_check_can_fail_the_colours_it_replaced_were_below_the_limit"]),
    ("link target size in the map table ", f"{S}/style.css", "table.list td a { display: inline-block; min-width: 24px; min-height: 24px; padding: 3px 6px; }", "table.list td a { }",
     [f"{B}::test_links_in_the_map_table_are_at_least_24_px_square"]),
    ("test helper `until` fails on a real page error", B, "            if not any(m in str(e) for m in BETWEEN_PAGES):\n", "            if False:\n",
     [f"{B}::test_until_retries_a_navigation_but_nothing_else", f"{B}::test_until_fails_at_once_on_a_real_page_that_throws"]),
    ("a footprint that crosses 180 is matched by an overlapping box", f"{ACC}/service.py", "(lon_min > lon_max AND (lon_min <= %s OR lon_max >= %s))", "(lon_min > lon_max AND (lon_min <= %s AND lon_max >= %s))",
     [f"{API}::test_a_footprint_that_crosses_180_is_found_by_every_box_that_overlaps_it"]),
    ("a plain footprint is matched by a box that crosses 180", f"{ACC}/service.py", "pieces = [(b.west, b.east)] if b.west <= b.east else [(b.west, 180.0), (-180.0, b.east)]", "pieces = [(b.west, b.east)]",
     [f"{API}::test_a_plain_footprint_is_found_by_a_box_that_crosses_180_exactly_as_before"]),
    ("SST cells have an outline", f"{S}/style.css", ".cell { stroke: var(--cell-outline); stroke-width: 0.4; }", ".cell { stroke: none; }", [f"{CONTRAST}::test_every_end_of_the_sst_colour_scale_is_seen_against_the_page"]),
    ("SST colour bar has a frame", f"{S}/views.js", 'svg.append(s("rect", { class: "plot", x: 64, y: 6, width: 600, height: 26, fill: "none" }));', "void 0;",
     [f"{B}::test_sst_reading_stops_at_the_cap_says_so_and_asks_for_no_more_pages"]),

    # ---- Chart room (UI redesign) ----
    ("a flag chip carries the marker shape, not only words", f"{S}/views.js", 'marker(f.shape, 6, 6, `flag${f.code ?? "none"}`)), text);', 's("g")), text);',
     [f"{B}::test_flag_chips_carry_the_marker_shape_and_the_words_in_the_legend_the_table_and_the_strip"]),
    ("table flag cells are chips", f"{S}/views.js", "? chip(r[c]) : isNum(r[c])", "? String(r[c]) : isNum(r[c])",
     [f"{B}::test_flag_chips_carry_the_marker_shape_and_the_words_in_the_legend_the_table_and_the_strip"]),
    ("the legend names all six flags", f"{S}/views.js", "[0, 1, 2, 3, 4, 9].map(chip)", "[1, 2, 3, 4, 9].map(chip)",
     [f"{B}::test_flag_chips_carry_the_marker_shape_and_the_words_in_the_legend_the_table_and_the_strip"]),
    ("the provenance strip shows the whole checksum in its title", f"{S}/views.js", "title: c.qc_config_sha256 }, shortSha(info.qc_config_sha256))", 'title: "" }, shortSha(info.qc_config_sha256))',
     [f"{B}::test_every_figure_has_a_provenance_strip_with_versions_a_short_checksum_and_flag_chips"]),
    ("a dataset's flags used are shown as chips", f"{S}/views.js", "const info = Array.isArray(info0.flags_used) || quality === null ? info0 : { ...info0, flags_used: flagsFor(quality) };", "const info = info0;",
     [f"{B}::test_every_figure_has_a_provenance_strip_with_versions_a_short_checksum_and_flag_chips"]),
    ("'Copied' is announced as a status", f"{S}/views.js", 'const note = h("span", { class: "prov-copied", role: "status" });', 'const note = h("span", { class: "prov-copied" });',
     [f"{B}::test_the_copy_buttons_copy_the_checksum_and_a_one_line_caption_and_say_so"]),
    ("a refused clipboard falls back to a selected text field", f"{S}/views.js", "  box.focus();\n  box.select();\n", "  box.focus();\n",
     [f"{B}::test_when_the_clipboard_is_refused_the_text_is_shown_selected_in_a_visible_field"]),
    ("the caption says when the data is synthetic", f"{S}/logic.js", "return synthetic ? `${line} The data is synthetic (made for testing, not real ocean data).` : line;", "return line;", [NODE, f"{B}::test_the_copy_buttons_copy_the_checksum_and_a_one_line_caption_and_say_so"]),
    ("Escape closes the map card", f"{S}/views.js", 'if (e.key === "Escape" && !card.hidden)', 'if (e.key === "Never" && !card.hidden)',
     [f"{B}::test_a_footprint_card_opens_on_hover_and_on_focus_enter_pins_it_and_escape_closes_it"]),
    ("the map has a degree graticule every 30 degrees", f"{S}/views.js", "for (let v = Math.ceil(xa.min / 30) * 30; v <= xa.max; v += 30)", "for (let v = Math.ceil(xa.min / 30) * 30; v <= xa.max; v += 25)",
     [f"{B}::test_the_map_has_an_ocean_a_degree_graticule_and_a_legend_by_type"]),
    ("a grid footprint is dotted (a pattern, not only a colour)", f"{S}/style.css", ".fp.type-grid .fprect { fill: url(#fpdots); }", ".fp.type-grid .fprect { }",
     [f"{B}::test_the_map_has_an_ocean_a_degree_graticule_and_a_legend_by_type"]),
    ("the profile crosshair highlights the table row", f"{S}/views.js", 'table.querySelector(`tr[data-row="${i}"]`)?.classList.add("hl");', 'table.querySelector(`tr[data-row="${i}"]`)?.classList.add("x");',
     [f"{B}::test_the_profile_crosshair_readout_and_table_row_follow_the_pointer_and_the_arrow_keys"]),
    ("the profile readout carries the flag chip", f"{S}/views.js", "f === null || f === undefined ? null : chip(f)", "null",
     [f"{B}::test_the_profile_crosshair_readout_and_table_row_follow_the_pointer_and_the_arrow_keys"]),
    ("the series brush sets From", f"{S}/views.js", 'document.getElementById("time_from").value = isoDay(a);', "void 0;",
     [f"{B}::test_dragging_a_brush_on_the_series_sets_from_and_to_and_asks_again"]),
    ("the range inputs set From", f"{S}/views.js", 'document.getElementById("time_from").value = tFrom.textContent;', "void 0;",
     [f"{B}::test_two_range_inputs_are_the_keyboard_route_to_the_same_zoom"]),
    ("a bin with no good values is a hatched strip", f"{S}/views.js", 'svg.append(s("rect", { class: "gap",', 'svg.append(s("rect", { class: "nogap",',
     [f"{B}::test_a_bin_with_no_good_values_is_a_hatched_strip_labelled_in_words"]),
    ("the hatched strip is labelled in words", f"{S}/views.js", 's("title", {}, "no good values")', 's("title", {}, "")',
     [f"{B}::test_a_bin_with_no_good_values_is_a_hatched_strip_labelled_in_words"]),
    ("Play stops after the last month", f"{S}/logic.js", "export const nextIndex = (i, n) => (i + 1 < n ? i + 1 : null);", "export const nextIndex = (i, n) => (i + 1 < n ? i + 1 : 0);",
     [NODE, f"{B}::test_play_steps_one_month_at_a_time_and_stops_at_the_last_month"]),
    ("Play is disabled under reduced motion", f"{S}/views.js", "disabled: reduce || monthList.length < 2", "disabled: monthList.length < 2",
     [f"{B}::test_play_is_disabled_with_a_visible_reason_when_the_system_asks_for_less_motion"]),
    ("a late SST answer is dropped", f"{S}/views.js",
     "    const mine = ++seq;\n    msg.clear(); busy(out);\n    const p = list.find((x) => x.product_key === val(\"product\"));\n    const box = parseBox",
     "    const mine = seq;\n    msg.clear(); busy(out);\n    const p = list.find((x) => x.product_key === val(\"product\"));\n    const box = parseBox",
     [f"{B}::test_a_late_answer_for_an_earlier_month_never_overwrites_the_newer_one"]),
    ("the SST cell readout gives the numbers", f"{S}/views.js", 'readout.textContent = cellReadout(rows[i], v, r.units[v] || "");', 'readout.textContent = "";',
     [f"{B}::test_a_cell_readout_gives_latitude_longitude_value_with_unit_and_observation_count"]),
    ("the SST map can be moved through with the arrow keys", f"{S}/views.js", "if (next >= 0) pick(next);", ";",
     [f"{B}::test_a_cell_readout_gives_latitude_longitude_value_with_unit_and_observation_count"]),
    ("a download card shows the rows limit", f"{S}/views.js", "h(\"p\", { class: \"dllimit\" }, `Rows limit for a download: ${lim.max_rows_download}`)", 'h("p", { class: "dllimit" }, "")',
     [f"{B}::test_explore_has_four_steps_and_download_cards_with_the_file_type_the_rows_and_the_limit"]),
    ("the explore status line says which page of how many", f"{S}/views.js", "`Page ${r.page} of ${pages} (${r.n_rows_selected} rows selected)`", "`Page ${r.page} of 1 (${r.n_rows_selected} rows selected)`",
     [f"{B}::test_the_explore_status_line_says_which_page_of_how_many"]),
    ("a skeleton stands in while a request is open", f"{S}/views.js", "const busy = (out) => { clear(out); out.append(skeleton()); };", "const busy = (out) => { clear(out); };",
     [f"{B}::test_a_skeleton_stands_in_while_a_request_is_open_and_is_gone_after_the_answer"]),
    ("an empty state names a next step", f"{S}/views.js", 'h("p", { class: "hint" }, step)', "null",
     [f"{B}::test_an_empty_result_says_so_and_offers_a_next_step"]),
    ("the chosen theme is remembered", f"{S}/app.js", "try { localStorage.setItem(THEME_KEY, themeChoice); }", "try { void 0; }",
     [f"{B}::test_the_theme_button_cycles_system_light_dark_and_the_choice_survives_a_reload"]),
    ("the page survives a throwing localStorage", f"{S}/app.js", 'try { const v = localStorage.getItem(THEME_KEY); if (v === "light" || v === "dark") themeChoice = v; } catch { /* storage may be blocked; the page still works */ }',
     'const v = localStorage.getItem(THEME_KEY); if (v === "light" || v === "dark") themeChoice = v;',
     [f"{B}::test_the_page_works_when_local_storage_throws"]),
    ("the sidebar is hidden before sign-in", f"{S}/app.js", 'document.body.classList.toggle("anon", !ME);', 'document.body.classList.toggle("anon", false);',
     [f"{B}::test_the_sidebar_is_not_shown_to_someone_who_is_not_signed_in"]),
    ("the narrow-screen layout (bottom bar)", f"{S}/style.css", "@media (max-width: 760px) {", "@media (max-width: 1px) {",
     [f"{B}::test_no_view_scrolls_sideways_at_360_px_and_the_bottom_bar_is_reachable"]),
    ("the dark theme sets every colour token", f"{S}/style.css", "--bg: #0e1923; --surface: #15232f;", "--bg: #0e1923;",
     [f"{CONTRAST}::test_the_dark_theme_overrides_every_colour_token_of_the_light_one"]),
    ("dark-theme secondary text is readable", f"{S}/style.css", "--muted: #a8b6c1;", "--muted: #44525d;",
     [f"{CONTRAST}::test_normal_text_has_at_least_4_5_to_1"]),
    ("the dark-theme focus outline is visible", f"{S}/style.css", "--focus: #ffb454;", "--focus: #2a1a00;",
     [f"{CONTRAST}::test_chart_marks_and_the_focus_outline_have_at_least_3_to_1"]),
    ("the light-theme focus outline is visible", f"{S}/style.css", "--focus: #b35c00;", "--focus: #e08a00;",
     [f"{CONTRAST}::test_chart_marks_and_the_focus_outline_have_at_least_3_to_1"]),
    ("a gap strip is placed half a bin each side", f"{S}/logic.js", "out.push([times[from] - step / 2, times[i - 1] + step / 2]);", "out.push([times[from], times[i - 1]]);", [NODE]),
    ("a brush dragged right to left is put in order", f"{S}/logic.js", "return a <= b ? [a, b] : [b, a];", "return [a, b];", [NODE]),
    ("the system theme follows the system", f"{S}/logic.js", "(choice === \"dark\" ? true : choice === \"light\" ? false : Boolean(systemDark))", "(choice === \"dark\" ? true : choice === \"light\" ? false : false)", [NODE]),
    # ---- the realistic synthetic data set (components/01_data_sources/realistic_data.py) ----
    ("realistic data: Argo files keep is_synthetic", G, '"is_synthetic": "true", "Conventions": "Argo-3.1 (style only)"', '"Conventions": "Argo-3.1 (style only)"', [f"{R}::test_every_file_says_it_is_synthetic"]),
    ("realistic data: one fixed seed", G, "    rng = np.random.default_rng(seed)\n    KEY.clear()", "    rng = np.random.default_rng()\n    KEY.clear()", [f"{R}::test_same_seed_same_sha256_for_every_file_and_the_answer_key"]),
    ("realistic data: platform ids are fictional", G, 'wmo = f"SYN-{prefix}{f + 1:03d}"', 'wmo = f"{2900000 + f}"', [f"{R}::test_no_real_identifiers_only_fictional_ones"]),
    ("realistic data: flag 2 rate in its band", G, '"2": 0.030}', '"2": 0.0005}', [f"{R}::test_argo_provider_flag_rates_are_in_the_bands"]),
    ("realistic data: profiles are made statically stable", G, "return temp, remove_inversions(temp, sal, z, lat, lon)", "return temp, sal", [f"{R}::test_argo_profiles_are_stably_stratified_except_where_a_fault_was_injected"]),
    ("realistic data: deep water is cold", G, "t_deep = 1.5 + 3.5 *", "t_deep = 4.5 + 3.5 *", [f"{R}::test_ship_ctd_deep_water_is_cold_and_casts_go_deep"]),
    ("realistic data: the SST file stays compressed (size budget)", G, '"zlib": True, "complevel": 4, "shuffle": True, "chunksizes"', '"zlib": False, "chunksizes"', [f"{R}::test_size_and_runtime_budget"]),
    ("realistic data: fault labels never leak into a data file", G, '            fh.write("# units: depth_m=m,', '            fh.write("# injected spike\\n# units: depth_m=m,', [f"{R}::test_the_labels_of_the_faults_are_never_inside_the_data_files"]),
    ("realistic data: monsoon wind reversal", G, "u = (sw * 8.5 * np.cos", "u = (-sw * 8.5 * np.cos", [f"{R}::test_buoys_monsoon_reversal_cyclones_outages_and_the_silent_buoy"]),
    ("realistic data: at most one cyclone per basin per year", G, '("2024-05-24T06:00", {"BB01": 0.45, "BB02": 1.0}),', '("2024-05-24T06:00", {"BB01": 0.45, "BB02": 1.0}), ("2024-09-24T06:00", {"BB02": 1.0}),', [f"{R}::test_buoys_monsoon_reversal_cyclones_outages_and_the_silent_buoy"]),
    ("realistic data: one buoy silent for three weeks", G, "keep[a:a + 21 * 24] = False", "keep[a:a + 2 * 24] = False", [f"{R}::test_buoys_monsoon_reversal_cyclones_outages_and_the_silent_buoy"]),
    ("realistic data: summer upwelling off Somalia", G, "up = (4.0 * sw", "up = (0.0 * sw", [f"{R}::test_sst_monsoon_cycle_warm_pool_upwelling_and_cloud_gaps"]),
    ("realistic data: spring warm pool above 30 degC", G, "warm_pool = 1.0 * gauss", "warm_pool = 0.0 * gauss", [f"{R}::test_sst_monsoon_cycle_warm_pool_upwelling_and_cloud_gaps"]),
    ("realistic data: Gulf outflow tongue near 250 m", G, "sal = sal + 0.55 * np.exp(-d_gulf / 10.0) * pg", "sal = sal + 0.0 * np.exp(-d_gulf / 10.0) * pg", [f"{R}::test_water_masses_and_the_deep_ocean"]),
    ("scoring: every flag next to a fault is not called collateral", "tests/score_realistic.py", "        if test == \"density_inversion\" and rec == frec", "        if test == \"density_inversion\"", [f"{SC}::test_a_density_flag_two_levels_away_or_in_another_profile_is_natural"]),
    ("scoring: a flag of any other test is never collateral", "tests/score_realistic.py", "    kinds = COLLATERAL.get(test)\n    if not kinds:\n        return False", "    kinds = COLLATERAL.get(test)\n    if not kinds:\n        return True", [f"{SC}::test_other_tests_are_never_collateral"]),
    ("realistic data: casts are in time order (no natural monotonic flags)", G, "            elapsed += step if s else 0.0", "            elapsed = step * (s % 3)", [f"{R}::test_ship_ctd_casts_follow_one_another_in_time"]),
    ("footprint: flagged positions are left out", ENG, "keep = valid & ~np.isin(flag, (3, 4))", "keep = valid",
     [f"{FP}::test_flagged_positions_do_not_stretch_the_footprint", f"{RQ}::test_argo_footprints_stay_inside_the_ocean_the_floats_were_in"]),
    ("footprint: flag 3 is left out as well as flag 4", ENG, "np.isin(flag, (3, 4))", "np.isin(flag, (4,))", [f"{FP}::test_flag_3_is_excluded_too_and_flag_0_2_are_kept"]),
    ("footprint: no good position gives no footprint, not a box", ENG, "float(lat[keep].min()) if keep.any() else nan", "float(lat[keep].min()) if keep.any() else 0.0",
     [f"{FP}::test_every_position_flagged_gives_no_footprint_not_a_zero_box"]),
    ("footprint: the number left out is recorded", ENG, 'ds.attrs["geospatial_excluded_positions"] = excluded', 'ds.attrs["geospatial_excluded_positions"] = 0',
     [f"{FP}::test_flagged_positions_do_not_stretch_the_footprint"]),
    ("footprint note on the map card says how many", f"{S}/logic.js", "`Footprint excludes ${n} flagged position${n === 1 ? \"\" : \"s\"}.`", "\"\"", [NODE]),
    ("profile: default range is the latest 90 days", f"{S}/logic.js", "const from = Math.max(first, last - (days - 1) * DAY_MS);", "const from = first;", [NODE]),
    ("profile: the 366-day limit is named before a request", f"{S}/logic.js", "return n !== null && n > LIMIT_DAYS ?", "return n !== null && n > LIMIT_DAYS + 100000 ?", [NODE]),
    ("profile: the dates are filled in when the view opens", f"{S}/views.js", 'input("time_from", params.get("time_from") || def0?.from || "", { type: "date" })', 'input("time_from", params.get("time_from") || "", { type: "date" })',
     [f"{PB}::test_profile_opens_without_a_413_on_the_latest_90_days_and_says_so"]),
    ("profile: the picker type-ahead filters by platform id", f"{S}/logic.js", "return t ? entries.filter((p) => String(p.platform_id).toLowerCase().includes(t)) : entries;", "return entries;", [NODE]),
    ("profile: the picker is cut into pages of 50", f"{S}/logic.js", "const items = sorted.slice((at - 1) * size, at * size);", "const items = sorted;", [NODE]),
    ("profile: the picker counts flag 3 as well as flag 4", f"{S}/logic.js", "(v === 3 || v === 4)) n += 1;", "v === 4) n += 1;", [NODE]),
    ("profile: Next moves the list on", f"{S}/views.js", "next.addEventListener(\"click\", () => { pickPage += 1; fill(); sel.focus(); });", "next.addEventListener(\"click\", () => { fill(); sel.focus(); });", [f"{PB}::test_previous_and_next_move_by_50_and_work_from_the_keyboard"]),
    ("sst: a box over a limit is refused before the request", f"{S}/logic.js", "const ok = c.cells <= drawCap && rows <= apiCap;", "const ok = true;", [NODE, "tests/integration/test_dashboard_browser.py::test_sst_names_a_box_over_the_limit_before_asking_the_api"]),
    ("sst: cells are counted from both edges", f"{S}/logic.js", "const nx = Math.floor(width / step + 1e-9) + 1, ny = Math.floor((box.north - box.south) / step + 1e-9) + 1;", "const nx = Math.floor(width / step + 1e-9), ny = Math.floor((box.north - box.south) / step + 1e-9);", [NODE]),
    ("sst: the small box stays inside the extent", f"{S}/logic.js", "[Math.min(Math.max(c - size / 2, lo), hi - size), Math.min(Math.max(c - size / 2, lo), hi - size) + size]", "[c - size / 2, c + size / 2]", [NODE]),
    ("sst: the view stops asking when the box is over a limit", f"{S}/views.js", "if (est && !est.ok) {", "if (false) {", ["tests/integration/test_dashboard_browser.py::test_sst_names_a_box_over_the_limit_before_asking_the_api"]),
    ("sst: Play stops when the box is too big", f"{S}/views.js", "if (est && !est.ok) { stopPlay(); play.textContent = \"Play\"; clear(out);", "if (est && !est.ok) { clear(out);", [f"{PB}::test_play_stops_when_the_box_is_too_big"]),
    ("sst: an empty default box moves to the corner and says so", f"{S}/views.js", "if (mine + 1 === seq) msg.notes([sayCorner]);", "", ["tests/integration/test_dashboard_browser.py::test_sst_moves_an_empty_default_box_to_the_corner_and_says_so"]),
    ("sst: the partial-selection notice reflects the last page read", f"{S}/views.js", "msg.notes(notices({ ...r, truncated: resp.truncated, next_page: resp.next_page }));", "msg.notes(notices(r));", [f"{PB}::test_a_grid_read_over_two_api_pages_is_whole_and_does_not_claim_to_be_partial"]),
    ("profile: the picker line shows the number of flagged values", f"{S}/logic.js", "${n} flagged`;", "`;", [NODE, f"{PB}::test_the_picker_lists_date_position_and_flagged_count_grouped_by_platform"]),
    ("QC stuck_value: a run must reach min_run", QT, 'if b - a >= lim["min_run"]:\n                            for k in range(a + 1, b):\n                                res.findings.append(self.finding(cfg, name, (i, k)', 'if b - a >= 1:\n                            for k in range(a + 1, b):\n                                res.findings.append(self.finding(cfg, name, (i, k)', [f"{QN}::test_a_mixed_layer_of_identical_rounded_values_shorter_than_the_limit_is_not_stuck"]),
    ("QC stuck_value: a gap in time ends a run", QT, "gap[1:] = np.diff(t[m]) > spec[\"timeseries\"][\"max_gap_hours\"]", "gap[1:] = False", [f"{QN}::test_identical_values_either_side_of_a_gap_in_time_are_not_one_run"]),
    ("QC stuck_value: a run of fill values is not stuck", QT, "        if np.isfinite(values[i]):\n            while j < n and np.isfinite(values[j]) and values[j] == values[i] and not (breaks is not None and breaks[j]):",
     "        if True:\n            while j < n and (values[j] == values[i] or (np.isnan(values[j]) and np.isnan(values[i]))) and not (breaks is not None and breaks[j]):", [f"{QN}::test_a_run_of_fill_values_is_missing_not_stuck"]),
    ("QC stuck_value: directions are not tested", QC, "      wind_speed:              {min_run: 48,", "      wind_direction:          {min_run: 6, rationale: x, source: y}\n      wind_speed:              {min_run: 48,", [f"{QN}::test_a_constant_direction_is_not_tested"]),
    ("QC stuck_value: the flag is on every value but the first", QT, "for k in range(a + 1, b):\n                                res.findings.append(self.finding(cfg, name, (i, k)", "for k in range(a, b):\n                                res.findings.append(self.finding(cfg, name, (i, k)", [f"{QN}::test_a_profile_run_of_exactly_min_run_temperatures_flags_every_value_but_the_first"]),
    ("QC salinity_drift: the threshold", QC, "  threshold_psu: 0.05", "  threshold_psu: 0.001", [f"{QN}::test_a_drift_smaller_than_the_threshold_is_not_seen", f"{RQ}::test_the_four_families_that_were_not_covered_before_qc_0_3_0_are_found_and_the_key_has_no_uncovered_fault_left"]),
    ("QC salinity_drift: persistence needed", QC, "  min_consecutive: 3\n  rationale: \"Residual", "  min_consecutive: 1\n  rationale: \"Residual", [f"{QN}::test_one_odd_profile_is_not_a_drift"]),
    ("QC pressure_offset: the threshold", QC, "  threshold_dbar: 2.0", "  threshold_dbar: 20.0", [f"{QN}::test_a_float_whose_pressure_reads_high_is_flagged_on_temperature_and_salinity_of_those_profiles"]),
    ("QC pressure_offset: shallow cycles are not full depth", QT, "full = np.isfinite(b) & (b >= np.nanmedian(b) - sp[\"full_depth_tolerance_dbar\"])", "full = np.isfinite(b)", [f"{RQ}::test_the_four_families_that_were_not_covered_before_qc_0_3_0_are_found_and_the_key_has_no_uncovered_fault_left"]),
    ("QC sea_temperature_drift: a short record is not tested", QC, "  min_span_days: 400", "  min_span_days: 10", [f"{QN}::test_a_record_just_under_min_span_days_is_not_tested_even_with_a_huge_drift"]),
    ("QC sea_temperature_drift: persistence needed", QC, "  min_consecutive_days: 7", "  min_consecutive_days: 1", [f"{RQ}::test_natural_false_positives_are_zero_and_the_collateral_is_named"]),
    ("QC new tests are registered in the database (migration 008)", "db/init/008_qc_tests_stuck_drift_offset.sql", "  ('salinity_drift',        'instrument', 'soft',", "  ('salinity_drift_x',      'instrument', 'soft',", [f"{'tests/unit/test_qc.py'}::test_all_tests_match_the_database_registry"]),
    ("realistic data: bathymetry has ridges", G, "depth = depth - h * ridge", "depth = depth - 0.0 * h * ridge", [f"{R}::test_bathymetry_has_shelf_slope_and_ridges"]),
]


def run(tests: list[str]) -> tuple[int, str]:
    py = [t for t in tests if t != NODE]
    rc, note = 0, ""
    if NODE in tests:
        r = subprocess.run(["node", "--test", NODE], cwd=ROOT, capture_output=True, text=True)
        if r.returncode:
            return r.returncode, "node test: " + next((ln.strip() for ln in r.stdout.splitlines() if ln.strip().startswith("not ok")), "failed")
    if py:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *py], cwd=ROOT, capture_output=True, text=True)
        failed = [ln.split(" - ")[0].replace("FAILED ", "") for ln in r.stdout.splitlines() if ln.startswith("FAILED")]
        rc, note = r.returncode, (failed[0] if failed else ([ln for ln in r.stdout.splitlines() if ln.strip()][-1:] or [""])[0])
    return rc, note


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    if not db_stub.available():
        print("SKIP: no local PostgreSQL 16 binaries")
        return 2
    only = sys.argv[sys.argv.index("--only") + 1].split("|") if "--only" in sys.argv else None      # re-run a few after fixing their tests; merged into the report
    results, bad = [], False
    for name, rel, old, new, tests in MUTATIONS:
        if only and not any(o in name for o in only):
            continue
        path = ROOT / rel
        original, digest = path.read_text(), sha(path)
        count = original.count(old)
        if count != 1:
            results.append({"mutation": name, "file": rel, "caught": False, "note": f"the text to change occurs {count} times (must be 1)"})
            print(f"MISSED  {name}: text occurs {count} times")
            bad = True
            continue
        base_rc, _ = run(tests)
        try:
            path.write_text(original.replace(old, new))
            rc, note = run(tests)
        finally:
            path.write_text(original)
        assert sha(path) == digest, f"{rel} was not restored"
        caught = base_rc == 0 and rc != 0
        bad |= not caught
        results.append({"mutation": name, "file": rel, "baseline_passes": base_rc == 0, "caught": caught, "first_failing_test": note if rc else None, "guarding_tests": tests})
        print(f"{'CAUGHT ' if caught else 'MISSED '} {name:50s} -> {note if rc else 'nothing failed'}", flush=True)
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    if only and (out / "phase5_mutation_check.json").is_file():
        old_run = {r["mutation"]: r for r in json.loads((out / "phase5_mutation_check.json").read_text())["mutations"]}
        old_run.update({r["mutation"]: r for r in results})
        results = [old_run[n] for n, *_ in MUTATIONS if n in old_run]
        bad = not all(r["caught"] for r in results)
    (out / "phase5_mutation_check.json").write_text(json.dumps({"mutations": results, "all_caught": not bad}, indent=1))
    lines = ["# Phase 5 mutation check", "", "One dashboard safeguard is switched off at a time; the guarding tests must then fail.", "",
             "| Safeguard switched off | Caught | First failing test |", "|---|---|---|"]
    lines += [f"| {r['mutation']} | {'yes' if r['caught'] else '**NO**'} | {r.get('first_failing_test') or r.get('note') or ''} |" for r in results]
    (out / "phase5_mutation_check.md").write_text("\n".join(lines) + "\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
