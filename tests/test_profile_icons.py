import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

from database.db import create_user, get_db

PASSWORD = "demo1234"
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"

CATEGORIES = {
    "Food": "food",
    "Transport": "transport",
    "Bills": "bills",
    "Health": "health",
    "Entertainment": "entertainment",
    "Shopping": "shopping",
    "Other": "other",
}


@pytest.fixture
def user_id(db_path):
    return create_user("Icon User", "icons@example.com", PASSWORD, db_path)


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


@pytest.fixture
def seeded_client(client, db_path, user_id):
    for name in CATEGORIES:
        _add_expense(db_path, user_id, 10, name, "2026-12-01", f"{name} item")
    _login(client, user_id)
    return client


@pytest.fixture
def macro_env():
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)
    return env


def _render_macro(env, arg):
    tpl = env.from_string(
        '{% from "partials/category_icon.html" import category_icon %}'
        "{{ category_icon(arg) }}"
    )
    return tpl.render(arg=arg)


@pytest.mark.parametrize("name, slug", list(CATEGORIES.items()))
def test_breakdown_row_has_icon_for_each_category(seeded_client, name, slug):
    html = seeded_client.get("/profile").get_data(as_text=True)
    pattern = (
        rf'<span class="profile-category-name"><span class="cat-icon cat-icon--{slug}">'
        rf"<svg[^>]*>.*?</svg></span><span>{name}</span></span>"
    )
    assert re.search(pattern, html, re.S) is not None


@pytest.mark.parametrize("name, slug", list(CATEGORIES.items()))
def test_transactions_badge_has_icon_for_each_category(seeded_client, name, slug):
    html = seeded_client.get("/profile").get_data(as_text=True)
    pattern = (
        rf'<span class="profile-badge"><span class="cat-icon cat-icon--{slug}">'
        rf"<svg[^>]*>.*?</svg></span>{name}</span>"
    )
    assert re.search(pattern, html, re.S) is not None


def test_unknown_category_renders_default_icon(client, db_path, user_id):
    _add_expense(db_path, user_id, 50, "Gadgets", "2026-12-02", "Phone case")
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert "cat-icon--default" in html
    assert re.search(
        r'<span class="cat-icon cat-icon--default"><svg[^>]*>.*?</svg></span>'
        r"<span>Gadgets</span>",
        html,
        re.S,
    )
    assert "Gadgets" in html
    assert "Phone case" in html


def test_profile_keeps_category_text_and_amounts(seeded_client):
    html = seeded_client.get("/profile").get_data(as_text=True)
    for name in CATEGORIES:
        assert f"<span>{name}</span>" in html
        assert f">{name}</span>" in html
    assert "₹70.00" in html
    assert "14%" in html
    assert "₹10.00" in html


def test_icon_markup_contains_svg_and_no_inline_style(seeded_client):
    html = seeded_client.get("/profile").get_data(as_text=True)
    assert "<svg" in html
    assert 'class="cat-icon' in html
    icon_tags = re.findall(r'<span class="cat-icon[^"]*"[^>]*>', html)
    assert icon_tags
    assert all("style=" not in tag for tag in icon_tags)


def test_macro_outputs_svg_for_known_category(macro_env):
    out = _render_macro(macro_env, "Transport")
    assert out.startswith('<span class="cat-icon cat-icon--transport">')
    assert "<svg" in out
    assert 'aria-hidden="true"' in out
    assert 'viewBox="0 0 24 24"' in out


@pytest.mark.parametrize("value", ["  FOOD  ", "food", "Food"])
def test_macro_normalises_case_and_whitespace(macro_env, value):
    assert "cat-icon--food" in _render_macro(macro_env, value)


@pytest.mark.parametrize("value", ["", None, "Gadgets", "   "])
def test_macro_falls_back_to_default(macro_env, value):
    out = _render_macro(macro_env, value)
    assert "cat-icon--default" in out
    assert "<svg" in out
