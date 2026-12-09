import pytest
from werkzeug.security import check_password_hash

VALID = {
    "name": "Ravi Kumar",
    "email": "ravi@example.com",
    "password": "password123",
    "confirm_password": "password123",
}


def _count_users(db_path):
    from database.db import get_db

    conn = get_db(db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        conn.close()


def _fetch_user(db_path, email):
    from database.db import get_db

    conn = get_db(db_path)
    try:
        return conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()
    finally:
        conn.close()


def test_get_register_renders_form(client):
    resp = client.get("/register")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'action="/register"' in html
    for field in ("name", "email", "password", "confirm_password"):
        assert f'name="{field}"' in html


def test_valid_post_creates_user_and_redirects_to_login(client, db_path):
    resp = client.post("/register", data=VALID)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")

    user = _fetch_user(db_path, VALID["email"])
    assert user is not None
    assert user["name"] == VALID["name"]
    assert user["password_hash"] != VALID["password"]
    assert check_password_hash(user["password_hash"], VALID["password"])


def test_success_message_shown_on_login_page(client):
    resp = client.post("/register", data=VALID, follow_redirects=True)
    assert resp.status_code == 200
    assert "Account created. Please sign in." in resp.get_data(as_text=True)


def test_mismatched_passwords_rerender_without_insert(client, db_path):
    data = {**VALID, "confirm_password": "different456"}
    resp = client.post("/register", data=data)
    assert resp.status_code == 200
    assert "Passwords do not match." in resp.get_data(as_text=True)
    assert _count_users(db_path) == 0


def test_duplicate_email_rejected(client, db_path):
    client.post("/register", data=VALID)
    resp = client.post("/register", data=VALID)
    assert resp.status_code == 200
    assert "Email already registered." in resp.get_data(as_text=True)
    assert _count_users(db_path) == 1


def test_duplicate_email_ignores_case_and_whitespace(client, db_path):
    client.post("/register", data=VALID)
    variant = {**VALID, "email": "  RAVI@Example.com "}
    resp = client.post("/register", data=variant)
    assert resp.status_code == 200
    assert "Email already registered." in resp.get_data(as_text=True)
    assert _count_users(db_path) == 1


@pytest.mark.parametrize("field", ["name", "email", "password", "confirm_password"])
def test_empty_field_rejected(client, db_path, field):
    data = {**VALID, field: ""}
    resp = client.post("/register", data=data)
    assert resp.status_code == 200
    assert "All fields are required." in resp.get_data(as_text=True)
    assert _count_users(db_path) == 0


def test_whitespace_only_name_rejected(client, db_path):
    data = {**VALID, "name": "   "}
    resp = client.post("/register", data=data)
    assert resp.status_code == 200
    assert "All fields are required." in resp.get_data(as_text=True)
    assert _count_users(db_path) == 0


def test_repeated_valid_submission_keeps_one_row(client, db_path):
    client.post("/register", data=VALID)
    client.post("/register", data=VALID)
    assert _count_users(db_path) == 1


def test_rerender_keeps_name_and_email_not_password(client):
    data = {**VALID, "confirm_password": "mismatch999"}
    resp = client.post("/register", data=data)
    html = resp.get_data(as_text=True)
    assert f'value="{VALID["name"]}"' in html
    assert f'value="{VALID["email"]}"' in html
    assert VALID["password"] not in html


@pytest.mark.parametrize("method", ["put", "delete"])
def test_unsupported_methods_return_405(client, method):
    resp = getattr(client, method)("/register")
    assert resp.status_code == 405
