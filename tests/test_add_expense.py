"""Tests for Step 07: Add Expense (GET/POST /expenses/add).

Spec: .claude/specs/07-add-expense.md
"""
import re
from datetime import date, timedelta

import pytest
from flask import url_for

from app import app as flask_app
from database.db import EXPENSE_CATEGORIES, create_expense, get_summary_stats

CATEGORIES = list(EXPENSE_CATEGORIES)
EMAIL = "expense.tester@example.com"
PASSWORD = "securepass123"
UNIQUE_DESCRIPTION = "Dental cleanup marker"
AMOUNT_ERROR = "Enter an amount greater than 0 with at most 2 decimal places."
DATE_ERROR = "Enter a valid date."


# ---------------------------------------------------------------------------
# Helpers and fixtures
# ---------------------------------------------------------------------------

def _url(endpoint, **values):
    """Resolve an endpoint to its path without hardcoding URLs."""
    with flask_app.test_request_context():
        return url_for(endpoint, **values)


def _valid_form(**overrides):
    """Build a valid add-expense form payload. Pass None to omit a field."""
    form = {
        "amount": "25.50",
        "category": "Food",
        "date": date.today().isoformat(),
        "description": "Lunch",
    }
    for key, value in overrides.items():
        if value is None:
            form.pop(key, None)
        else:
            form[key] = value
    return form


def _user_id(conn):
    row = conn.execute("SELECT id FROM users WHERE email = ?", (EMAIL,)).fetchone()
    return row[0]


def _count_expenses(conn):
    return conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]


def _all_expenses(conn):
    return conn.execute(
        "SELECT user_id, amount, category, date, description FROM expenses"
    ).fetchall()


def _insert_user(conn, email):
    cur = conn.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        ("Helper User", email, "not-a-real-hash"),
    )
    conn.commit()
    return cur.lastrowid


@pytest.fixture
def auth_client(client):
    """A test client that has registered and logged in as EMAIL."""
    client.post(
        _url("register"),
        data={
            "name": "Expense Tester",
            "email": EMAIL,
            "password": PASSWORD,
            "confirm_password": PASSWORD,
        },
    )
    client.post(_url("login"), data={"email": EMAIL, "password": PASSWORD})
    return client


# ---------------------------------------------------------------------------
# Auth guard
# ---------------------------------------------------------------------------

class TestAuthGuard:
    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_anonymous_request_redirects_to_login(self, client, method):
        response = client.open(_url("add_expense"), method=method, data=_valid_form())

        assert response.status_code == 302, (
            f"Anonymous {method} /expenses/add should redirect"
        )
        assert _url("login") in response.headers["Location"], (
            f"Anonymous {method} /expenses/add should redirect to login"
        )

    def test_anonymous_post_writes_nothing(self, client, conn):
        client.post(_url("add_expense"), data=_valid_form())

        assert _count_expenses(conn) == 0, (
            "Anonymous POST must not write any expense row"
        )

    def test_stale_session_is_cleared_and_redirected_to_login(self, client, conn):
        with client.session_transaction() as sess:
            sess["user_id"] = 999999  # no such user

        response = client.get(_url("add_expense"))

        assert response.status_code == 302, "Missing user should redirect, not 404"
        assert _url("login") in response.headers["Location"]
        with client.session_transaction() as sess:
            assert "user_id" not in sess, "Stale session should be cleared"


class TestSessionCookieSettings:
    def test_session_cookie_is_http_only(self):
        assert flask_app.config["SESSION_COOKIE_HTTPONLY"] is True

    def test_session_cookie_is_same_site_lax(self):
        assert flask_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


# ---------------------------------------------------------------------------
# GET /expenses/add - rendering
# ---------------------------------------------------------------------------

class TestGetForm:
    def test_get_logged_in_renders_form_in_base_layout(self, auth_client):
        response = auth_client.get(_url("add_expense"))
        html = response.get_data(as_text=True)

        assert response.status_code == 200, "Logged-in GET should return 200"
        assert "<form" in html, "Add-expense page should contain a form"
        assert 'name="amount"' in html, "Form should have an amount field"
        assert 'name="category"' in html, "Form should have a category field"
        assert 'name="date"' in html, "Form should have a date field"
        assert 'name="description"' in html, "Form should have a description field"
        assert _url("add_expense") in html, (
            "Form action should point to the add_expense url"
        )
        assert _url("logout") in html, (
            "Page should be rendered inside the base layout (logged-in nav present)"
        )

    def test_get_form_date_field_defaults_to_today(self, auth_client):
        html = auth_client.get(_url("add_expense")).get_data(as_text=True)
        tags = re.findall(r"<input[^>]*name=\"date\"[^>]*>", html)

        assert tags, "Date input tag not found in add-expense form"
        today = date.today().isoformat()
        assert any(f'value="{today}"' in tag for tag in tags), (
            "Date field should default to today's date"
        )

    def test_get_description_maxlength_is_200(self, auth_client):
        html = auth_client.get(_url("add_expense")).get_data(as_text=True)
        assert 'maxlength="200"' in html

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_get_form_category_options_include_each_fixed_category(
        self, auth_client, category
    ):
        html = auth_client.get(_url("add_expense")).get_data(as_text=True)

        assert f'<option value="{category}"' in html, (
            f"Category option '{category}' should be offered"
        )


