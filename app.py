"""“新豆瓣”后端服务：Flask + PostgreSQL。

启动:
    python app.py
默认 http://127.0.0.1:5000
"""

import os
import re
from datetime import date, datetime, timedelta
from decimal import Decimal

import psycopg2
from flask import Flask, g, jsonify, request, send_from_directory, session
from psycopg2 import errors as pg_errors
from psycopg2.extras import RealDictCursor
from werkzeug.security import check_password_hash, generate_password_hash

import db

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key-for-course-project")
app.permanent_session_lifetime = timedelta(days=7)
app.json.ensure_ascii = False

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")
MARK_STATUS = ("想看", "在看", "看过")


# ---------------------------------------------------------------- 基础工具
def serialize(value):
    if isinstance(value, list):
        return [serialize(v) for v in value]
    if isinstance(value, dict):
        return {k: serialize(v) for k, v in value.items()}
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def get_conn():
    if "conn" not in g:
        g.conn = db.connect()
    return g.conn


@app.teardown_appcontext
def close_conn(_exc):
    conn = g.pop("conn", None)
    if conn is not None:
        conn.close()


def fetch_all(sql, params=()):
    with get_conn().cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def fetch_one(sql, params=()):
    with get_conn().cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def execute(sql, params=(), returning=False):
    conn = get_conn()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        row = cur.fetchone() if returning else None
    conn.commit()
    return row


def api_error(message, status=400):
    return jsonify({"error": message}), status


def login_required(fn):
    from functools import wraps

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return api_error("请先登录", 401)
        return fn(*args, **kwargs)

    return wrapper


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    row = fetch_one(
        "SELECT user_id, username, nickname, created_at FROM users WHERE user_id = %s",
        (uid,),
    )
    if row is None:
        session.clear()
    return row


def get_json():
    return request.get_json(silent=True) or {}


# ---------------------------------------------------------------- 认证
@app.post("/api/register")
def register():
    data = get_json()
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    nickname = str(data.get("nickname") or "").strip() or username

    if not USERNAME_RE.match(username):
        return api_error("用户名须为 3-32 位字母、数字或下划线")
    if not 6 <= len(password) <= 64:
        return api_error("密码长度须为 6-64 位")
    if not 1 <= len(nickname) <= 32:
        return api_error("昵称长度须为 1-32 个字符")

    try:
        row = execute(
            """INSERT INTO users (username, password_hash, nickname)
               VALUES (%s, %s, %s)
               RETURNING user_id, username, nickname, created_at""",
            (username, generate_password_hash(password), nickname),
            returning=True,
        )
    except pg_errors.UniqueViolation:
        get_conn().rollback()
        return api_error("用户名已存在", 409)

    session.clear()
    session["user_id"] = row["user_id"]
    session.permanent = True
    return jsonify(serialize(row)), 201


@app.post("/api/login")
def login():
    data = get_json()
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    row = fetch_one(
        "SELECT user_id, username, nickname, password_hash, created_at "
        "FROM users WHERE username = %s",
        (username,),
    )
    if row is None or not check_password_hash(row["password_hash"], password):
        return api_error("用户名或密码错误", 401)
    session.clear()
    session["user_id"] = row["user_id"]
    session.permanent = True
    row.pop("password_hash")
    return jsonify(serialize(row))


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/me")
def me():
    user = current_user()
    if user is None:
        return jsonify({"user": None})
    counts = fetch_one(
        """SELECT
             (SELECT count(*) FROM reviews      WHERE user_id = %(uid)s) AS review_count,
             (SELECT count(*) FROM work_marks   WHERE user_id = %(uid)s) AS mark_count,
             (SELECT count(*) FROM collections  WHERE user_id = %(uid)s) AS collection_count,
             (SELECT count(*) FROM follows WHERE followee_id = %(uid)s) AS follower_count,
             (SELECT count(*) FROM follows WHERE follower_id = %(uid)s) AS following_count
        """,
        {"uid": user["user_id"]},
    )
    return jsonify(serialize({**user, **counts}))


# ---------------------------------------------------------------- 作品浏览
SORTS = {
    "new": "w.created_at DESC, w.work_id DESC",
    "rating": "s.avg_rating DESC, s.rating_count DESC, w.work_id DESC",
    "popular": "s.rating_count DESC, s.avg_rating DESC, w.work_id DESC",
    "year": "w.year DESC NULLS LAST, w.work_id DESC",
}


