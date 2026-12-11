import re
from pathlib import Path

import pytest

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


def test_clear_link_absent_without_filter(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert ">Clear</a>" not in html
    assert "Showing " not in html


def test_clear_link_present_with_filter(client, user_id):
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-01").get_data(as_text=True)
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
    assert "Showing 2026-12-04 to 2026-12-09" in html

    html = client.get("/profile?date_from=2026-12-04").get_data(as_text=True)
    assert "Showing 2026-12-04 to today" in html

    html = client.get("/profile").get_data(as_text=True)
    assert "Showing " not in html


def test_preset_chips_have_data_preset_attributes(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    for preset in ("month", "30d", "year"):
        assert 'data-preset="%s"' % preset in html
    assert re.search(r'<button type="button" class="profile-filter-chip" data-preset="month">This month</button>', html)
    assert re.search(r'<button type="button" class="profile-filter-chip" data-preset="30d">Last 30 days</button>', html)
    assert re.search(r'<button type="button" class="profile-filter-chip" data-preset="year">This year</button>', html)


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


def test_filter_css_has_no_hex_colours():
    css = FILTER_CSS.read_text(encoding="utf-8")
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", css) is None


def test_filter_js_uses_local_dates_and_requests_submit():
    js = FILTER_JS.read_text(encoding="utf-8")
    assert "getFullYear" in js
    assert "toISOString" not in js
    assert "requestSubmit" in js
