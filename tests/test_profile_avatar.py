import io
import os
import re
import sqlite3

import pytest

import app as app_module
from database.db import create_user, get_db, get_user_by_id, init_db, update_profile_image

PASSWORD = "demo1234"
NAME_RE = re.compile(r"^\d+-[0-9a-f]{32}\.(png|jpg|webp)$")
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP_BYTES = b"RIFF" + b"\x24\x00\x00\x00" + b"WEBPVP8 " + b"\x00" * 64


@pytest.fixture
def user_id(db_path):
    return create_user("Demo User", "avatar@example.com", PASSWORD, db_path)


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(app_module, "UPLOAD_DIR", str(upload_dir))
    return upload_dir


def _login(client, user_id):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id


def _upload(client, data, filename="photo.png"):
    return client.post(
        "/profile/picture",
        data={"avatar": (io.BytesIO(data), filename)},
        content_type="multipart/form-data",
    )


def _stored_image(db_path, user_id):
    return get_user_by_id(user_id, db_path)["profile_image"]


@pytest.mark.parametrize(
    "data, filename, ext",
    [
        (PNG_BYTES, "photo.png", ".png"),
        (JPEG_BYTES, "photo.jpg", ".jpg"),
        (WEBP_BYTES, "photo.webp", ".webp"),
    ],
)
def test_valid_image_is_accepted(client, db_path, user_id, uploads, data, filename, ext):
    _login(client, user_id)
    resp = _upload(client, data, filename)

    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")
    stored = _stored_image(db_path, user_id)
    assert NAME_RE.match(stored)
    assert stored.endswith(ext)
    assert stored.startswith(f"{user_id}-")
    assert (uploads / stored).read_bytes() == data


def test_original_filename_is_not_used(client, db_path, user_id, uploads):
    _login(client, user_id)
    _upload(client, PNG_BYTES, "my-secret-holiday.png")

    stored = _stored_image(db_path, user_id)
    assert "holiday" not in stored
    assert NAME_RE.match(stored)


def test_text_bytes_with_png_name_are_rejected(client, db_path, user_id, uploads):
    _login(client, user_id)
    resp = _upload(client, b"this is not an image", "fake.png")

    assert resp.status_code == 302
    assert _stored_image(db_path, user_id) is None
    assert os.listdir(uploads) == []
    page = client.get("/profile", follow_redirects=True).get_data(as_text=True)
    assert "Please upload a PNG, JPEG or WebP image." in page


def test_empty_upload_is_rejected(client, db_path, user_id, uploads):
    _login(client, user_id)
    resp = _upload(client, b"", "empty.png")

    assert resp.status_code == 302
    assert _stored_image(db_path, user_id) is None
    assert os.listdir(uploads) == []


def test_file_over_2mb_is_rejected_with_flash(client, db_path, user_id, uploads):
    _login(client, user_id)
    # Body stays under MAX_CONTENT_LENGTH, so the view's own size check handles it.
    too_big = PNG_BYTES + b"\x00" * (2 * 1024 * 1024)
    resp = _upload(client, too_big, "big.png")

    assert resp.status_code == 302
    assert _stored_image(db_path, user_id) is None
    assert os.listdir(uploads) == []
    page = client.get("/profile", follow_redirects=True).get_data(as_text=True)
    assert "Image must be 2 MB or smaller." in page


def test_request_over_content_limit_redirects_with_flash(client, db_path, user_id, uploads):
    _login(client, user_id)
    huge = PNG_BYTES + b"\x00" * (app_module.MAX_CONTENT_LENGTH + 1024)
    resp = _upload(client, huge, "huge.png")

    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")
    assert _stored_image(db_path, user_id) is None
    page = client.get("/profile", follow_redirects=True).get_data(as_text=True)
    assert "Image must be 2 MB or smaller." in page


def test_guest_upload_redirects_to_login(client, db_path, user_id, uploads):
    resp = _upload(client, PNG_BYTES, "photo.png")

    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")
    assert _stored_image(db_path, user_id) is None
    assert os.listdir(uploads) == []


def test_replacing_picture_deletes_old_file(client, db_path, user_id, uploads):
    _login(client, user_id)
    _upload(client, PNG_BYTES, "first.png")
    first = _stored_image(db_path, user_id)
    assert (uploads / first).exists()

    _upload(client, JPEG_BYTES, "second.jpg")
    second = _stored_image(db_path, user_id)

    assert second != first
    assert not (uploads / first).exists()
    assert (uploads / second).exists()
    assert os.listdir(uploads) == [second]


def test_failed_db_update_removes_new_file(client, db_path, user_id, uploads, monkeypatch):
    _login(client, user_id)

    def boom(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(app_module, "update_profile_image", boom)
    with pytest.raises(sqlite3.OperationalError):
        _upload(client, PNG_BYTES, "photo.png")

    assert os.listdir(uploads) == []
    assert _stored_image(db_path, user_id) is None


def test_image_rendered_after_fresh_login(client, db_path, user_id, uploads):
    _login(client, user_id)
    _upload(client, WEBP_BYTES, "photo.webp")
    stored = _stored_image(db_path, user_id)

    fresh = client.application.test_client()
    resp = fresh.post("/login", data={"email": "avatar@example.com", "password": PASSWORD})
    assert resp.status_code == 302
    html = fresh.get("/profile").get_data(as_text=True)

    assert 'class="profile-avatar profile-avatar--img"' in html
    assert f'src="/static/uploads/{stored}"' in html
    assert 'id="avatar-form"' in html
    assert 'enctype="multipart/form-data"' in html


def test_no_image_keeps_initials_markup(client, db_path, user_id, uploads):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)

    assert '<div class="profile-avatar" aria-hidden="true">DU</div>' in html
    assert "profile-avatar--img" not in html
    assert 'id="avatar-form"' in html


def test_profile_page_has_no_password_text_with_image(client, db_path, user_id, uploads):
    _login(client, user_id)
    _upload(client, PNG_BYTES, "photo.png")
    html = client.get("/profile").get_data(as_text=True)

    assert "password" not in html.lower()


def test_migration_adds_column_to_existing_db(tmp_path):
    path = str(tmp_path / "old.db")
    raw = sqlite3.connect(path)
    raw.execute(
        "CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, "
        "email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, "
        "created_at TEXT DEFAULT (datetime('now')))"
    )
    raw.execute(
        "INSERT INTO users (name, email, password_hash) VALUES ('Old', 'old@example.com', 'h')"
    )
    raw.commit()
    raw.close()

    init_db(path)
    init_db(path)  # second run must not fail

    conn = get_db(path)
    try:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
        row = conn.execute("SELECT name, profile_image FROM users").fetchone()
    finally:
        conn.close()
    assert "profile_image" in cols
    assert row["name"] == "Old"
    assert row["profile_image"] is None


def test_get_user_by_id_returns_profile_image_not_hash(db_path, user_id):
    update_profile_image(user_id, "1-abc.png", db_path)
    user = get_user_by_id(user_id, db_path)

    assert user["profile_image"] == "1-abc.png"
    assert "password_hash" not in user.keys()


def test_update_profile_image_sets_and_clears(db_path, user_id):
    update_profile_image(user_id, "1-" + "a" * 32 + ".jpg", db_path)
    assert get_user_by_id(user_id, db_path)["profile_image"] == "1-" + "a" * 32 + ".jpg"

    update_profile_image(user_id, None, db_path)
    assert get_user_by_id(user_id, db_path)["profile_image"] is None