@app.get("/api/works")
def list_works():
    q = (request.args.get("q") or "").strip()[:50] or None
    tag = (request.args.get("tag") or "").strip()[:32] or None
    sort = request.args.get("sort", "rating")
    order = SORTS.get(sort, SORTS["rating"])
    try:
        page = max(1, int(request.args.get("page", 1)))
        size = min(50, max(1, int(request.args.get("size", 20))))
    except ValueError:
        page, size = 1, 20

    where, params = ["1 = 1"], []
    if q:
        where.append("w.title ILIKE %s")
        params.append(f"%{q}%")
    if tag:
        where.append(
            """EXISTS (SELECT 1 FROM work_tags wt2
                         JOIN tags t2 ON t2.tag_id = wt2.tag_id
                        WHERE wt2.work_id = w.work_id AND t2.name = %s)"""
        )
        params.append(tag)
    clause = " AND ".join(where)

    total = fetch_one(f"SELECT count(*) AS n FROM works w WHERE {clause}",
                      tuple(params))["n"]
    rows = fetch_all(
        f"""SELECT w.work_id, w.title, w.year, w.director, w.cover_url,
                   s.avg_rating, s.rating_count,
                   COALESCE((SELECT array_agg(t.name ORDER BY t.name)
                               FROM work_tags wt JOIN tags t ON t.tag_id = wt.tag_id
                              WHERE wt.work_id = w.work_id), ARRAY[]::varchar[]) AS tags
              FROM works w
              JOIN work_stats s ON s.work_id = w.work_id
             WHERE {clause}
             ORDER BY {order}
             LIMIT %s OFFSET %s""",
        tuple(params) + (size, (page - 1) * size),
    )
    return jsonify(serialize({"total": total, "page": page, "size": size,
                              "items": rows}))


@app.get("/api/tags")
def list_tags():
    rows = fetch_all(
        """SELECT t.tag_id, t.name, count(wt.work_id) AS work_count
             FROM tags t LEFT JOIN work_tags wt ON wt.tag_id = t.tag_id
            GROUP BY t.tag_id, t.name
            ORDER BY work_count DESC, t.name"""
    )
    return jsonify(serialize(rows))


@app.get("/api/works/<int:work_id>")
def work_detail(work_id):
    work = fetch_one("SELECT * FROM v_works WHERE work_id = %s", (work_id,))
    if work is None:
        return api_error("作品不存在", 404)

    tags = fetch_all(
        """SELECT t.name FROM work_tags wt JOIN tags t ON t.tag_id = wt.tag_id
            WHERE wt.work_id = %s ORDER BY t.name""",
        (work_id,),
    )
    uid = session.get("user_id")
    reviews = fetch_all(
        """SELECT r.review_id, r.rating, r.content, r.like_count,
                  r.created_at, r.updated_at,
                  u.user_id, u.username, u.nickname,
                  EXISTS (SELECT 1 FROM review_likes rl
                           WHERE rl.review_id = r.review_id AND rl.user_id = %s) AS liked_by_me
             FROM reviews r JOIN users u ON u.user_id = r.user_id
            WHERE r.work_id = %s
            ORDER BY r.like_count DESC, r.created_at DESC""",
        (uid, work_id),
    )
    my_mark = my_review = None
    if uid:
        my_mark = fetch_one(
            "SELECT status, updated_at FROM work_marks WHERE user_id = %s AND work_id = %s",
            (uid, work_id),
        )
        my_review = fetch_one(
            "SELECT review_id, rating, content, created_at, updated_at "
            "FROM reviews WHERE user_id = %s AND work_id = %s",
            (uid, work_id),
        )
    return jsonify(serialize({
        **work, "tags": [t["name"] for t in tags], "reviews": reviews,
        "my_mark": my_mark, "my_review": my_review,
    }))


@app.get("/api/rankings")
def rankings():
    try:
        limit = min(50, max(1, int(request.args.get("limit", 10))))
        min_count = max(0, int(request.args.get("min_count", 1)))
    except ValueError:
        limit, min_count = 10, 1
    rows = fetch_all(
        """SELECT work_id, title, year, director, cover_url,
                  avg_rating, rating_count
             FROM v_works
            WHERE rating_count >= %s
            ORDER BY avg_rating DESC, rating_count DESC, work_id
            LIMIT %s""",
        (min_count, limit),
    )
    return jsonify(serialize(rows))


