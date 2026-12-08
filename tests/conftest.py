import pytest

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
