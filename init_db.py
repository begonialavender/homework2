"""初始化数据库：创建 schema、执行 schema.sql。

用法:
    python init_db.py                 # 建表（幂等）
    python init_db.py --reset         # 先删除该 schema 再重建（清空数据）
    python init_db.py --schema foo    # 指定 schema
"""

import argparse
import os
import sys

import psycopg2

import db


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="初始化“新豆瓣”数据库")
    parser.add_argument("--schema", default=db.get_schema(),
                        help="目标 schema（默认取环境变量 DB_SCHEMA 或 ecnu10245501486）")
    parser.add_argument("--reset", action="store_true",
                        help="删除本项目的表/视图/函数后重建（不影响 schema 中的其他对象）")
    args = parser.parse_args()
    schema = db.validate_schema(args.schema)

    conn = psycopg2.connect(**db.db_config())
    conn.autocommit = True
    cur = conn.cursor()
    try:
        cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
        cur.execute(f'SET search_path TO "{schema}", public')
        if args.reset:
            print(f"删除 schema {schema} 中的项目对象 ...")
            cur.execute("DROP VIEW IF EXISTS v_works CASCADE")
            cur.execute("""
                DROP TABLE IF EXISTS collection_items, collections, follows,
                    review_likes, work_marks, reviews, work_stats,
                    work_tags, tags, works, users CASCADE
            """)
            for fn in ("trg_works_init_stats", "refresh_work_stats",
                       "apply_rating_delta", "trg_reviews_refresh_stats",
                       "trg_likes_count", "trg_reviews_updated_at"):
                cur.execute(f"DROP FUNCTION IF EXISTS {fn} CASCADE")

        schema_file = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "schema.sql")
        with open(schema_file, encoding="utf-8") as fh:
            sql = fh.read()
        cur.execute(sql)
        cur.execute("""
            SELECT table_name FROM information_schema.tables
             WHERE table_schema = %s ORDER BY table_name
        """, (schema,))
        tables = [row[0] for row in cur.fetchall()]
        print(f"初始化完成，schema={schema}，共 {len(tables)} 张表/视图：")
        print("  " + ", ".join(tables))
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
