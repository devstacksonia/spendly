import re
import sqlite3
from datetime import date

import pytest
from werkzeug.security import check_password_hash

from database.db import (
    create_user,
    get_category_breakdown,
    get_db,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_id,
    init_db,
    seed_db,
)


def _insert_user(conn, email="a@example.com"):
    cur = conn.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        ("Test", email, "hash"),
    )
    conn.commit()
    return cur.lastrowid


def test_tables_exist(conn):
    names = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"users", "expenses"} <= names


def test_users_columns(conn):
    cols = {r["name"]: r for r in conn.execute("PRAGMA table_info(users)")}
    assert set(cols) == {"id", "name", "email", "password_hash", "created_at", "profile_image"}
    assert cols["name"]["notnull"] == 1
    assert cols["email"]["notnull"] == 1
    assert cols["password_hash"]["notnull"] == 1


def test_expenses_columns(conn):
    cols = {r["name"]: r for r in conn.execute("PRAGMA table_info(expenses)")}
    assert set(cols) == {
        "id", "user_id", "amount", "category", "date", "description", "created_at"
    }
    assert cols["user_id"]["notnull"] == 1
    assert cols["amount"]["notnull"] == 1
    assert cols["category"]["notnull"] == 1
    assert cols["date"]["notnull"] == 1
    assert cols["description"]["notnull"] == 0


def test_foreign_keys_pragma_on(conn):
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_fk_enforced(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date) "
            "VALUES (?, ?, ?, ?)",
            (9999, 10.0, "Food", "2026-01-01"),
        )


def test_unique_email(conn):
    _insert_user(conn, "dup@example.com")
    with pytest.raises(sqlite3.IntegrityError):
        _insert_user(conn, "dup@example.com")


@pytest.mark.parametrize("column", ["name", "email", "password_hash"])
def test_users_not_null(conn, column):
    values = {"name": "N", "email": "e@example.com", "password_hash": "h"}
    values[column] = None
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (values["name"], values["email"], values["password_hash"]),
        )


@pytest.mark.parametrize("column", ["amount", "category", "date"])
def test_expenses_not_null(conn, column):
    user_id = _insert_user(conn)
    values = {"amount": 10.0, "category": "Food", "date": "2026-01-01"}
    values[column] = None
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date) "
            "VALUES (?, ?, ?, ?)",
            (user_id, values["amount"], values["category"], values["date"]),
        )


def test_description_nullable(conn):
    user_id = _insert_user(conn)
    conn.execute(
        "INSERT INTO expenses (user_id, amount, category, date) VALUES (?, ?, ?, ?)",
        (user_id, 10.0, "Food", "2026-01-01"),
    )
    row = conn.execute("SELECT description FROM expenses").fetchone()
    assert row["description"] is None


def test_row_factory_access_by_name(conn):
    _insert_user(conn, "rf@example.com")
    row = conn.execute("SELECT name, email FROM users").fetchone()
    assert row["email"] == "rf@example.com"


def test_created_at_default_set(conn):
    _insert_user(conn)
    row = conn.execute("SELECT created_at FROM users").fetchone()
    assert row["created_at"] is not None


def test_init_db_idempotent_keeps_data(db_path):
    conn = get_db(db_path)
    _insert_user(conn, "keep@example.com")
    conn.close()

    init_db(db_path)  # second call must not raise or drop data

    conn = get_db(db_path)
    count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    conn.close()
    assert count == 1


def test_seed_populates(db_path):
    seed_db(db_path)
    conn = get_db(db_path)
    try:
        users = conn.execute("SELECT * FROM users").fetchall()
        assert len(users) >= 1
        user = users[0]
        assert user["password_hash"] != "demo123"
        assert check_password_hash(user["password_hash"], "demo123")

        expenses = conn.execute("SELECT * FROM expenses").fetchall()
        assert len(expenses) >= 5
        assert len({e["category"] for e in expenses}) > 3
        assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["date"]) for e in expenses)
        assert all(e["amount"] > 0 for e in expenses)
    finally:
        conn.close()