# ---------------------------------------------------------------------------
# POST /expenses/add - valid submissions
# ---------------------------------------------------------------------------

class TestValidSubmission:
    def test_post_valid_redirects_to_profile(self, auth_client):
        response = auth_client.post(_url("add_expense"), data=_valid_form())

        assert response.status_code == 302, "Successful add should redirect"
        assert _url("profile") in response.headers["Location"], (
            "Successful add should redirect to profile"
        )

    def test_post_valid_shows_success_flash_on_profile(self, auth_client):
        response = auth_client.post(
            _url("add_expense"), data=_valid_form(), follow_redirects=True
        )

        assert "Expense added." in response.get_data(as_text=True)

    def test_post_valid_inserts_one_row_with_correct_fields(self, auth_client, conn):
        auth_client.post(
            _url("add_expense"),
            data=_valid_form(
                amount="42.75",
                category="Transport",
                date=(date.today() - timedelta(days=2)).isoformat(),
                description="Bus pass",
            ),
        )

        rows = _all_expenses(conn)
        assert len(rows) == 1, "Exactly one expense row should be inserted"
        user_id, amount, category, expense_date, description = rows[0]
        assert user_id == _user_id(conn), "Row should belong to the logged-in user"
        assert amount == pytest.approx(42.75), "Amount should be stored as given"
        assert category == "Transport", "Category should be stored as given"
        assert expense_date == (date.today() - timedelta(days=2)).isoformat(), (
            "Date should be stored as ISO YYYY-MM-DD"
        )
        assert description == "Bus pass", "Description should be stored as given"

    @pytest.mark.parametrize(
        "expense_date",
        [
            lambda: date.today(),
            lambda: date.today() - timedelta(days=1),
            lambda: date.today() - timedelta(days=365),
            lambda: date(2000, 1, 1),
        ],
        ids=["today", "yesterday", "one_year_ago", "floor_2000"],
    )
    def test_post_valid_past_or_today_date_is_accepted(
        self, auth_client, conn, expense_date
    ):
        value = expense_date().isoformat()
        response = auth_client.post(_url("add_expense"), data=_valid_form(date=value))

        assert response.status_code == 302, (
            f"Date {value} (not in future, not before 2000) should be accepted"
        )
        assert _count_expenses(conn) == 1, "Accepted expense should be saved"

    @pytest.mark.parametrize(
        "amount", ["0.01", "5", "1.5", "1.500", "12.50", " 12.50 ", "99999.99"]
    )
    def test_post_valid_amounts_are_accepted(self, auth_client, conn, amount):
        response = auth_client.post(_url("add_expense"), data=_valid_form(amount=amount))

        assert response.status_code == 302, f"Amount {amount!r} should be accepted"
        assert _count_expenses(conn) == 1, f"Amount {amount!r} should be saved"

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_post_each_fixed_category_is_accepted(self, auth_client, conn, category):
        response = auth_client.post(
            _url("add_expense"), data=_valid_form(category=category)
        )

        assert response.status_code == 302, f"Category '{category}' should be accepted"
        assert _all_expenses(conn)[0][2] == category, (
            f"Category '{category}' should be stored"
        )

    @pytest.mark.parametrize("description", ["", "   ", "\t"])
    def test_post_blank_description_stores_null(self, auth_client, conn, description):
        auth_client.post(_url("add_expense"), data=_valid_form(description=description))

        rows = _all_expenses(conn)
        assert len(rows) == 1, "Blank-description expense should still be saved"
        assert rows[0][4] is None, "Blank description should be stored as NULL"

    def test_post_omitted_description_stores_null(self, auth_client, conn):
        auth_client.post(_url("add_expense"), data=_valid_form(description=None))

        rows = _all_expenses(conn)
        assert len(rows) == 1, "Expense without description should be saved"
        assert rows[0][4] is None, "Missing description should be stored as NULL"

    def test_post_description_is_stripped_of_surrounding_whitespace(
        self, auth_client, conn
    ):
        auth_client.post(
            _url("add_expense"), data=_valid_form(description="   Coffee beans   ")
        )

        assert _all_expenses(conn)[0][4] == "Coffee beans", (
            "Description should be stored with surrounding whitespace stripped"
        )

    def test_post_description_of_exactly_200_chars_is_accepted(self, auth_client, conn):
        description = "a" * 200
        response = auth_client.post(
            _url("add_expense"), data=_valid_form(description=description)
        )

        assert response.status_code == 302, "200-character description should be accepted"
        assert _all_expenses(conn)[0][4] == description, (
            "200-character description should be stored intact"
        )

    def test_post_valid_expense_appears_in_profile_recent_transactions(
        self, auth_client
    ):
        auth_client.post(
            _url("add_expense"),
            data=_valid_form(
                category="Health", description=UNIQUE_DESCRIPTION, amount="13.00"
            ),
        )

        html = auth_client.get(_url("profile")).get_data(as_text=True)
        assert UNIQUE_DESCRIPTION in html, (
            "New expense should be listed on the profile page"
        )

    def test_post_valid_expense_counts_in_summary_stats(
        self, auth_client, conn, db_path
    ):
        auth_client.post(_url("add_expense"), data=_valid_form(amount="250"))

        stats = get_summary_stats(_user_id(conn), db_path=db_path)
        assert stats["total"] == 250, "Total should include the new expense"
        assert stats["count"] == 1, "Count should include the new expense"

    def test_post_valid_expense_is_stored_for_session_user_only(
        self, auth_client, conn
    ):
        other_id = _insert_user(conn, "someone.else@example.com")
        auth_client.post(_url("add_expense"), data=_valid_form())

        rows = _all_expenses(conn)
        assert len(rows) == 1, "Exactly one row should be inserted"
        assert rows[0][0] != other_id, "Row must not be attributed to another user"
        assert rows[0][0] == _user_id(conn), "Row must belong to the session user"