# ---------------------------------------------------------------- 标记 / 评分
@app.put("/api/works/<int:work_id>/mark")
@login_required
def set_mark(work_id):
    status = str(get_json().get("status") or "").strip()
    if status not in MARK_STATUS:
        return api_error("状态只能是：想看 / 在看 / 看过")
    if fetch_one("SELECT 1 FROM works WHERE work_id = %s", (work_id,)) is None:
        return api_error("作品不存在", 404)
    row = execute(
        """INSERT INTO work_marks (user_id, work_id, status)
           VALUES (%s, %s, %s)
           ON CONFLICT (user_id, work_id)
           DO UPDATE SET status = EXCLUDED.status, updated_at = now()
           RETURNING user_id, work_id, status, updated_at""",
        (session["user_id"], work_id, status), returning=True,
    )
    return jsonify(serialize(row))


@app.delete("/api/works/<int:work_id>/mark")
@login_required
def delete_mark(work_id):
    execute("DELETE FROM work_marks WHERE user_id = %s AND work_id = %s",
            (session["user_id"], work_id))
    return jsonify({"ok": True})


def validate_rating_content(data):
    try:
        rating = int(data.get("rating"))
    except (TypeError, ValueError):
        return None, None, "评分必须为 1-5 的整数"
    if rating not in (1, 2, 3, 4, 5):
        return None, None, "评分必须为 1-5 的整数"
    content = data.get("content")
    if content is not None:
        content = str(content).strip()
        if len(content) > 500:
            return None, None, "短评不能超过 500 字"
        content = content or None
    return rating, content, None


@app.post("/api/works/<int:work_id>/reviews")
@login_required
def create_review(work_id):
    rating, content, err = validate_rating_content(get_json())
    if err:
        return api_error(err)
    if fetch_one("SELECT 1 FROM works WHERE work_id = %s", (work_id,)) is None:
        return api_error("作品不存在", 404)
    try:
        row = execute(
            """INSERT INTO reviews (user_id, work_id, rating, content)
               VALUES (%s, %s, %s, %s)
               RETURNING review_id, user_id, work_id, rating, content,
                         like_count, created_at, updated_at""",
            (session["user_id"], work_id, rating, content), returning=True,
        )
    except pg_errors.UniqueViolation:
        get_conn().rollback()
        return api_error("同一作品只能评分一次，可修改已有评分", 409)
    return jsonify(serialize(row)), 201


@app.put("/api/reviews/<int:review_id>")
@login_required
def update_review(review_id):
    data = get_json()
    old = fetch_one(
        "SELECT review_id, user_id, rating, content FROM reviews WHERE review_id = %s",
        (review_id,),
    )
    if old is None:
        return api_error("短评不存在", 404)
    if old["user_id"] != session["user_id"]:
        return api_error("只能修改自己的短评", 403)

    merged = {"rating": data.get("rating", old["rating"]),
              "content": data.get("content", old["content"])}
    rating, content, err = validate_rating_content(merged)
    if err:
        return api_error(err)
    row = execute(
        """UPDATE reviews SET rating = %s, content = %s
            WHERE review_id = %s AND user_id = %s
            RETURNING review_id, rating, content, like_count, created_at, updated_at""",
        (rating, content, review_id, session["user_id"]), returning=True,
    )
    return jsonify(serialize(row))


@app.delete("/api/reviews/<int:review_id>")
@login_required
def delete_review(review_id):
    row = fetch_one("SELECT user_id FROM reviews WHERE review_id = %s", (review_id,))
    if row is None:
        return api_error("短评不存在", 404)
    if row["user_id"] != session["user_id"]:
        return api_error("只能删除自己的短评", 403)
    execute("DELETE FROM reviews WHERE review_id = %s", (review_id,))
    return jsonify({"ok": True})


# ---------------------------------------------------------------- 点赞
@app.post("/api/reviews/<int:review_id>/like")
@login_required
def like_review(review_id):
    if fetch_one("SELECT 1 FROM reviews WHERE review_id = %s", (review_id,)) is None:
        return api_error("短评不存在", 404)
    try:
        execute("INSERT INTO review_likes (user_id, review_id) VALUES (%s, %s)",
                (session["user_id"], review_id))
    except pg_errors.UniqueViolation:
        get_conn().rollback()
        return api_error("已经点过赞了", 409)
    row = fetch_one("SELECT like_count FROM reviews WHERE review_id = %s", (review_id,))
    return jsonify({"liked": True, "like_count": row["like_count"]})


@app.delete("/api/reviews/<int:review_id>/like")
@login_required
def unlike_review(review_id):
    execute("DELETE FROM review_likes WHERE user_id = %s AND review_id = %s",
            (session["user_id"], review_id))
    row = fetch_one("SELECT like_count FROM reviews WHERE review_id = %s", (review_id,))
    return jsonify({"liked": False, "like_count": row["like_count"] if row else 0})


