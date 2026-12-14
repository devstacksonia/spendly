import re
from datetime import date

import pytest

import app as app_module
from database.db import create_user, get_db

EMAIL = "filter06@example.com"
PASSWORD = "demo1234"
OTHER_EMAIL = "other06@example.com"
# Match the server's flash markup only. The filter card also holds this text in a
# hidden inline element for client-side validation, so plain text matching is not enough.
APPLY_MSG = 'class="flash flash-error">Please select a date range before applying filters.'
REVERSED_MSG = "Start date must be before end date."


@pytest.fixture
def user_id(db_path):
    return create_user("Filter User", EMAIL, PASSWORD, db_path)


@pytest.fixture
def other_user_id(db_path):
    return create_user("Other User", OTHER_EMAIL, PASSWORD, db_path)


class _FixedDate(date):
    """Stands in for app.date so "today" is stable (14 Dec 2026)."""

    @classmethod
    def today(cls):
        return cls(2026, 12, 14)


@pytest.fixture
def fixed_today(monkeypatch):
    monkeypatch.setattr(app_module, "date", _FixedDate)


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


def _count_expenses(db_path):
    conn = get_db(db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
    finally:
        conn.close()


@pytest.fixture
def seeded(db_path, user_id):
    """Five expenses spread across ranges relative to today = 2026-12-14."""
    _add_expense(db_path, user_id, 11, "Travel", "2025-06-10", "Last year trip")
    _add_expense(db_path, user_id, 22, "Health", "2026-01-05", "January checkup")
    _add_expense(db_path, user_id, 33, "Bills", "2026-11-20", "November bill")
    _add_expense(db_path, user_id, 44, "Shopping", "2026-11-10", "Early November shoes")
    _add_expense(db_path, user_id, 55, "Food", "2026-12-03", "December dinner")
    return user_id


def _active_chips(html):
    return re.findall(r'class="[^"]*\bis-active\b[^"]*"[^>]*\bdata-preset="([^"]+)"', html)


ALL_DESCRIPTIONS = [
    "Last year trip",
    "January checkup",
    "November bill",
    "Early November shoes",
    "December dinner",
]


def _assert_only(html, expected):
    for desc in ALL_DESCRIPTIONS:
        if desc in expected:
            assert desc in html, "Expected %r in the page" % desc
        else:
            assert desc not in html, "Did not expect %r in the page" % desc


# ---------------------------------------------------------------- auth guard

@pytest.mark.parametrize(
    "query",
    ["", "?date_from=2026-12-01&date_to=2026-12-14", "?apply=1", "?date_from=abc"],
)
def test_profile_logged_out_redirects_to_login(client, query):
    resp = client.get("/profile" + query)
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


# ----------------------------------------------------------------- apply

def test_apply_valid_range_filters_transactions(client, seeded):
    _login(client, seeded)
    resp = client.get("/profile?date_from=2026-11-15&date_to=2026-12-10&apply=1")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    _assert_only(html, ["November bill", "December dinner"])
    assert APPLY_MSG not in html


def test_apply_without_dates_shows_validation_message(client, seeded):
    _login(client, seeded)
    resp = client.get("/profile?apply=1")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert APPLY_MSG in html


def test_apply_with_empty_date_strings_shows_validation_message(client, seeded):
    _login(client, seeded)
    html = client.get("/profile?date_from=&date_to=&apply=1").get_data(as_text=True)
    assert APPLY_MSG in html
    # Falls back to the unfiltered view.
    _assert_only(html, ALL_DESCRIPTIONS)


def test_apply_with_only_from_date_is_accepted(client, seeded):
    _login(client, seeded)
    html = client.get("/profile?date_from=2026-11-15&apply=1").get_data(as_text=True)
    assert APPLY_MSG not in html
    _assert_only(html, ["November bill", "December dinner"])


def test_apply_with_only_to_date_is_accepted(client, seeded):
    _login(client, seeded)
    html = client.get("/profile?date_to=2026-01-31&apply=1").get_data(as_text=True)
    assert APPLY_MSG not in html
    _assert_only(html, ["Last year trip", "January checkup"])


def test_apply_range_boundaries_are_inclusive(client, seeded):
    _login(client, seeded)
    html = client.get(
        "/profile?date_from=2026-11-20&date_to=2026-12-03&apply=1"
    ).get_data(as_text=True)
    _assert_only(html, ["November bill", "December dinner"])


def test_apply_single_day_range(client, seeded):
    _login(client, seeded)
    html = client.get(
        "/profile?date_from=2026-12-03&date_to=2026-12-03&apply=1"
    ).get_data(as_text=True)
    _assert_only(html, ["December dinner"])


# ------------------------------------------------------------ validation

def test_reversed_range_shows_error_and_unfiltered_data(client, seeded):
    _login(client, seeded)
    resp = client.get("/profile?date_from=2026-12-10&date_to=2026-12-01&apply=1")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert REVERSED_MSG in html
    _assert_only(html, ALL_DESCRIPTIONS)


@pytest.mark.parametrize(
    "query",
    [
        "date_from=abc",
        "date_to=abc",
        "date_from=abc&date_to=def",
        "date_from=2026-13-45",
        "date_from=2026-02-30&date_to=2026-12-01",
        "date_from=12/01/2026",
        "date_from=%27%3B+DROP+TABLE+expenses%3B--",
        "date_from=2026-12-01%27+OR+%271%27%3D%271",
        "date_from=" + "9" * 500,
    ],
)
def test_malformed_dates_do_not_error(client, seeded, query):
    _login(client, seeded)
    resp = client.get("/profile?" + query)
    assert resp.status_code == 200, "Malformed date must not cause a server error"


def test_malformed_date_ignored_shows_all_expenses(client, seeded):
    _login(client, seeded)
    html = client.get("/profile?date_from=abc&date_to=def").get_data(as_text=True)
    _assert_only(html, ALL_DESCRIPTIONS)
    assert "Showing " not in html


def test_sql_injection_in_dates_leaves_db_intact(client, db_path, seeded):
    _login(client, seeded)
    client.get("/profile?date_from=%27%3B+DROP+TABLE+expenses%3B--&date_to=x")
    assert _count_expenses(db_path) == 5, "Expenses table must be untouched"


def test_far_future_range_shows_empty_state(client, seeded):
    _login(client, seeded)
    html = client.get("/profile?date_from=2030-01-01&date_to=2030-12-31").get_data(as_text=True)
    assert "No transactions in this range." in html
    _assert_only(html, [])


# --------------------------------------------------------------- presets

@pytest.mark.parametrize(
    "start, expected",
    [
        ("2026-12-01", ["December dinner"]),
        ("2026-11-15", ["November bill", "December dinner"]),
        ("2026-01-01", ["January checkup", "November bill", "Early November shoes", "December dinner"]),
    ],
    ids=["this_month", "last_30_days", "this_year"],
)
def test_preset_ranges_filter_transactions(client, seeded, fixed_today, start, expected):
    _login(client, seeded)
    html = client.get("/profile?date_from=%s&date_to=2026-12-14" % start).get_data(as_text=True)
    _assert_only(html, expected)


def test_all_preset_shows_every_expense(client, seeded, fixed_today):
    _login(client, seeded)
    html = client.get("/profile").get_data(as_text=True)
    _assert_only(html, ALL_DESCRIPTIONS)
    assert _active_chips(html) == ["all"]


def test_last_30_days_includes_exactly_today_minus_29(client, db_path, user_id, fixed_today):
    _add_expense(db_path, user_id, 61, "Food", "2026-11-15", "Edge day included")
    _add_expense(db_path, user_id, 62, "Food", "2026-11-14", "Edge day excluded")
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-11-15&date_to=2026-12-14").get_data(as_text=True)
    assert "Edge day included" in html
    assert "Edge day excluded" not in html


@pytest.mark.parametrize(
    "preset, start",
    [("month", "2026-12-01"), ("30d", "2026-11-15"), ("year", "2026-01-01")],
)
def test_active_preset_chip_highlighted(client, user_id, fixed_today, preset, start):
    _login(client, user_id)
    html = client.get("/profile?date_from=%s&date_to=2026-12-14" % start).get_data(as_text=True)
    assert _active_chips(html) == [preset]


def test_custom_range_highlights_no_preset(client, user_id, fixed_today):
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-04&date_to=2026-12-09").get_data(as_text=True)
    assert _active_chips(html) == []


def test_all_chip_links_to_unfiltered_profile(client, user_id):
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-01&date_to=2026-12-05").get_data(as_text=True)
    assert re.search(r'<a href="/profile"[^>]*\bdata-preset="all"[^>]*>All</a>', html)


# ----------------------------------------------------------------- clear

def test_clear_button_visible_with_and_without_filter(client, user_id):
    _login(client, user_id)
    for url in ("/profile", "/profile?date_from=2026-12-01&date_to=2026-12-05"):
        html = client.get(url).get_data(as_text=True)
        assert ">Clear</a>" in html, "Clear must be visible on %s" % url


def test_clear_target_resets_to_all_state(client, seeded, fixed_today):
    _login(client, seeded)
    filtered = client.get("/profile?date_from=2026-12-01&date_to=2026-12-14").get_data(as_text=True)
    assert "Last year trip" not in filtered

    clear_href = re.search(r'<a href="([^"]*)"[^>]*>Clear</a>', filtered)
    assert clear_href, "Clear link not found"
    html = client.get(clear_href.group(1)).get_data(as_text=True)
    _assert_only(html, ALL_DESCRIPTIONS)
    assert _active_chips(html) == ["all"]
    assert "Showing " not in html


def test_unfiltered_date_inputs_are_empty(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    for name in ("date_from", "date_to"):
        tag = re.search(r'<input[^>]*\bname="%s"[^>]*>' % name, html).group(0)
        assert not re.search(r'value="[^"]+"', tag), "%s should be empty" % name


# ------------------------------------------------------- dynamic updates

def test_filtered_summary_stats_reflect_range(client, seeded, fixed_today):
    _login(client, seeded)
    html = client.get("/profile?date_from=2026-11-15&date_to=2026-12-14").get_data(as_text=True)
    assert "₹88.00" in html, "Total for Nov 20 + Dec 3 (33 + 55) expected"
    assert "₹165.00" not in html


def test_unfiltered_summary_stats_cover_all_expenses(client, seeded):
    _login(client, seeded)
    html = client.get("/profile").get_data(as_text=True)
    assert "₹165.00" in html


def test_filtered_category_breakdown_only_lists_in_range_categories(client, seeded, fixed_today):
    _login(client, seeded)
    html = client.get("/profile?date_from=2026-12-01&date_to=2026-12-14").get_data(as_text=True)
    assert "<span>Food</span>" in html
    for category in ("Travel", "Health", "Bills", "Shopping"):
        assert "<span>%s</span>" % category not in html


def test_filter_only_includes_own_user_expenses(client, db_path, seeded, other_user_id):
    _add_expense(db_path, other_user_id, 99, "Other", "2026-12-03", "Someone else's item")
    _login(client, seeded)
    html = client.get("/profile?date_from=2026-12-01&date_to=2026-12-14").get_data(as_text=True)
    assert "Someone else's item" not in html and "Someone else&#39;s item" not in html
    assert "December dinner" in html


def test_filter_does_not_modify_database(client, db_path, seeded):
    _login(client, seeded)
    client.get("/profile?date_from=2026-12-01&date_to=2026-12-14&apply=1")
    client.get("/profile?date_from=2026-12-10&date_to=2026-12-01")
    assert _count_expenses(db_path) == 5


# ------------------------------------------------------ readable summary

def test_summary_shows_readable_dates_not_iso(client, user_id):
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-04&date_to=2026-12-09").get_data(as_text=True)
    assert "Showing 4 Dec 2026 to 9 Dec 2026" in html
    summary = re.search(r"Showing [^<]*", html).group(0)
    assert not re.search(r"\d{4}-\d{2}-\d{2}", summary), "Summary must not show raw ISO dates"


def test_summary_absent_without_filter(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert "Showing " not in html