# ---------------------------------------------------------------------------
# POST /expenses/add - amount validation
# ---------------------------------------------------------------------------

class TestAmountValidation:
    @pytest.mark.parametrize(
        "amount",
        [
            "",
            "   ",
            "0",
            "0.00",
            "-5",
            "-0.01",
            "abc",
            "NaN",
            "nan",
            "inf",
            "-inf",
            "1.234",
            "10.999",
            "0.001",
            "1,5",
            "1e999",
            "10000000000",
        ],
    )
    def test_post_invalid_amount_rerenders_form_and_saves_nothing(
        self, auth_client, conn, amount
    ):
        response = auth_client.post(_url("add_expense"), data=_valid_form(amount=amount))

        assert response.status_code == 200, (
            f"Invalid amount {amount!r} should re-render the form, not redirect"
        )
        assert _count_expenses(conn) == 0, (
            f"Invalid amount {amount!r} must not save any row"
        )

    def test_post_missing_amount_saves_nothing(self, auth_client, conn):
        response = auth_client.post(_url("add_expense"), data=_valid_form(amount=None))

        assert response.status_code == 200, "Missing amount should re-render the form"
        assert _count_expenses(conn) == 0, "Missing amount must not save a row"

    def test_post_invalid_amount_shows_error_flash(self, auth_client):
        html = auth_client.post(
            _url("add_expense"), data=_valid_form(amount="abc")
        ).get_data(as_text=True)

        assert 'class="flash flash-error"' in html
        assert AMOUNT_ERROR in html

    def test_post_amount_error_keeps_entered_values(self, auth_client):
        response = auth_client.post(
            _url("add_expense"),
            data=_valid_form(amount="1.234", description="Keep me around"),
        )
        html = response.get_data(as_text=True)

        assert "1.234" in html, "Entered amount should be kept in the re-rendered form"
        assert "Keep me around" in html, (
            "Entered description should be kept in the re-rendered form"
        )

    def test_post_error_keeps_selected_category(self, auth_client):
        html = auth_client.post(
            _url("add_expense"), data=_valid_form(amount="abc", category="Bills")
        ).get_data(as_text=True)

        assert '<option value="Bills" selected>' in html


# ---------------------------------------------------------------------------
# POST /expenses/add - category validation
# ---------------------------------------------------------------------------

