import os
import sqlite3
from datetime import date

from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "expense_tracker.db")

# Fixed expense categories. The app validates against this list.
EXPENSE_CATEGORIES = (
    "Food",
    "Bills",
    "Transport",
    "Shopping",
    "Health",
    "Entertainment",
    "Other",
)


def get_db(db_path=None):
    """Return a SQLite connection with Row access and foreign keys enabled."""
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path=None):
    """Create the users and expenses tables if they do not already exist."""
    conn = get_db(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL,
                email         TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at    TEXT DEFAULT (datetime('now')),
                profile_image TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL REFERENCES users(id),
                amount      REAL NOT NULL,
                category    TEXT NOT NULL,
                date        TEXT NOT NULL,
                description TEXT,
                created_at  TEXT DEFAULT (datetime('now'))
            )
            """
        )
        # Migration: CREATE TABLE IF NOT EXISTS leaves older users tables untouched.
        user_cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
        if "profile_image" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN profile_image TEXT")
        conn.commit()
    finally:
        conn.close()


def seed_db(db_path=None):
    """Insert a demo user and sample expenses. No-op if any user already exists."""
    conn = get_db(db_path)
    try:
        existing = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if existing > 0:
            return

        cursor = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (
                "Demo User",
                "demo@spendly.com",
                generate_password_hash("demo123"),
            ),
        )
        user_id = cursor.lastrowid

        today = date.today()

        def day_of_month(day):
            # Keep seed dates inside the current month and not in the future.
            return today.replace(day=min(day, today.day)).isoformat()

        expenses = [
            (user_id, 180.00, "Food", day_of_month(1), "Lunch thali"),
            (user_id, 1200.50, "Bills", day_of_month(2), "Electricity bill"),
            (user_id, 350.00, "Transport", day_of_month(3), "Metro card recharge"),
            (user_id, 3499.00, "Shopping", day_of_month(4), "Running shoes"),
            (user_id, 850.00, "Health", day_of_month(5), None),
            (user_id, 499.00, "Entertainment", day_of_month(6), "Streaming subscription"),
            (user_id, 260.75, "Food", day_of_month(7), "Groceries"),
            (user_id, 120.00, "Other", day_of_month(8), "Stationery"),
        ]
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            expenses,
        )
        conn.commit()
    finally:
        conn.close()


def get_user_by_email(email, db_path=None):
    """Return the user row matching email, or None if no user is registered with it."""
    conn = get_db(db_path)
    try:
        return conn.execute(
            "SELECT id, name, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    finally:
        conn.close()


def get_user_by_id(user_id, db_path=None):
    """Return the user row (id, name, email, created_at, profile_image) for user_id, or None."""
    conn = get_db(db_path)
    try:
        return conn.execute(
            "SELECT id, name, email, created_at, profile_image FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()


def get_summary_stats(user_id, date_from=None, date_to=None, db_path=None):
    """Return total spent, expense count and top category for a user.

    date_from / date_to are optional ISO dates (YYYY-MM-DD), inclusive.
    """
    conn = get_db(db_path)
    try:
        totals = conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count
            FROM expenses
            WHERE user_id = ?
              AND (? IS NULL OR date >= ?)
              AND (? IS NULL OR date <= ?)
            """,
            (user_id, date_from, date_from, date_to, date_to),
        ).fetchone()
        top = conn.execute(
            """
            SELECT category
            FROM expenses
            WHERE user_id = ?
              AND (? IS NULL OR date >= ?)
              AND (? IS NULL OR date <= ?)
            GROUP BY category
            ORDER BY SUM(amount) DESC
            LIMIT 1
            """,
            (user_id, date_from, date_from, date_to, date_to),
        ).fetchone()
        return {
            "total": totals["total"],
            "count": totals["count"],
            "top_category": top["category"] if top else None,
        }
    finally:
        conn.close()


def get_recent_transactions(user_id, date_from=None, date_to=None, limit=10, db_path=None):
    """Return the most recent expenses for a user, newest first."""
    conn = get_db(db_path)
    try:
        return conn.execute(
            """
            SELECT id, amount, category, date, description
            FROM expenses
            WHERE user_id = ?
              AND (? IS NULL OR date >= ?)
              AND (? IS NULL OR date <= ?)
            ORDER BY date DESC, id DESC
            LIMIT ?
            """,
            (user_id, date_from, date_from, date_to, date_to, limit),
        ).fetchall()
    finally:
        conn.close()


def get_category_breakdown(user_id, date_from=None, date_to=None, db_path=None):
    """Return per-category totals (largest first) with each category's percent share."""
    conn = get_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT category, SUM(amount) AS total
            FROM expenses
            WHERE user_id = ?
              AND (? IS NULL OR date >= ?)
              AND (? IS NULL OR date <= ?)
            GROUP BY category
            ORDER BY total DESC
            """,
            (user_id, date_from, date_from, date_to, date_to),
        ).fetchall()
    finally:
        conn.close()

    grand_total = sum(row["total"] for row in rows)
    return [
        {
            "category": row["category"],
            "total": row["total"],
            "percent": round(row["total"] / grand_total * 100) if grand_total else 0,
        }
        for row in rows
    ]


def create_user(name, email, password, db_path=None):
    """Insert a new user with a hashed password and return the new user id.

    Raises sqlite3.IntegrityError if the email is already registered.
    """
    conn = get_db(db_path)
    try:
        cursor = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, generate_password_hash(password)),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def create_expense(user_id, amount, category, date, description=None, db_path=None):
    """Insert one expense for a user and return the new expense id.

    Input is not validated here; the route is responsible for that.
    """
    conn = get_db(db_path)
    try:
        cursor = conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, date, description),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def get_expense_for_user(expense_id, user_id, db_path=None):
    """Return the expense row if user_id owns it, else None.

    Ownership is checked in the WHERE clause, so another user's expense
    is indistinguishable from a missing one.
    """
    conn = get_db(db_path)
    try:
        return conn.execute(
            "SELECT id, amount, category, date, description "
            "FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, user_id),
        ).fetchone()
    finally:
        conn.close()


def update_expense(expense_id, user_id, amount, category, date, description=None, db_path=None):
    """Update an expense owned by user_id and return the rows changed.

    Returns 0 when the expense is missing or belongs to another user.
    """
    conn = get_db(db_path)
    try:
        cursor = conn.execute(
            "UPDATE expenses SET amount = ?, category = ?, date = ?, description = ? "
            "WHERE id = ? AND user_id = ?",
            (amount, category, date, description, expense_id, user_id),
        )
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def update_profile_image(user_id, filename, db_path=None):
    """Store the saved avatar filename for a user. Pass None to clear it."""
    conn = get_db(db_path)
    try:
        conn.execute(
            "UPDATE users SET profile_image = ? WHERE id = ?",
            (filename, user_id),
        )
        conn.commit()
    finally:
        conn.close()