def test_seed_dates_in_current_month_not_future(db_path):
    seed_db(db_path)
    today = date.today()
    conn = get_db(db_path)
    try:
        dates = [r["date"] for r in conn.execute("SELECT date FROM expenses")]
    finally:
        conn.close()
    assert dates
    for value in dates:
        parsed = date.fromisoformat(value)
        assert parsed.year == today.year
        assert parsed.month == today.month
        assert parsed <= today


def test_seed_idempotent(db_path):
    seed_db(db_path)
    seed_db(db_path)
    conn = get_db(db_path)
    try:
        users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        expenses = conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
    finally:
        conn.close()
    assert users == 1
    assert expenses == 8


def test_create_user_returns_id_and_stores_hash(db_path):
    user_id = create_user("Asha", "asha@example.com", "secret123", db_path)
    assert isinstance(user_id, int)

    conn = get_db(db_path)
    try:
        row = conn.execute(
            "SELECT name, email, password_hash FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    finally:
        conn.close()
    assert row["name"] == "Asha"
    assert row["email"] == "asha@example.com"
    assert row["password_hash"] != "secret123"
    assert check_password_hash(row["password_hash"], "secret123")


def test_create_user_duplicate_email_raises(db_path):
    create_user("First", "dup@example.com", "pw12345678", db_path)
    with pytest.raises(sqlite3.IntegrityError):
        create_user("Second", "dup@example.com", "pw12345678", db_path)


def test_get_user_by_id_returns_user(db_path):
    user_id = create_user("Jane Doe", "jane@example.com", "pw12345678", db_path)
    row = get_user_by_id(user_id, db_path)
    assert row is not None
    assert row["id"] == user_id
    assert row["name"] == "Jane Doe"
    assert row["email"] == "jane@example.com"
    assert row["created_at"]


def test_get_user_by_id_excludes_password_hash(db_path):
    user_id = create_user("Jane Doe", "jane@example.com", "pw12345678", db_path)
    row = get_user_by_id(user_id, db_path)
    assert "password_hash" not in row.keys()


def test_get_user_by_id_missing_returns_none(db_path):
    assert get_user_by_id(9999, db_path) is None


def _expense(db_path, user_id, amount, category, day, description=None):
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


def test_get_summary_stats_empty_user(db_path):
    user_id = create_user("Empty", "empty@example.com", "pw12345678", db_path)
    stats = get_summary_stats(user_id, db_path=db_path)
    assert stats == {"total": 0, "count": 0, "top_category": None}


def test_get_summary_stats_respects_date_range(db_path):
    user_id = create_user("Stats", "stats@example.com", "pw12345678", db_path)
    _expense(db_path, user_id, 100, "Food", "2026-12-01")
    _expense(db_path, user_id, 300, "Bills", "2026-12-05")
    stats = get_summary_stats(user_id, "2026-12-04", "2026-12-31", db_path)
    assert stats["total"] == 300
    assert stats["count"] == 1
    assert stats["top_category"] == "Bills"


def test_get_recent_transactions_newest_first_with_limit(db_path):
    user_id = create_user("Recent", "recent@example.com", "pw12345678", db_path)
    _expense(db_path, user_id, 1, "Food", "2026-12-01", "first")
    _expense(db_path, user_id, 2, "Food", "2026-12-03", "second")
    _expense(db_path, user_id, 3, "Food", "2026-12-02", "third")
    rows = get_recent_transactions(user_id, limit=2, db_path=db_path)
    assert [r["description"] for r in rows] == ["second", "third"]


def test_get_category_breakdown_percentages(db_path):
    user_id = create_user("Cats", "cats@example.com", "pw12345678", db_path)
    _expense(db_path, user_id, 100, "Food", "2026-12-01")
    _expense(db_path, user_id, 300, "Bills", "2026-12-05")
    breakdown = get_category_breakdown(user_id, db_path=db_path)
    assert breakdown[0]["category"] == "Bills"
    assert breakdown[0]["percent"] == 75
    assert breakdown[1]["percent"] == 25
