import pytest

from database.db import create_user, get_user_by_email

EMAIL = "user@example.com"
PASSWORD = "pass1234"
BAD_MSG = "Invalid email or password."


@pytest.fixture
def user_id(db_path):
    return create_user("Test User", EMAIL, PASSWORD, db_path)


def _login(client, email, password):
    return client.post("/login", data={"email": email, "password": password})


def test_get_login_renders_form(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'action="/login"' in html
    assert 'name="email"' in html
    assert 'name="password"' in html
    assert 'href="/register"' in html


def test_login_success_sets_session_and_redirects(client, user_id):
    resp = _login(client, EMAIL, PASSWORD)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")
    with client.session_transaction() as sess:
        assert sess["user_id"] == user_id
        assert isinstance(sess["user_id"], int)


def test_login_success_dashboard_page_renders(client, user_id):
    # Regression: base.html must render for a logged-in user without a BuildError.
    resp = _login(client, EMAIL, PASSWORD)
    resp = client.get(resp.headers["Location"])
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'href="/logout"' in html
    assert 'href="/analytics"' in html


def test_login_wrong_password_shows_generic_error(client, user_id):
    resp = _login(client, EMAIL, "wrong-password")
    assert resp.status_code == 200
    assert BAD_MSG in resp.get_data(as_text=True)
    with client.session_transaction() as sess:
        assert "user_id" not in sess


def test_login_unknown_email_shows_same_error(client):
    resp = _login(client, "nobody@example.com", PASSWORD)
    assert resp.status_code == 200
    assert BAD_MSG in resp.get_data(as_text=True)
    with client.session_transaction() as sess:
        assert "user_id" not in sess


@pytest.mark.parametrize(
    "email, password",
    [("", PASSWORD), (EMAIL, ""), ("", "")],
)
def test_login_empty_fields_rejected(client, user_id, email, password):
    resp = _login(client, email, password)
    assert resp.status_code == 200
    assert "Email and password are required." in resp.get_data(as_text=True)
    with client.session_transaction() as sess:
        assert "user_id" not in sess


def test_login_email_is_case_insensitive_and_trimmed(client, user_id):
    resp = _login(client, "  USER@Example.COM ", PASSWORD)
    assert resp.status_code == 302
    with client.session_transaction() as sess:
        assert sess["user_id"] == user_id


def test_failed_login_prefills_email(client, user_id):
    resp = _login(client, EMAIL, "wrong-password")
    assert f'value="{EMAIL}"' in resp.get_data(as_text=True)


def test_login_clears_stale_session_data(client, user_id):
    with client.session_transaction() as sess:
        sess["junk"] = "stale"
    _login(client, EMAIL, PASSWORD)
    with client.session_transaction() as sess:
        assert "junk" not in sess
        assert sess["user_id"] == user_id


@pytest.mark.parametrize(
    "path, destination",
    [("/login", "/profile"), ("/register", "/")],
)
def test_logged_in_user_redirected_from_auth_pages(client, user_id, path, destination):
    _login(client, EMAIL, PASSWORD)
    resp = client.get(path)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith(destination)


def test_logged_in_user_cannot_post_register(client, user_id, db_path):
    _login(client, EMAIL, PASSWORD)
    resp = client.post(
        "/register",
        data={
            "name": "Other",
            "email": "other@example.com",
            "password": "pass1234",
            "confirm_password": "pass1234",
        },
    )
    assert resp.status_code == 302
    assert get_user_by_email("other@example.com", db_path) is None


def test_logout_clears_session_and_redirects(client, user_id):
    _login(client, EMAIL, PASSWORD)
    resp = client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")
    with client.session_transaction() as sess:
        assert "user_id" not in sess


def test_logout_is_not_stub(client):
    resp = client.get("/logout")
    assert "coming in Step 3" not in resp.get_data(as_text=True)


def test_logout_when_logged_out_redirects(client):
    resp = client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")


def test_get_user_by_email_found(db_path, user_id):
    row = get_user_by_email(EMAIL, db_path)
    assert row is not None
    assert row["id"] == user_id
    assert row["email"] == EMAIL


def test_get_user_by_email_missing(db_path):
    assert get_user_by_email("nobody@example.com", db_path) is None
