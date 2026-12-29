import os
import sys

import psycopg2
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import db  # noqa: E402

ALL_TABLES = [
    "collection_items", "collections", "follows", "review_likes",
    "work_marks", "reviews", "work_stats", "work_tags", "tags",
    "works", "users",
]


@pytest.fixture(scope="session")
def schema_name():
    name = f"cdms_test_{os.getpid()}"
    os.environ["DB_SCHEMA"] = name

    conn = psycopg2.connect(**db.db_config())
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')
    cur.execute(f'CREATE SCHEMA "{name}"')
    with open(os.path.join(ROOT, "schema.sql"), encoding="utf-8") as fh:
        sql = fh.read()
    cur.execute(f'SET search_path TO "{name}", public')
    cur.execute(sql)
    cur.close()
    conn.close()

    yield name

    conn = psycopg2.connect(**db.db_config())
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')
    conn.close()


@pytest.fixture(autouse=True)
def clean_tables(schema_name):
    conn = db.connect(schema=schema_name)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE {', '.join(ALL_TABLES)} RESTART IDENTITY CASCADE")
    conn.close()
    yield


@pytest.fixture
def conn(schema_name):
    connection = db.connect(schema=schema_name)
    yield connection
    connection.close()


@pytest.fixture
def client(schema_name):
    import app as app_module

    app_module.app.config.update(TESTING=True)
    with app_module.app.test_client() as test_client:
        yield test_client


@pytest.fixture
def client_factory(schema_name):
    import app as app_module

    app_module.app.config.update(TESTING=True)
    created = []

    def factory():
        c = app_module.app.test_client()
        created.append(c)
        return c

    yield factory
    for c in created:
        c.__exit__(None, None, None)


def make_user(conn, username="alice", nickname=None, password_hash="x"):
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO users (username, password_hash, nickname)
               VALUES (%s, %s, %s) RETURNING user_id""",
            (username, password_hash, nickname or username),
        )
        user_id = cur.fetchone()[0]
    conn.commit()
    return user_id


def make_work(conn, title="测试电影", year=2020, director="测试导演",
              summary="简介", tags=()):
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO works (title, year, director, summary)
               VALUES (%s, %s, %s, %s) RETURNING work_id""",
            (title, year, director, summary),
        )
        work_id = cur.fetchone()[0]
        for tag in tags:
            cur.execute("INSERT INTO tags (name) VALUES (%s) ON CONFLICT DO NOTHING",
                        (tag,))
            cur.execute("SELECT tag_id FROM tags WHERE name = %s", (tag,))
            cur.execute(
                "INSERT INTO work_tags (work_id, tag_id) VALUES (%s, %s) "
                "ON CONFLICT DO NOTHING",
                (work_id, cur.fetchone()[0]),
            )
    conn.commit()
    return work_id


def register(client, username, password="secret123", nickname=None):
    return client.post("/api/register", json={
        "username": username, "password": password,
        "nickname": nickname or username,
    })