# ---------------------------------------------------------------- 片单
@app.get("/api/collections")
def list_collections():
    user_id = request.args.get("user_id", type=int)
    rows = fetch_all(
        """SELECT c.collection_id, c.title, c.description, c.created_at,
                  c.user_id, u.nickname,
                  (SELECT count(*) FROM collection_items ci
                    WHERE ci.collection_id = c.collection_id) AS item_count
             FROM collections c JOIN users u ON u.user_id = c.user_id
            WHERE (%s::int IS NULL OR c.user_id = %s::int)
            ORDER BY c.created_at DESC""",
        (user_id, user_id),
    )
    return jsonify(serialize(rows))


@app.post("/api/collections")
@login_required
def create_collection():
    data = get_json()
    title = str(data.get("title") or "").strip()
    description = str(data.get("description") or "").strip() or None
    if not 1 <= len(title) <= 100:
        return api_error("片单名称须为 1-100 个字符")
    if description and len(description) > 1000:
        return api_error("片单简介不能超过 1000 字")
    row = execute(
        """INSERT INTO collections (user_id, title, description)
           VALUES (%s, %s, %s)
           RETURNING collection_id, user_id, title, description, created_at""",
        (session["user_id"], title, description), returning=True,
    )
    return jsonify(serialize(row)), 201


@app.get("/api/collections/<int:collection_id>")
def collection_detail(collection_id):
    coll = fetch_one(
        """SELECT c.*, u.nickname FROM collections c
             JOIN users u ON u.user_id = c.user_id
            WHERE c.collection_id = %s""",
        (collection_id,),
    )
    if coll is None:
        return api_error("片单不存在", 404)
    items = fetch_all(
        """SELECT ci.work_id, ci.note, ci.added_at,
                  w.title, w.year, w.director, w.cover_url,
                  s.avg_rating, s.rating_count
             FROM collection_items ci
             JOIN works w ON w.work_id = ci.work_id
             JOIN work_stats s ON s.work_id = ci.work_id
            WHERE ci.collection_id = %s
            ORDER BY ci.added_at DESC""",
        (collection_id,),
    )
    return jsonify(serialize({**coll, "items": items}))


@app.delete("/api/collections/<int:collection_id>")
@login_required
def delete_collection(collection_id):
    coll = fetch_one("SELECT user_id FROM collections WHERE collection_id = %s",
                     (collection_id,))
    if coll is None:
        return api_error("片单不存在", 404)
    if coll["user_id"] != session["user_id"]:
        return api_error("只能删除自己的片单", 403)
    execute("DELETE FROM collections WHERE collection_id = %s", (collection_id,))
    return jsonify({"ok": True})


def own_collection_or_error(collection_id):
    coll = fetch_one("SELECT user_id FROM collections WHERE collection_id = %s",
                     (collection_id,))
    if coll is None:
        return None, api_error("片单不存在", 404)
    if coll["user_id"] != session["user_id"]:
        return None, api_error("只能修改自己的片单", 403)
    return coll, None


@app.post("/api/collections/<int:collection_id>/items")
@login_required
def add_collection_item(collection_id):
    _coll, err = own_collection_or_error(collection_id)
    if err:
        return err
    data = get_json()
    work_id = data.get("work_id")
    note = str(data.get("note") or "").strip() or None
    if note and len(note) > 200:
        return api_error("推荐语不能超过 200 字")
    if fetch_one("SELECT 1 FROM works WHERE work_id = %s", (work_id,)) is None:
        return api_error("作品不存在", 404)
    row = execute(
        """INSERT INTO collection_items (collection_id, work_id, note)
           VALUES (%s, %s, %s)
           ON CONFLICT (collection_id, work_id)
           DO UPDATE SET note = EXCLUDED.note
           RETURNING collection_id, work_id, note, added_at""",
        (collection_id, work_id, note), returning=True,
    )
    return jsonify(serialize(row)), 201


@app.delete("/api/collections/<int:collection_id>/items/<int:work_id>")
@login_required
def remove_collection_item(collection_id, work_id):
    _coll, err = own_collection_or_error(collection_id)
    if err:
        return err
    execute("DELETE FROM collection_items WHERE collection_id = %s AND work_id = %s",
            (collection_id, work_id))
    return jsonify({"ok": True})


