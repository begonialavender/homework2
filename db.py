"""数据库连接配置与辅助函数。"""

import os
import re

import psycopg2
from psycopg2.extras import RealDictCursor

_SCHEMA_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def db_config():
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", "5432")),
        "dbname": os.getenv("DB_NAME", "postgres"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", "123456"),
    }


def get_schema():
    schema = os.getenv("DB_SCHEMA", "ecnu10245501486")
    return validate_schema(schema)


def validate_schema(schema):
    if not _SCHEMA_RE.match(schema or ""):
        raise ValueError(f"非法 schema 名称: {schema!r}")
    return schema


def connect(schema=None, autocommit=False):
    schema = validate_schema(schema) if schema else get_schema()
    conn = psycopg2.connect(
        **db_config(),
        options=f"-c search_path={schema},public",
    )
    conn.autocommit = autocommit
    return conn


def cursor(conn):
    return conn.cursor(cursor_factory=RealDictCursor)
