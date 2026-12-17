"""Tests for Step 08: Edit Expense (GET/POST /expenses/<id>/edit).

Spec: .claude/specs/08-edit-expense.md
"""
import re
from datetime import date, timedelta

import pytest
from flask import url_for

from app import app as flask_app
from database.db import (
    EXPENSE_CATEGORIES,
    create_expense,
    get_expense_for_user,
    get_summary_stats,
    update_expense,
)

CATEGORIES = list(EXPENSE_CATEGORIES)
EMAIL = "expense.editor@example.com"
PASSWORD = "securepass123"
AMOUNT_ERROR = "Enter an amount greater than 0 with at most 2 decimal places."
DATE_ERROR = "Enter a valid date."
CATEGORY_ERROR = "Please choose a valid category."
MISSING_ID = 999999


# ---------------------------------------------------------------------------
# Helpers and fixtures
# ---------------------------------------------------------------------------

def _url(endpoint, **values):
    """Resolve an endpoint to its path without hardcoding URLs."""
    with flask_app.test_request_context():
        return url_for(endpoint, **values)


def _valid_form(**overrides):
    """Build a valid edit-expense form payload. Pass None to omit a field."""
    form = {
        "amount": "42.00",
        "category": "Transport",
        "date": date.today().isoformat(),
        "description": "Edited note",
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


def _insert_user(conn, email):
    cur = conn.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        ("Helper User", email, "not-a-real-hash"),
    )
    conn.commit()
    return cur.lastrowid


def _get_expense(conn, expense_id):
    return conn.execute(
        "SELECT id, user_id, amount, category, date, description "
        "FROM expenses WHERE id = ?",
        (expense_id,),
    ).fetchone()


def _seed_expense(db_path, user_id, **overrides):
    """Insert one expense for user_id and return its id."""
    fields = {
        "amount": 1200.5,
        "category": "Bills",
        "date": date.today().isoformat(),
        "description": "Old note",
    }
    fields.update(overrides)
    return create_expense(
        user_id,
        fields["amount"],
        fields["category"],
        fields["date"],
        fields["description"],
        db_path=db_path,
    )


@pytest.fixture
def auth_client(client):
    """A test client that has registered and logged in as EMAIL."""
    client.post(
        _url("register"),
        data={
            "name": "Expense Editor",
            "email": EMAIL,
            "password": PASSWORD,
            "confirm_password": PASSWORD,
        },
    )
    client.post(_url("login"), data={"email": EMAIL, "password": PASSWORD})
    return client


@pytest.fixture
def own_expense(auth_client, db_path, conn):
    """An expense owned by the logged-in user. Returns its id."""
    return _seed_expense(db_path, _user_id(conn))


# ---------------------------------------------------------------------------
# Auth guard
# ---------------------------------------------------------------------------

class TestAuth:
    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_anonymous_request_redirects_to_login(self, client, db_path, method):
        expense_id = _seed_expense(db_path, _insert_user_for_db(db_path))

        response = client.open(
            _url("edit_expense", id=expense_id), method=method, data=_valid_form()
        )

        assert response.status_code == 302, (
            f"Anonymous {method} /expenses/<id>/edit should redirect"
        )
        assert _url("login") in response.headers["Location"], (
            f"Anonymous {method} /expenses/<id>/edit should redirect to login"
        )

    def test_anonymous_post_changes_nothing(self, client, db_path, conn):
        other_id = _insert_user_for_db(db_path)
        expense_id = _seed_expense(db_path, other_id)
        before = _get_expense(conn, expense_id)

        client.post(_url("edit_expense", id=expense_id), data=_valid_form())

        assert _get_expense(conn, expense_id) == before, (
            "Anonymous POST must not change any expense row"
        )

    def test_stale_session_is_cleared_and_redirected_to_login(self, client, own_expense):
        with client.session_transaction() as sess:
            sess["user_id"] = MISSING_ID  # no such user

        response = client.get(_url("edit_expense", id=own_expense))

        assert response.status_code == 302, "Missing user should redirect, not 404"
        assert _url("login") in response.headers["Location"]
        with client.session_transaction() as sess:
            assert "user_id" not in sess, "Stale session should be cleared"

    def test_stale_session_post_changes_nothing(self, client, own_expense, conn):
        before = _get_expense(conn, own_expense)
        with client.session_transaction() as sess:
            sess["user_id"] = MISSING_ID

        response = client.post(
            _url("edit_expense", id=own_expense), data=_valid_form()
        )

        assert response.status_code == 302, "Stale session POST should redirect"
        assert _get_expense(conn, own_expense) == before, (
            "Stale session POST must not change the row"
        )


