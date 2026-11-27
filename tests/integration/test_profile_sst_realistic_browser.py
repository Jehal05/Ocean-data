"""Phase 5 fixes, items 5 and 6: the Profile picker and the SST box check, driven in headless Chrome against the REALISTIC set
(16 datasets, two years of Argo floats, a 0.25 degree SST grid). Starting that stack takes a few minutes; it is shared by every test here.
Expected values are read from the API's own catalogue or worked out by hand in the comments. SKIPPED when Playwright, Chrome, PostgreSQL 16 or moto_server is missing."""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

import db_stub
from review_helpers import sql

ROOT = Path(__file__).resolve().parents[2]
PORT = 18094
BASE = f"http://127.0.0.1:{PORT}"
CHROME = os.getenv("SCATS_CHROME") or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
AXE = ROOT / "tests/tools/node_modules/axe-core/axe.min.js"
ARGO = "argo_synthetic_arabian_sea_2024_2025"
SST = "sst_monthly_mean__sst_synthetic_0p25deg_2024_2025"

try:
    from playwright.sync_api import sync_playwright
except ImportError:                                              # pragma: no cover
    sync_playwright = None

pytestmark = pytest.mark.skipif(not (sync_playwright and CHROME and db_stub.available() and shutil.which("moto_server")),
                                reason="needs Playwright, Chrome, PostgreSQL 16 binaries and moto_server")


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    out = tmp_path_factory.mktemp("stack") / "stack.out"
    fh = open(out, "w")
    proc = subprocess.Popen([sys.executable, str(ROOT / "tests/dash_stack.py"), "--data", "realistic", "--port", str(PORT)], stdout=fh, stderr=subprocess.STDOUT, cwd=ROOT)
    try:
        for _ in range(400):
            if "READY" in out.read_text() or proc.poll() is not None:
                break
            time.sleep(1.5)
        assert "READY" in out.read_text(), out.read_text()[-2000:]
        yield BASE
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
        fh.close()


@pytest.fixture(scope="module")
def browser(stack):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox", "--disable-background-networking", "--disable-sync", "--no-first-run"])
        yield b
        b.close()


@pytest.fixture(autouse=True)
def tidy(stack):
    for name, value in db_stub.API_LIMIT_DEFAULTS.items():                    # the published limits, whatever an earlier test changed
        sql("UPDATE api_limit SET value = %s WHERE name = %s", (value, name), fetch=False)
    sql("UPDATE api_limit SET value = 6000 WHERE name = 'rate_per_minute'", fetch=False)       # many page loads in a minute are the test, not the subject
    sql("DELETE FROM login_attempt", fetch=False)
    yield


class Pg:
    def __init__(self, browser, width=1100):
        self.ctx = browser.new_context(viewport={"width": width, "height": 900})
        self.page = self.ctx.new_page()
        self.console, self.responses, self.requests = [], [], []
        self.page.on("pageerror", lambda e: self.console.append(str(e)))
        self.page.on("response", lambda r: self.responses.append((r.status, r.url)) if "/subset" in r.url else None)
        self.page.on("request", lambda r: self.requests.append(r.url) if "/subset" in r.url else None)
        p = self.page
        p.goto(BASE + "/app")
        p.wait_for_selector("#username")
        p.fill("#username", "viewer")
        p.fill("#password", "viewer123")
        p.click("button[type=submit]")
        p.wait_for_selector("#nav a")

    def close(self):
        self.ctx.close()


@pytest.fixture
def pg(browser):
    g = Pg(browser)
    yield g
    g.close()