# ---------------------------------------------------------------- 用户与关注
@app.get("/api/users/<int:user_id>")
def user_profile(user_id):
    viewer = session.get("user_id")
    user = fetch_one(
        """SELECT u.user_id, u.username, u.nickname, u.created_at,
                  (SELECT count(*) FROM reviews     WHERE user_id = u.user_id) AS review_count,
                  (SELECT count(*) FROM work_marks  WHERE user_id = u.user_id) AS mark_count,
                  (SELECT count(*) FROM collections WHERE user_id = u.user_id) AS collection_count,
                  (SELECT count(*) FROM follows WHERE followee_id = u.user_id) AS follower_count,
                  (SELECT count(*) FROM follows WHERE follower_id = u.user_id) AS following_count,
                  EXISTS (SELECT 1 FROM follows
                           WHERE follower_id = %s AND followee_id = u.user_id) AS is_following
             FROM users u WHERE u.user_id = %s""",
        (viewer, user_id),
    )
    if user is None:
        return api_error("用户不存在", 404)
    marks = fetch_all(
        """SELECT m.status, m.updated_at, w.work_id, w.title, w.year, w.cover_url
             FROM work_marks m JOIN works w ON w.work_id = m.work_id
            WHERE m.user_id = %s ORDER BY m.updated_at DESC LIMIT 50""",
        (user_id,),
    )
    reviews = fetch_all(
        """SELECT r.review_id, r.rating, r.content, r.like_count, r.created_at,
                  w.work_id, w.title, w.year
             FROM reviews r JOIN works w ON w.work_id = r.work_id
            WHERE r.user_id = %s ORDER BY r.created_at DESC LIMIT 50""",
        (user_id,),
    )
    collections = fetch_all(
        """SELECT collection_id, title, description, created_at
             FROM collections WHERE user_id = %s ORDER BY created_at DESC""",
        (user_id,),
    )
    return jsonify(serialize({**user, "marks": marks, "reviews": reviews,
                              "collections": collections}))


@app.post("/api/users/<int:user_id>/follow")
@login_required
def follow_user(user_id):
    if user_id == session["user_id"]:
        return api_error("不能关注自己")
    if fetch_one("SELECT 1 FROM users WHERE user_id = %s", (user_id,)) is None:
        return api_error("用户不存在", 404)
    try:
        execute("INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)",
                (session["user_id"], user_id))
    except pg_errors.UniqueViolation:
        get_conn().rollback()
        return api_error("已经关注该用户了", 409)
    return jsonify({"following": True})


@app.delete("/api/users/<int:user_id>/follow")
@login_required
def unfollow_user(user_id):
    execute("DELETE FROM follows WHERE follower_id = %s AND followee_id = %s",
            (session["user_id"], user_id))
    return jsonify({"following": False})


@app.get("/api/users/<int:user_id>/followers")
def followers(user_id):
    rows = fetch_all(
        """SELECT u.user_id, u.username, u.nickname, f.created_at
             FROM follows f JOIN users u ON u.user_id = f.follower_id
            WHERE f.followee_id = %s ORDER BY f.created_at DESC""",
        (user_id,),
    )
    return jsonify(serialize(rows))


@app.get("/api/users/<int:user_id>/following")
def following(user_id):
    rows = fetch_all(
        """SELECT u.user_id, u.username, u.nickname, f.created_at
             FROM follows f JOIN users u ON u.user_id = f.followee_id
            WHERE f.follower_id = %s ORDER BY f.created_at DESC""",
        (user_id,),
    )
    return jsonify(serialize(rows))


@app.get("/api/feed")
@login_required
def feed():
    try:
        limit = min(50, max(1, int(request.args.get("limit", 30))))
    except ValueError:
        limit = 30
    uid = session["user_id"]
    rows = fetch_all(
        """SELECT r.review_id, r.rating, r.content, r.like_count, r.created_at,
                  u.user_id, u.nickname, w.work_id, w.title, w.cover_url,
                  (r.user_id = %s) AS is_self
             FROM reviews r
             JOIN users u ON u.user_id = r.user_id
             JOIN works w ON w.work_id = r.work_id
            WHERE r.user_id = %s
               OR EXISTS (SELECT 1 FROM follows f
                           WHERE f.follower_id = %s AND f.followee_id = r.user_id)
            ORDER BY r.created_at DESC LIMIT %s""",
        (uid, uid, uid, limit),
    )
    return jsonify(serialize(rows))


# ---------------------------------------------------------------- 页面与健康检查
@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/health")
def health():
    fetch_one("SELECT 1 AS ok")
    return jsonify({"ok": True, "schema": db.get_schema()})


@app.errorhandler(404)
def not_found(_err):
    if request.path.startswith("/api/"):
        return api_error("接口不存在", 404)
    return send_from_directory(app.static_folder, "index.html")


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=os.getenv("FLASK_DEBUG") == "1")