class TestCategoryValidation:
    @pytest.mark.parametrize(
        "category",
        ["Groceries", "food", "FOOD", "Rent", "", "Food; DROP TABLE expenses"],
    )
    def test_post_category_outside_fixed_list_saves_nothing(
        self, auth_client, conn, category
    ):
        response = auth_client.post(
            _url("add_expense"), data=_valid_form(category=category)
        )

        assert response.status_code == 200, (
            f"Category {category!r} should re-render the form"
        )
        assert _count_expenses(conn) == 0, (
            f"Category {category!r} must not save a row"
        )

    def test_post_missing_category_saves_nothing(self, auth_client, conn):
        response = auth_client.post(
            _url("add_expense"), data=_valid_form(category=None)
        )

        assert response.status_code == 200, "Missing category should re-render the form"
        assert _count_expenses(conn) == 0, "Missing category must not save a row"


# ---------------------------------------------------------------------------
# POST /expenses/add - date validation
# ---------------------------------------------------------------------------

class TestDateValidation:
    @pytest.mark.parametrize(
        "bad_date",
        [
            None,
            "",
            "not-a-date",
            "2026/12/15",
            f"{date.today().day:02d}/{date.today().month:02d}/{date.today().year}",
            f"{date.today().year}-13-01",
            f"{date.today().year}-02-30",
            f"{date.today().year}-02-30T00:00:00",
        ],
        ids=[
            "missing",
            "empty",
            "garbage",
            "slashes",
            "day_first_format",
            "invalid_month",
            "invalid_day_feb",
            "datetime_string",
        ],
    )
    def test_post_invalid_date_rerenders_form_without_server_error(
        self, auth_client, conn, bad_date
    ):
        response = auth_client.post(_url("add_expense"), data=_valid_form(date=bad_date))

        assert response.status_code == 200, (
            f"Invalid date {bad_date!r} should re-render the form (no 500, no redirect)"
        )
        assert _count_expenses(conn) == 0, f"Invalid date {bad_date!r} must not save"

    @pytest.mark.parametrize(
        "future_offset_days", [1, 365], ids=["tomorrow", "next_year"]
    )
    def test_post_future_date_rerenders_form_and_saves_nothing(
        self, auth_client, conn, future_offset_days
    ):
        future = (date.today() + timedelta(days=future_offset_days)).isoformat()
        response = auth_client.post(_url("add_expense"), data=_valid_form(date=future))

        assert response.status_code == 200, "Future date should re-render the form"
        assert "The date cannot be in the future." in response.get_data(as_text=True)
        assert _count_expenses(conn) == 0, "Future date must not save a row"

    @pytest.mark.parametrize("old_date", ["1999-12-31", "0001-01-01", "1900-01-01"])
    def test_post_date_before_2000_saves_nothing(self, auth_client, conn, old_date):
        response = auth_client.post(_url("add_expense"), data=_valid_form(date=old_date))

        assert response.status_code == 200, "Date before 2000 should re-render the form"
        assert "Enter a date from 2000 onwards." in response.get_data(as_text=True)
        assert _count_expenses(conn) == 0, "Date before 2000 must not save a row"


# ---------------------------------------------------------------------------
# POST /expenses/add - description validation
# ---------------------------------------------------------------------------

class TestDescriptionValidation:
    def test_post_description_over_200_chars_saves_nothing(self, auth_client, conn):
        response = auth_client.post(
            _url("add_expense"), data=_valid_form(description="a" * 201)
        )

        assert response.status_code == 200, (
            "Description over 200 characters should re-render the form"
        )
        assert "Description must be 200 characters or fewer." in response.get_data(
            as_text=True
        )
        assert _count_expenses(conn) == 0, (
            "Description over 200 characters must not save a row"
        )

    def test_post_long_description_error_keeps_entered_values(self, auth_client):
        response = auth_client.post(
            _url("add_expense"),
            data=_valid_form(amount="7.25", description="x" * 201),
        )

        assert "7.25" in response.get_data(as_text=True), (
            "Entered amount should be kept after a description error"
        )


# ---------------------------------------------------------------------------
# SQL injection attempts
# ---------------------------------------------------------------------------

