"""数据库约束与触发器测试（直接通过 psycopg2 验证 PostgreSQL 层保证）。"""

import psycopg2
import pytest
from psycopg2 import errors

from conftest import make_user, make_work


def add_review(conn, user_id, work_id, rating=5, content=None):
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO reviews (user_id, work_id, rating, content)
               VALUES (%s, %s, %s, %s) RETURNING review_id""",
            (user_id, work_id, rating, content),
        )
        review_id = cur.fetchone()[0]
    conn.commit()
    return review_id


def stats(conn, work_id):
    with conn.cursor() as cur:
        cur.execute(
            """SELECT rating_count, rating_sum, avg_rating,
                      star1, star2, star3, star4, star5
                 FROM work_stats WHERE work_id = %s""",
            (work_id,),
        )
        row = cur.fetchone()
    keys = ["count", "sum", "avg", "s1", "s2", "s3", "s4", "s5"]
    return dict(zip(keys, row))


def test_unique_username(conn):
    make_user(conn, "alice")
    with pytest.raises(errors.UniqueViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES ('alice', 'x', 'another')")
    conn.rollback()


def test_duplicate_rating_rejected(conn):
    uid = make_user(conn)
    wid = make_work(conn)
    add_review(conn, uid, wid, 5)
    with pytest.raises(errors.UniqueViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO reviews (user_id, work_id, rating) VALUES (%s, %s, 4)",
                (uid, wid))
    conn.rollback()


@pytest.mark.parametrize("rating", [0, 6, -1])
def test_rating_range_rejected(conn, rating):
    uid = make_user(conn)
    wid = make_work(conn)
    with pytest.raises(errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO reviews (user_id, work_id, rating) VALUES (%s, %s, %s)",
                (uid, wid, rating))
    conn.rollback()


def test_review_content_length_limit(conn):
    uid = make_user(conn)
    wid = make_work(conn)
    with pytest.raises(errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO reviews (user_id, work_id, rating, content) "
                "VALUES (%s, %s, 5, %s)", (uid, wid, "长" * 501))
    conn.rollback()


def test_invalid_mark_status_rejected(conn):
    uid = make_user(conn)
    wid = make_work(conn)
    with pytest.raises(errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO work_marks (user_id, work_id, status) "
                "VALUES (%s, %s, '看过一半')", (uid, wid))
    conn.rollback()


def test_duplicate_like_rejected(conn):
    uid1 = make_user(conn, "alice")
    uid2 = make_user(conn, "bob")
    wid = make_work(conn)
    rid = add_review(conn, uid1, wid)
    with conn.cursor() as cur:
        cur.execute("INSERT INTO review_likes (user_id, review_id) VALUES (%s, %s)",
                    (uid2, rid))
    conn.commit()
    with pytest.raises(errors.UniqueViolation):
        with conn.cursor() as cur:
            cur.execute("INSERT INTO review_likes (user_id, review_id) VALUES (%s, %s)",
                        (uid2, rid))
    conn.rollback()


def test_follow_constraints(conn):
    alice = make_user(conn, "alice")
    bob = make_user(conn, "bob")
    with conn.cursor() as cur:
        cur.execute("INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)",
                    (alice, bob))
    conn.commit()

    with pytest.raises(errors.UniqueViolation):
        with conn.cursor() as cur:
            cur.execute("INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)",
                        (alice, bob))
    conn.rollback()

    with pytest.raises(errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute("INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)",
                        (alice, alice))
    conn.rollback()


def test_work_stats_trigger_sync(conn):
    uid1 = make_user(conn, "alice")
    uid2 = make_user(conn, "bob")
    wid = make_work(conn)

    # 新作品初始化统计行
    assert stats(conn, wid)["count"] == 0

    rid = add_review(conn, uid1, wid, 5)
    add_review(conn, uid2, wid, 3)
    s = stats(conn, wid)
    assert (s["count"], s["sum"], float(s["avg"])) == (2, 8, 4.0)
    assert (s["s3"], s["s5"]) == (1, 1)

    # 修改评分
    with conn.cursor() as cur:
        cur.execute("UPDATE reviews SET rating = 4 WHERE review_id = %s", (rid,))
    conn.commit()
    s = stats(conn, wid)
    assert (s["count"], s["sum"], float(s["avg"])) == (2, 7, 3.5)
    assert (s["s3"], s["s4"], s["s5"]) == (1, 1, 0)

    # 删除评分
    with conn.cursor() as cur:
        cur.execute("DELETE FROM reviews WHERE review_id = %s", (rid,))
    conn.commit()
    s = stats(conn, wid)
    assert (s["count"], s["sum"], float(s["avg"])) == (1, 3, 3.0)
    assert (s["s3"], s["s4"]) == (1, 0)

    # 用户级联删除后统计归零
    with conn.cursor() as cur:
        cur.execute("DELETE FROM users WHERE user_id = %s", (uid2,))
    conn.commit()
    assert stats(conn, wid)["count"] == 0


def test_like_count_trigger(conn):
    uid1 = make_user(conn, "alice")
    uid2 = make_user(conn, "bob")
    wid = make_work(conn)
    rid = add_review(conn, uid1, wid)

    with conn.cursor() as cur:
        cur.execute("INSERT INTO review_likes (user_id, review_id) VALUES (%s, %s)",
                    (uid2, rid))
        cur.execute("SELECT like_count FROM reviews WHERE review_id = %s", (rid,))
        assert cur.fetchone()[0] == 1
    conn.commit()

    with conn.cursor() as cur:
        cur.execute("DELETE FROM review_likes WHERE review_id = %s", (rid,))
        cur.execute("SELECT like_count FROM reviews WHERE review_id = %s", (rid,))
        assert cur.fetchone()[0] == 0
    conn.commit()


def test_stats_check_constraint(conn):
    wid = make_work(conn)
    with pytest.raises(errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute("UPDATE work_stats SET star5 = 99 WHERE work_id = %s", (wid,))
    conn.rollback()


def test_work_tags_unique(conn):
    wid = make_work(conn, tags=("科幻",))
    with conn.cursor() as cur:
        cur.execute("SELECT tag_id FROM tags WHERE name = '科幻'")
        tag_id = cur.fetchone()[0]
    with pytest.raises(errors.UniqueViolation):
        with conn.cursor() as cur:
            cur.execute("INSERT INTO work_tags (work_id, tag_id) VALUES (%s, %s)",
                        (wid, tag_id))
    conn.rollback()


def test_indexes_created(conn):
    expected = {
        "idx_works_title_trgm", "idx_works_year", "idx_work_stats_rank",
        "idx_reviews_work", "idx_reviews_user", "idx_work_marks_work",
        "idx_review_likes_review", "idx_follows_followee",
        "idx_collections_user", "idx_collection_items_work",
    }
    with conn.cursor() as cur:
        cur.execute("""SELECT indexname FROM pg_indexes
                        WHERE schemaname = current_schema()""")
        names = {row[0] for row in cur.fetchall()}
    assert expected <= names