def _insert_user_for_db(db_path):
    """Create a second user directly through sqlite and return its id."""
    from database.db import get_db

    conn = get_db(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Other User", "other.owner@example.com", "not-a-real-hash"),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# GET /expenses/<id>/edit - rendering and prefill
# ---------------------------------------------------------------------------

class TestGet:
    def test_renders_form_in_base_layout(self, auth_client, own_expense):
        response = auth_client.get(_url("edit_expense", id=own_expense))
        html = response.get_data(as_text=True)

        assert response.status_code == 200, "Owner GET should return 200"
        assert "<form" in html, "Edit page should contain a form"
        assert _url("edit_expense", id=own_expense) in html, (
            "Form action should point to this expense's edit url"
        )
        assert _url("logout") in html, (
            "Page should be rendered inside the base layout (logged-in nav present)"
        )

    def test_no_placeholder_text(self, auth_client, own_expense):
        html = auth_client.get(_url("edit_expense", id=own_expense)).get_data(
            as_text=True
        )

        assert "coming in Step 8" not in html, "Placeholder text must be gone"

    def test_form_is_prefilled_with_stored_values(
        self, auth_client, db_path, conn, own_expense
    ):
        html = auth_client.get(_url("edit_expense", id=own_expense)).get_data(
            as_text=True
        )

        assert 'value="1200.50"' in html, "Amount should be prefilled to two decimals"
        assert f'value="{date.today().isoformat()}"' in html, (
            "Date should be prefilled with the stored ISO date"
        )
        assert 'value="Old note"' in html, "Description should be prefilled"
        assert '<option value="Bills" selected>' in html, (
            "Stored category should be the selected option"
        )

    def test_null_description_prefills_as_empty(self, auth_client, db_path, conn):
        expense_id = _seed_expense(db_path, _user_id(conn), description=None)

        html = auth_client.get(_url("edit_expense", id=expense_id)).get_data(
            as_text=True
        )
        tags = re.findall(r"<input[^>]*name=\"description\"[^>]*>", html)

        assert tags, "Description input should be rendered"
        assert any('value=""' in tag for tag in tags), (
            "NULL description should prefill as an empty value"
        )

    def test_amount_with_fractional_value_renders_two_decimals(
        self, auth_client, db_path, conn
    ):
        expense_id = _seed_expense(db_path, _user_id(conn), amount=7)

        html = auth_client.get(_url("edit_expense", id=expense_id)).get_data(
            as_text=True
        )

        assert 'value="7.00"' in html, "Whole amounts should still show two decimals"


# ---------------------------------------------------------------------------
# POST /expenses/<id>/edit - valid updates
# ---------------------------------------------------------------------------

class TestUpdate:
    def test_valid_post_redirects_to_profile(self, auth_client, own_expense):
        response = auth_client.post(
            _url("edit_expense", id=own_expense), data=_valid_form()
        )

        assert response.status_code == 302, "Successful edit should redirect"
        assert _url("profile") in response.headers["Location"], (
            "Successful edit should redirect to profile"
        )

    def test_valid_post_shows_success_flash(self, auth_client, own_expense):
        response = auth_client.post(
            _url("edit_expense", id=own_expense),
            data=_valid_form(),
            follow_redirects=True,
        )

        assert "Expense updated." in response.get_data(as_text=True)

    def test_valid_post_updates_only_that_row(
        self, auth_client, db_path, conn, own_expense
    ):
        sibling_id = _seed_expense(db_path, _user_id(conn), description="Sibling")
        sibling_before = _get_expense(conn, sibling_id)
        new_date = (date.today() - timedelta(days=3)).isoformat()

        auth_client.post(
            _url("edit_expense", id=own_expense),
            data=_valid_form(
                amount="88.25", category="Health", date=new_date, description="Pharmacy"
            ),
        )

        row = _get_expense(conn, own_expense)
        assert row[2] == pytest.approx(88.25), "Amount should be updated"
        assert row[3] == "Health", "Category should be updated"
        assert row[4] == new_date, "Date should be updated"
        assert row[5] == "Pharmacy", "Description should be updated"
        assert row[1] == _user_id(conn), "Owner must not change"
        assert _get_expense(conn, sibling_id) == sibling_before, (
            "Other expenses must not be changed"
        )

    def test_updated_values_appear_in_profile_recent_transactions(
        self, auth_client, own_expense
    ):
        auth_client.post(
            _url("edit_expense", id=own_expense),
            data=_valid_form(description="Renamed marker note"),
        )

        html = auth_client.get(_url("profile")).get_data(as_text=True)
        assert "Renamed marker note" in html, (
            "Updated description should appear in recent transactions"
        )

    def test_profile_totals_reflect_change(
        self, auth_client, db_path, conn, own_expense
    ):
        auth_client.post(
            _url("edit_expense", id=own_expense),
            data=_valid_form(amount="300", category="Health"),
        )

        stats = get_summary_stats(_user_id(conn), db_path=db_path)
        assert stats["total"] == pytest.approx(300), "Total should use the new amount"
        assert stats["top_category"] == "Health", (
            "Top category should reflect the new category"
        )

    def test_blank_description_stores_null(self, auth_client, conn, own_expense):
        auth_client.post(
            _url("edit_expense", id=own_expense), data=_valid_form(description="   ")
        )

        assert _get_expense(conn, own_expense)[5] is None, (
            "Blank description should be stored as NULL"
        )

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_each_fixed_category_is_accepted(self, auth_client, conn, own_expense, category):
        response = auth_client.post(
            _url("edit_expense", id=own_expense), data=_valid_form(category=category)
        )

        assert response.status_code == 302, f"Category '{category}' should be accepted"
        assert _get_expense(conn, own_expense)[3] == category

    def test_profile_lists_edit_link_for_expense(self, auth_client, own_expense):
        html = auth_client.get(_url("profile")).get_data(as_text=True)

        assert f'href="{_url("edit_expense", id=own_expense)}"' in html, (
            "Recent transactions should link each row to its edit page"
        )


# ---------------------------------------------------------------------------
# Missing expenses and ownership
# ---------------------------------------------------------------------------

class TestNotFoundAndOwnership:
    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_missing_expense_returns_404(self, auth_client, method):
        response = auth_client.open(
            _url("edit_expense", id=MISSING_ID), method=method, data=_valid_form()
        )

        assert response.status_code == 404, (
            f"{method} on a missing expense should return 404"
        )

    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_missing_expense_with_invalid_body_still_404(self, auth_client, method):
        response = auth_client.open(
            _url("edit_expense", id=MISSING_ID),
            method=method,
            data=_valid_form(amount="abc"),
        )

        assert response.status_code == 404, (
            "Invalid POST to a missing expense should 404, not show a form error"
        )

    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_other_users_expense_returns_404(self, auth_client, db_path, conn, method):
        other_id = _insert_user(conn, "neighbour.owner@example.com")
        foreign_expense = _seed_expense(db_path, other_id, description="Not yours")
        before = _get_expense(conn, foreign_expense)

        response = auth_client.open(
            _url("edit_expense", id=foreign_expense), method=method, data=_valid_form()
        )

        assert response.status_code == 404, (
            f"{method} on another user's expense should return 404"
        )
        assert _get_expense(conn, foreign_expense) == before, (
            "Another user's expense must not be changed"
        )

    @pytest.mark.parametrize("method", ["GET", "POST"])
    def test_other_users_expense_with_invalid_body_still_404(
        self, auth_client, db_path, conn, method
    ):
        other_id = _insert_user(conn, "neighbour.two@example.com")
        foreign_expense = _seed_expense(db_path, other_id)

        response = auth_client.open(
            _url("edit_expense", id=foreign_expense),
            method=method,
            data=_valid_form(amount="abc"),
        )

        assert response.status_code == 404, (
            "Invalid POST to another user's expense should 404 without revealing it"
        )


# ---------------------------------------------------------------------------
# POST validation - each failure re-renders and saves nothing
# ---------------------------------------------------------------------------

class TestValidation:
    @pytest.mark.parametrize(
        "amount", ["", "0", "-5", "1.234", "abc", "nan", "inf", "1e999"]
    )
    def test_invalid_amount_rerenders_and_changes_nothing(
        self, auth_client, conn, own_expense, amount
    ):
        before = _get_expense(conn, own_expense)

        response = auth_client.post(
            _url("edit_expense", id=own_expense), data=_valid_form(amount=amount)
        )

        assert response.status_code == 200, (
            f"Invalid amount {amount!r} should re-render the form"
        )
        assert _get_expense(conn, own_expense) == before, (
            f"Invalid amount {amount!r} must not change the row"
        )

    def test_invalid_amount_shows_error_flash(self, auth_client, own_expense):
        html = auth_client.post(
            _url("edit_expense", id=own_expense), data=_valid_form(amount="abc")
        ).get_data(as_text=True)

        assert 'class="flash flash-error"' in html
        assert AMOUNT_ERROR in html

    def test_invalid_category_rerenders_and_changes_nothing(
        self, auth_client, conn, own_expense
    ):
        before = _get_expense(conn, own_expense)

        response = auth_client.post(
            _url("edit_expense", id=own_expense),
            data=_valid_form(category="Food; DROP TABLE expenses"),
        )

        assert response.status_code == 200, "Invalid category should re-render"
        assert CATEGORY_ERROR in response.get_data(as_text=True)
        assert _get_expense(conn, own_expense) == before, (
            "Invalid category must not change the row"
        )

    @pytest.mark.parametrize(
        "bad_date",
        [None, "", "not-a-date", "2026/12/15", "2024-13-45"],
        ids=["missing", "empty", "garbage", "slashes", "invalid_month"],
    )
    def test_invalid_date_rerenders_without_server_error(
        self, auth_client, conn, own_expense, bad_date
    ):
        before = _get_expense(conn, own_expense)

        response = auth_client.post(
            _url("edit_expense", id=own_expense), data=_valid_form(date=bad_date)
        )

        assert response.status_code == 200, (
            f"Invalid date {bad_date!r} should re-render (no 500, no redirect)"
        )
        assert DATE_ERROR in response.get_data(as_text=True)
        assert _get_expense(conn, own_expense) == before, (
            f"Invalid date {bad_date!r} must not change the row"
        )

    def test_future_date_rejected(self, auth_client, conn, own_expense):
        before = _get_expense(conn, own_expense)
        future = (date.today() + timedelta(days=1)).isoformat()

        response = auth_client.post(
            _url("edit_expense", id=own_expense), data=_valid_form(date=future)
        )

        assert response.status_code == 200
        assert "The date cannot be in the future." in response.get_data(as_text=True)
        assert _get_expense(conn, own_expense) == before

    def test_date_before_2000_rejected(self, auth_client, conn, own_expense):
        before = _get_expense(conn, own_expense)

        response = auth_client.post(
            _url("edit_expense", id=own_expense), data=_valid_form(date="1999-12-31")
        )

        assert response.status_code == 200
        assert "Enter a date from 2000 onwards." in response.get_data(as_text=True)
        assert _get_expense(conn, own_expense) == before

    def test_description_over_200_chars_rejected(self, auth_client, conn, own_expense):
        before = _get_expense(conn, own_expense)

        response = auth_client.post(
            _url("edit_expense", id=own_expense),
            data=_valid_form(description="a" * 201),
        )

        assert response.status_code == 200
        assert "Description must be 200 characters or fewer." in response.get_data(
            as_text=True
        )
        assert _get_expense(conn, own_expense) == before

    def test_error_keeps_submitted_values(self, auth_client, own_expense):
        html = auth_client.post(
            _url("edit_expense", id=own_expense),
            data=_valid_form(amount="1.234", description="Keep me around"),
        ).get_data(as_text=True)

        assert "1.234" in html, "Submitted amount should be kept in the form"
        assert "Keep me around" in html, "Submitted description should be kept"

    def test_error_keeps_selected_category(self, auth_client, own_expense):
        html = auth_client.post(
            _url("edit_expense", id=own_expense),
            data=_valid_form(amount="abc", category="Shopping"),
        ).get_data(as_text=True)

        assert '<option value="Shopping" selected>' in html, (
            "Submitted category should stay selected after an error"
        )


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

class TestDbHelpers:
    def test_get_expense_for_user_returns_owned_row(self, db_path, conn):
        owner = _insert_user(conn, "helper.owner@example.com")
        expense_id = _seed_expense(db_path, owner)

        row = get_expense_for_user(expense_id, owner, db_path=db_path)

        assert row is not None, "Owner should get their expense back"
        assert row["category"] == "Bills"

    def test_get_expense_for_user_returns_none_for_other_user(self, db_path, conn):
        owner = _insert_user(conn, "helper.real@example.com")
        intruder = _insert_user(conn, "helper.intruder@example.com")
        expense_id = _seed_expense(db_path, owner)

        assert get_expense_for_user(expense_id, intruder, db_path=db_path) is None, (
            "Non-owner must get None, same as a missing expense"
        )

    def test_get_expense_for_user_returns_none_for_missing_id(self, db_path, conn):
        owner = _insert_user(conn, "helper.none@example.com")

        assert get_expense_for_user(MISSING_ID, owner, db_path=db_path) is None

    def test_update_expense_returns_one_for_owner(self, db_path, conn):
        owner = _insert_user(conn, "helper.updater@example.com")
        expense_id = _seed_expense(db_path, owner)

        changed = update_expense(
            expense_id, owner, 5.0, "Food", date.today().isoformat(), "x",
            db_path=db_path,
        )

        assert changed == 1, "Owner update should change exactly one row"

    def test_update_expense_returns_zero_for_other_user_and_leaves_row(
        self, db_path, conn
    ):
        owner = _insert_user(conn, "helper.guarded@example.com")
        intruder = _insert_user(conn, "helper.attacker@example.com")
        expense_id = _seed_expense(db_path, owner, amount=10.0)
        before = _get_expense(conn, expense_id)

        changed = update_expense(
            expense_id, intruder, 999.0, "Food", date.today().isoformat(), "hijack",
            db_path=db_path,
        )

        assert changed == 0, "Non-owner update should change no rows"
        assert _get_expense(conn, expense_id) == before, "Row must be unchanged"

    def test_update_expense_returns_zero_for_missing_id(self, db_path, conn):
        owner = _insert_user(conn, "helper.ghost@example.com")

        changed = update_expense(
            MISSING_ID, owner, 1.0, "Food", date.today().isoformat(), None,
            db_path=db_path,
        )

        assert changed == 0

    def test_update_expense_stores_injection_text_as_literal(self, db_path, conn):
        owner = _insert_user(conn, "helper.literal@example.com")
        expense_id = _seed_expense(db_path, owner)
        payload = "x'); DROP TABLE expenses; --"

        update_expense(
            expense_id, owner, 2.0, "Food", date.today().isoformat(), payload,
            db_path=db_path,
        )

        assert _get_expense(conn, expense_id)[5] == payload, (
            "Injection text should be stored verbatim"
        )
        count = conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        assert count == 1, "Expenses table must remain intact"