class TestSqlInjection:
    def test_post_injection_in_description_is_stored_as_literal_text(
        self, auth_client, conn
    ):
        payload = "'); DROP TABLE expenses; --"
        auth_client.post(_url("add_expense"), data=_valid_form(description=payload))

        rows = _all_expenses(conn)
        assert len(rows) == 1, "Table should still exist and contain the row"
        assert rows[0][4] == payload, "Injection text should be stored verbatim"

    @pytest.mark.parametrize(
        "field, value",
        [
            ("category", "Food' OR '1'='1"),
            ("amount", "1; DROP TABLE expenses"),
            ("date", "2020-01-01' OR '1'='1"),
        ],
    )
    def test_post_injection_in_validated_field_saves_nothing(
        self, auth_client, conn, field, value
    ):
        response = auth_client.post(
            _url("add_expense"), data=_valid_form(**{field: value})
        )

        assert response.status_code == 200, (
            f"Injection in {field} should be rejected with a re-rendered form"
        )
        assert _count_expenses(conn) == 0, f"Injection in {field} must not save a row"


# ---------------------------------------------------------------------------
# create_expense() helper
# ---------------------------------------------------------------------------

class TestCreateExpenseHelper:
    def test_create_expense_inserts_row_and_returns_new_id(self, db_path, conn):
        user_id = _insert_user(conn, "helper.one@example.com")
        today = date.today().isoformat()

        new_id = create_expense(
            user_id, 12.5, "Food", today, "Lunch", db_path=db_path
        )

        assert isinstance(new_id, int), "create_expense should return the new id"
        row = conn.execute(
            "SELECT user_id, amount, category, date, description FROM expenses WHERE id = ?",
            (new_id,),
        ).fetchone()
        assert row is not None, "create_expense should insert a row with the returned id"
        assert tuple(row) == (user_id, 12.5, "Food", today, "Lunch"), (
            "Inserted row should match the arguments"
        )

    def test_create_expense_without_description_stores_null(self, db_path, conn):
        user_id = _insert_user(conn, "helper.two@example.com")

        new_id = create_expense(
            user_id, 3.0, "Other", date.today().isoformat(), db_path=db_path
        )

        description = conn.execute(
            "SELECT description FROM expenses WHERE id = ?", (new_id,)
        ).fetchone()[0]
        assert description is None, "Omitted description should be stored as NULL"

    def test_create_expense_stores_injection_text_as_literal(self, db_path, conn):
        user_id = _insert_user(conn, "helper.three@example.com")
        payload = "x'); DROP TABLE expenses; --"

        new_id = create_expense(
            user_id, 1.0, "Bills", date.today().isoformat(), payload, db_path=db_path
        )

        stored = conn.execute(
            "SELECT description FROM expenses WHERE id = ?", (new_id,)
        ).fetchone()[0]
        assert stored == payload, "Injection text should be stored verbatim"
        assert _count_expenses(conn) == 1, "Expenses table must remain intact"

    def test_create_expense_returns_distinct_ids_for_each_call(self, db_path, conn):
        user_id = _insert_user(conn, "helper.four@example.com")
        today = date.today().isoformat()

        first = create_expense(user_id, 1.0, "Food", today, db_path=db_path)
        second = create_expense(user_id, 2.0, "Food", today, db_path=db_path)

        assert first != second, "Each insert should return a new id"
        assert _count_expenses(conn) == 2, "Both inserts should be persisted"


# ---------------------------------------------------------------------------
# Navbar link
# ---------------------------------------------------------------------------

class TestNavbarLink:
    def test_navbar_shows_add_expense_link_when_logged_in(self, auth_client):
        html = auth_client.get(_url("profile")).get_data(as_text=True)

        assert "Add Expense" in html, "Logged-in navbar should show 'Add Expense'"
        assert f'href="{_url("add_expense")}"' in html, (
            "Add Expense link should point to the add_expense url"
        )

    def test_navbar_add_expense_link_sits_between_analytics_and_sign_out(
        self, auth_client
    ):
        html = auth_client.get(_url("profile")).get_data(as_text=True)

        analytics_pos = html.find(f'href="{_url("analytics")}"')
        add_pos = html.find(f'href="{_url("add_expense")}"')
        logout_pos = html.find(f'href="{_url("logout")}"')

        assert analytics_pos != -1, "Analytics link should be in the navbar"
        assert add_pos != -1, "Add Expense link should be in the navbar"
        assert logout_pos != -1, "Sign out link should be in the navbar"
        assert analytics_pos < add_pos < logout_pos, (
            "Add Expense should sit between Analytics and Sign out"
        )

    def test_navbar_hides_add_expense_link_when_logged_out(self, client):
        html = client.get(_url("login")).get_data(as_text=True)

        assert "Add Expense" not in html, "Logged-out navbar must not show 'Add Expense'"
        assert f'href="{_url("add_expense")}"' not in html, (
            "Logged-out page must not link to add_expense"
        )