def until(page, js, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if page.evaluate(f"() => Boolean({js})"):
            return
        time.sleep(0.1)
    raise AssertionError(f"timed out waiting for: {js}")


def open_profile(pg, key=ARGO):
    p = pg.page
    p.goto(f"{BASE}/app#/profile?key={key}")
    p.wait_for_selector("#profile option", state="attached")
    until(p, "document.querySelector('svg.panel') !== null")
    return p


def dataset_end(pg, key=ARGO):
    return pg.page.evaluate("(k) => fetch('/datasets/' + k, {credentials: 'same-origin'}).then(r => r.json())", key)["time_end"]


# ------------------------------------------------------------------------------------------------ item 5: Profile --
def test_profile_opens_without_a_413_on_the_latest_90_days_and_says_so(pg):
    p = open_profile(pg)
    end = dt.datetime.fromisoformat(dataset_end(pg).replace("Z", "+00:00")).astimezone(dt.timezone.utc).date()
    assert p.input_value("#time_to") == end.isoformat()
    assert p.input_value("#time_from") == (end - dt.timedelta(days=89)).isoformat()             # 90 days, both ends counted
    assert p.inner_text("#range-note") == "Showing the latest 90 days. The access limit is 366 days per request."
    assert [s for s, _ in pg.responses if s >= 400] == [], pg.responses
    assert pg.console == []


def test_the_picker_lists_date_position_and_flagged_count_grouped_by_platform(pg):
    p = open_profile(pg)
    labels = p.eval_on_selector_all("#profile option", "o => o.map(x => x.textContent)")
    assert 1 <= len(labels) <= 50
    assert all(re.fullmatch(r"#\d+  \d{4}-\d\d-\d\d \d\d:\d\dZ  \(-?[\d.]+, -?[\d.]+\)  \d+ flagged", t) for t in labels), labels[:3]
    groups = p.eval_on_selector_all("#profile optgroup", "g => g.map(x => [x.label, [...x.querySelectorAll('option')].map(o => o.textContent)])")
    assert groups and all(lab.startswith('SYN-A') and ids for lab, ids in groups), groups          # every option sits under a platform heading
    assert [g[0].split(' ')[0] for g in groups] == sorted(g[0].split(' ')[0] for g in groups)       # platforms in name order
    count = int(re.match(r"(\d+) profiles? listed", p.inner_text(".pick .count")).group(1))
    assert re.match(rf"Page 1 of {-(-count // 50)}: profiles 1 to {min(50, count)} of {count}\.", p.inner_text("#pick-status"))


def test_previous_and_next_move_by_50_and_work_from_the_keyboard(pg):
    p = open_profile(pg)
    count = int(re.match(r"(\d+)", p.inner_text(".pick .count")).group(1))
    assert count > 50, count                                                                          # the 90-day window of the 3 floats holds more than one page
    first = p.eval_on_selector_all("#profile option", "o => o.map(x => x.textContent)")
    assert p.is_disabled("#pick-prev") and not p.is_disabled("#pick-next")
    p.focus("#pick-next")
    p.keyboard.press("Enter")                                                                         # keyboard only
    until(p, "document.getElementById('pick-status').textContent.startsWith('Page 2')")
    second = p.eval_on_selector_all("#profile option", "o => o.map(x => x.textContent)")
    assert second and set(first).isdisjoint(second) and len(second) == min(50, count - 50)
    assert not p.is_disabled("#pick-prev")
    assert p.evaluate("document.activeElement.id") == "profile"                                       # focus goes to the list, so the arrow keys work at once
    p.keyboard.press("ArrowDown")
    until(p, "document.querySelector('h3')?.textContent.length > 0")
    last_page = -(-count // 50)
    for _ in range(last_page - 2):
        p.click("#pick-next")
    until(p, f"document.getElementById('pick-status').textContent.startsWith('Page {last_page} of {last_page}')")
    assert p.is_disabled("#pick-next")
    p.click("#pick-prev")
    until(p, f"document.getElementById('pick-status').textContent.startsWith('Page {last_page - 1} of')")


def test_choosing_a_profile_from_the_list_with_the_keyboard_draws_that_profile(pg):
    p = open_profile(pg)
    before = p.inner_text("h3")
    p.focus("#profile")
    p.keyboard.press("ArrowDown")
    until(p, f"document.querySelector('h3') && document.querySelector('h3').textContent !== {before!r}")
    assert p.locator("svg.panel").count() >= 2 and p.locator("svg.panel .mk").count() > 0


def test_type_ahead_narrows_the_list_by_platform_id_and_says_when_nothing_matches(pg):
    p = open_profile(pg)
    p.fill("#platform_filter", "a002")                                                                # case ignored, part of an id
    until(p, "document.querySelectorAll('#profile option').length > 0")
    heads = set(p.eval_on_selector_all("#profile optgroup", "g => g.map(x => x.label.split(' ')[0])"))
    assert heads == {"SYN-A002"}
    assert "matching \"a002\"" in p.inner_text("#pick-status")
    p.fill("#platform_filter", "zzz")
    until(p, "document.querySelectorAll('#profile option').length === 0")
    assert p.inner_text("#pick-status") == 'No platform id contains "zzz".'
    p.fill("#platform_filter", "")
    until(p, "document.querySelectorAll('#profile option').length > 1")


def test_a_range_over_366_days_is_named_and_nothing_is_requested(pg):
    p = open_profile(pg)
    n = len(pg.requests)
    p.fill("#time_from", "2024-01-01")
    p.fill("#time_to", "2025-12-29")                                                                  # 366 (2024) + 363 days (2025 to Dec 29) = 729
    p.click("button[type=submit]")
    until(p, "document.querySelector('.messages .error')")
    assert p.inner_text(".messages .error") == "That range is 729 days. The access limit is 366 days per request; shorten the range."
    assert len(pg.requests) == n
    assert p.inner_text("#range-note").startswith("Showing 2024-01-01 to 2025-12-29 (729 days)")
    p.fill("#time_from", "2025-01-01")
    p.fill("#time_to", "2025-12-31")                                                                  # 365 days: allowed
    p.click("button[type=submit]")
    until(p, "document.querySelectorAll('#profile option').length > 0")
    assert [s for s, _ in pg.responses if s >= 400] == []


def test_changing_the_dataset_resets_the_dates_to_that_datasets_own_latest_90_days(pg):
    p = open_profile(pg)
    other = p.eval_on_selector_all("#dataset option", "o => o.map(x => x.value).filter(v => v !== 'argo_synthetic_arabian_sea_2024_2025')")[0]
    p.select_option("#dataset", other)
    until(p, "document.querySelectorAll('#profile option').length > 0")
    end = dataset_end(pg, other)[:10]
    assert p.input_value("#time_to") == end
    assert p.inner_text("#range-note").startswith("Showing the")
    assert [s for s, _ in pg.responses if s >= 400] == []


def test_the_picker_fits_a_360_px_phone_and_has_no_axe_violation(browser, stack):
    g = Pg(browser, width=360)
    try:
        p = open_profile(g)
        p.evaluate("document.querySelector('details.panel-filters')?.setAttribute('open', '')")
        assert p.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        box = p.eval_on_selector("#profile", "e => { const r = e.getBoundingClientRect(); return [r.left, r.right]; }")
        assert box[0] >= 0 and box[1] <= 360
        if AXE.is_file():
            p.evaluate(AXE.read_text())
            tags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
            res = p.evaluate("axe.run(document, {runOnly: {type: 'tag', values: %s}}).then(r => r.violations.map(x => ({id: x.id, nodes: x.nodes.slice(0, 3).map(n => n.target.join(' '))})))" % tags)
            assert res == [], res
    finally:
        g.close()


def test_every_picker_control_has_a_name_a_screen_reader_can_read(pg):
    p = open_profile(pg)
    names = p.evaluate("""() => ['platform_filter', 'profile', 'quality', 'pick-prev', 'pick-next'].map(id => {
        const e = document.getElementById(id);
        const label = e.closest('label')?.querySelector('span')?.textContent || e.getAttribute('aria-label') || e.textContent;
        return [id, (label || '').trim(), e.getAttribute('aria-describedby')];
    })""")
    assert all(n for _, n, _ in names), names
    assert dict((i, d) for i, _, d in names)["profile"] == "pick-status"
    assert p.get_attribute("#pick-status", "role") == "status"


# --------------------------------------------------------------------------------------------------- item 6: SST --
def open_sst(pg):
    p = pg.page
    p.goto(f"{BASE}/app#/sst?key={SST}")
    p.wait_for_selector("rect.cell")
    return p


def test_sst_opens_on_a_4_by_4_degree_box_inside_the_limit_and_says_what_it_costs(pg):
    p = open_sst(pg)
    assert p.input_value("#bbox") == "73,8,77,12"                                                     # the centre of the product's extent (50-100 E, -5-25 N), 4 degrees square
    assert p.locator("rect.cell").count() == 289                                                      # 17 x 17 cells at 0.25 degrees
    assert p.inner_text("#cell-estimate") == ("This box holds up to 17 \u00d7 17 = 289 cells. For 1 month at a time that is 289 rows; "
                                              "the view draws at most 2000 cells and the access limit is 5000 rows per request.")
    assert [s for s, _ in pg.responses if s >= 400] == []


def test_a_box_over_the_limit_is_named_before_any_request_and_nothing_is_drawn(pg):
    p = open_sst(pg)
    n = len(pg.requests)
    p.fill("#bbox", "50,0,70,20")                                                                     # 81 x 81 = 6561 cells
    until(p, "document.getElementById('cell-estimate').classList.contains('error')")
    assert "6561 cells (81 \u00d7 81)" in p.inner_text("#cell-estimate")
    p.click("button[type=submit]")
    until(p, "document.querySelector('.messages .error')")
    assert "nothing was requested" in p.inner_text(".messages .error")
    assert len(pg.requests) == n and p.locator("rect.cell").count() == 0                              # no partial grid
    p.click("#small-box")                                                                             # centred on 60,10: 58,8,62,12
    assert p.input_value("#bbox") == "58,8,62,12"
    p.click("button[type=submit]")
    until(p, "document.querySelectorAll('rect.cell').length === 289")
    assert [s for s, _ in pg.responses if s >= 400] == []


def test_a_box_between_the_drawing_cap_and_the_access_limit_is_also_refused_not_half_drawn(pg):
    p = open_sst(pg)
    p.fill("#bbox", "60,5,72,17")                                                                     # 49 x 49 = 2401 cells: under 5000 rows, over the 2000 the view draws
    p.click("button[type=submit]")
    until(p, "document.querySelector('.messages .error')")
    assert "2401 cells" in p.inner_text(".messages .error") and p.locator("rect.cell").count() == 0


def test_play_and_the_arrow_keys_still_work_inside_the_limit(pg):
    p = open_sst(pg)
    first = p.inner_text("#month_text")
    p.focus("#month_slider")
    p.keyboard.press("ArrowRight")
    until(p, f"document.getElementById('month_text').textContent !== {first!r}")
    until(p, "document.querySelectorAll('rect.cell').length === 289")
    p.focus("svg.chart")
    p.keyboard.press("ArrowRight")
    until(p, "document.getElementById('cell-readout').textContent.includes('latitude')")
    p.click("#play")
    second = p.inner_text("#month_text")
    until(p, f"document.getElementById('month_text').textContent !== {second!r}", timeout=10)
    p.click("#play")
    assert p.inner_text("#play") == "Play"
    assert [s for s, _ in pg.responses if s >= 400] == []


def test_play_stops_when_the_box_is_too_big(pg):
    p = open_sst(pg)
    p.fill("#bbox", "50,0,70,20")
    p.click("#play")
    until(p, "document.getElementById('play').textContent === 'Play'", timeout=8)
    assert [s for s, _ in pg.responses if s >= 400] == []                                            # the refusal came from the page, not from a 413


def test_the_whole_extent_is_never_requested_by_default(pg):
    open_sst(pg)
    assert not any("bbox=50%2C-5%2C100%2C25" in u for u in pg.requests)
    assert pg.console == []


def test_a_grid_read_over_two_api_pages_is_whole_and_does_not_claim_to_be_partial(pg):
    """221 cells = two pages of 200. The page reads both, so no 'only part of the selection' notice may stay on screen."""
    p = open_sst(pg)
    p.fill("#bbox", "50,5,54,8")
    p.click("button[type=submit]")
    until(p, "document.querySelectorAll('rect.cell').length === 221")
    assert p.locator(".messages .notice").count() == 0
