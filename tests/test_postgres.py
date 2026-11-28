import pytest
from sqlalchemy import create_engine, text

pytestmark = pytest.mark.postgres


def test_embedded_postgres_answers(pg_url):
    engine = create_engine(pg_url)
    with engine.connect() as connection:
        version = connection.scalar(text("SHOW server_version_num"))
    engine.dispose()

    assert int(version) >= 160000


def test_skip_locked_hands_each_row_to_one_claimer(pg_url):
    engine = create_engine(pg_url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE jobs (id int PRIMARY KEY)"))
        connection.execute(text("INSERT INTO jobs VALUES (1), (2)"))
    claim = text("SELECT id FROM jobs ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED")

    with engine.connect() as first, engine.connect() as second:
        first.begin()
        second.begin()
        first_id = first.scalar(claim)
        second_id = second.scalar(claim)
        first.rollback()
        second.rollback()
    engine.dispose()

    assert (first_id, second_id) == (1, 2)
