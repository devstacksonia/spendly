import pytest

import database.db as db_module
from app import app as flask_app
from database.db import get_db, init_db


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test.db")
    init_db(path)
    return path


@pytest.fixture
def conn(db_path):
    connection = get_db(db_path)
    yield connection
    connection.close()


@pytest.fixture
def client(db_path, monkeypatch):
    # Point the app at the temp database; get_db() reads DB_PATH at call time.
    monkeypatch.setattr(db_module, "DB_PATH", db_path)
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as test_client:
        yield test_client
