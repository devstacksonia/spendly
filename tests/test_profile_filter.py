import re
from datetime import date
from pathlib import Path

import pytest

import app as app_module
from database.db import create_user, get_db

EMAIL = "filter@example.com"
PASSWORD = "demo1234"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
FILTER_CSS = STATIC_DIR / "css" / "profile_filter.css"
FILTER_JS = STATIC_DIR / "js" / "profile_filter.js"


@pytest.fixture
def user_id(db_path):
    return create_user("Filter User", EMAIL, PASSWORD, db_path)


def _login(client, user_id):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id


def _add_expense(db_path, user_id, amount, category, day, description=None):
    conn = get_db(db_path)
    try:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, day, description),
        )
        conn.commit()
    finally:
        conn.close()


def _filter_form_tag(html):
    tags = re.findall(r"<form[^>]*\bclass=\"profile-filter\"[^>]*>", html)
    assert len(tags) == 1
    return tags[0]


def _input_tag(html, name):
    tags = re.findall(r"<input[^>]*\bname=\"%s\"[^>]*>" % name, html)
    assert len(tags) == 1
    return tags[0]


def test_filter_form_is_get_to_profile(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    tag = _filter_form_tag(html)
    assert 'method="get"' in tag
    assert re.search(r'action="[^"]*/profile"', tag)


def test_filter_inputs_are_date_fields(client, user_id):
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-01&date_to=2026-12-05").get_data(as_text=True)
    for name, value in (("date_from", "2026-12-01"), ("date_to", "2026-12-05")):
        tag = _input_tag(html, name)
        assert 'type="date"' in tag
        assert 'value="%s"' % value in tag


def test_filter_has_apply_button(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert re.search(r'<button type="submit"[^>]*>Apply</button>', html)


def test_clear_link_always_present(client, user_id):
    _login(client, user_id)
    for url in ("/profile", "/profile?date_from=2026-12-01"):
        html = client.get(url).get_data(as_text=True)
        assert ">Clear</a>" in html
        assert 'href="/profile"' in html


def test_filter_narrows_recent_transactions(client, db_path, user_id):
    _add_expense(db_path, user_id, 100, "Food", "2026-12-01", "Early lunch")
    _add_expense(db_path, user_id, 300, "Bills", "2026-12-05", "Power bill")
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-04").get_data(as_text=True)
    assert "Power bill" in html
    assert "Early lunch" not in html


def test_summary_pill_only_with_active_filter(client, user_id):
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-04&date_to=2026-12-09").get_data(as_text=True)
    assert "Showing 4 Dec 2026 to 9 Dec 2026" in html

    html = client.get("/profile?date_from=2026-12-04").get_data(as_text=True)
    assert "Showing 4 Dec 2026 to today" in html

    html = client.get("/profile?date_to=2026-12-09").get_data(as_text=True)
    assert "Showing start to 9 Dec 2026" in html

    html = client.get("/profile").get_data(as_text=True)
    assert "Showing " not in html


def test_preset_chips_have_data_preset_attributes(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    for preset in ("all", "month", "30d", "year"):
        assert 'data-preset="%s"' % preset in html
    assert re.search(r'<a href="/profile"[^>]*\bdata-preset="all"[^>]*>All</a>', html)
    assert re.search(r'<button type="button"[^>]*\bdata-preset="month"[^>]*>This month</button>', html)
    assert re.search(r'<button type="button"[^>]*\bdata-preset="30d"[^>]*>Last 30 days</button>', html)
    assert re.search(r'<button type="button"[^>]*\bdata-preset="year"[^>]*>This year</button>', html)


def test_apply_button_marks_request_with_apply_param(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert re.search(r'<button type="submit" name="apply" value="1"[^>]*>Apply</button>', html)


def test_filter_error_element_present_and_hidden(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    tags = re.findall(r'<p[^>]*\bid="filter-error"[^>]*>', html)
    assert len(tags) == 1
    assert 'role="alert"' in tags[0]
    assert "hidden" in tags[0]


def test_preset_chip_wrapper_hidden_by_default(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    wrapper = re.findall(r'<div[^>]*\bclass="profile-filter-chips"[^>]*>', html)
    assert len(wrapper) == 1
    assert re.search(r"\shidden[\s>]", wrapper[0] + " ")


def test_empty_range_shows_empty_state(client, db_path, user_id):
    _add_expense(db_path, user_id, 100, "Food", "2026-12-01", "Early lunch")
    _login(client, user_id)
    html = client.get("/profile?date_from=2030-01-01&date_to=2030-01-31").get_data(as_text=True)
    assert "No transactions in this range." in html


def test_invalid_range_still_flashes_error(client, db_path, user_id):
    _add_expense(db_path, user_id, 100, "Food", "2026-12-01")
    _login(client, user_id)
    resp = client.get("/profile?date_from=2026-12-10&date_to=2026-12-01")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Start date must be before end date." in html
    assert "Showing " not in html


FIXED_TODAY = date(2026, 12, 14)


class _FixedDate(date):
    """Stands in for app.date so "today" is stable across test runs."""

    @classmethod
    def today(cls):
        return cls(2026, 12, 14)


@pytest.fixture
def fixed_today(monkeypatch):
    monkeypatch.setattr(app_module, "date", _FixedDate)


def _active_chips(html):
    """Return the data-preset values of chips rendered with the is-active class."""
    return re.findall(r'class="[^"]*\bis-active\b[^"]*"[^>]*\bdata-preset="([^"]+)"', html)


def test_active_preset_matches_each_preset():
    assert app_module._active_preset(None, None, FIXED_TODAY) == "all"
    assert app_module._active_preset("2026-12-01", "2026-12-14", FIXED_TODAY) == "month"
    assert app_module._active_preset("2026-11-15", "2026-12-14", FIXED_TODAY) == "30d"
    assert app_module._active_preset("2026-01-01", "2026-12-14", FIXED_TODAY) == "year"


def test_active_preset_is_none_for_custom_or_partial_ranges():
    assert app_module._active_preset("2026-12-04", "2026-12-09", FIXED_TODAY) is None
    assert app_module._active_preset("2026-12-01", None, FIXED_TODAY) is None
    assert app_module._active_preset(None, "2026-12-14", FIXED_TODAY) is None
    assert app_module._active_preset("2026-12-01", "2026-12-20", FIXED_TODAY) is None


def test_active_preset_tie_prefers_month():
    # On 30 Nov, "This month" and "Last 30 days" both start on 1 Nov.
    assert app_module._active_preset("2026-11-01", "2026-11-30", date(2026, 11, 30)) == "month"


def test_friendly_date_formats_iso_dates():
    assert app_module._friendly_date("2026-12-04") == "4 Dec 2026"
    assert app_module._friendly_date("") == ""
    assert app_module._friendly_date(None) is None
    assert app_module._friendly_date("banana") == "banana"


def test_all_chip_active_without_dates(client, user_id, fixed_today):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert _active_chips(html) == ["all"]


@pytest.mark.parametrize(
    "preset, start",
    [("month", "2026-12-01"), ("30d", "2026-11-15"), ("year", "2026-01-01")],
)
def test_preset_range_highlights_only_its_chip(client, user_id, fixed_today, preset, start):
    _login(client, user_id)
    html = client.get("/profile?date_from=%s&date_to=2026-12-14" % start).get_data(as_text=True)
    assert _active_chips(html) == [preset]


def test_custom_range_highlights_no_chip(client, user_id, fixed_today):
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-04&date_to=2026-12-09").get_data(as_text=True)
    assert _active_chips(html) == []


def test_reversed_range_falls_back_to_all(client, user_id, fixed_today):
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-10&date_to=2026-12-01").get_data(as_text=True)
    assert _active_chips(html) == ["all"]


def test_garbage_date_returns_200(client, user_id):
    _login(client, user_id)
    resp = client.get("/profile?date_from=abc")
    assert resp.status_code == 200
    assert "Showing " not in resp.get_data(as_text=True)


def test_apply_without_dates_flashes_validation_message(client, user_id):
    _login(client, user_id)
    html = client.get("/profile?apply=1").get_data(as_text=True)
    assert 'class="flash flash-error">Please select a date range before applying filters.' in html


def test_plain_profile_visit_has_no_validation_flash(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert 'class="flash flash-error">Please select a date range' not in html


def test_filtered_stats_exclude_out_of_range_expenses(client, db_path, user_id):
    _add_expense(db_path, user_id, 100, "Food", "2026-12-01", "Early lunch")
    _add_expense(db_path, user_id, 300, "Bills", "2026-12-05", "Power bill")
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-04").get_data(as_text=True)
    assert "₹300.00" in html
    assert "₹400.00" not in html
    assert "₹100.00" not in html
    # Category breakdown: the Food expense is out of range, so only Bills remains.
    assert "<span>Bills</span>" in html
    assert "<span>Food</span>" not in html


def test_filter_css_has_no_hex_colours():
    css = FILTER_CSS.read_text(encoding="utf-8")
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", css) is None


def test_filter_js_uses_local_dates_and_requests_submit():
    js = FILTER_JS.read_text(encoding="utf-8")
    assert "getFullYear" in js
    assert "toISOString" not in js
    assert "requestSubmit" in js
    assert "filter-error" in js
    assert "submit" in js
