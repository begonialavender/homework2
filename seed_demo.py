"""生成演示用户、评分、短评、点赞、关注与片单（可重复执行）。

用法:
    python seed_demo.py

依赖: 已执行 init_db.py 和 crawler/clean_import.py，数据库中有作品数据。
"""

import argparse
import json
import os
import random
import sys
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

import db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "crawler", "data", "works_clean.json")
DEMO_PASSWORD = "demo123456"

DEMO_USERS = [
    ("demo_zhou", "影迷小周"),
    ("demo_you", "光影阿柚"),
    ("demo_midnight", "午夜放映员"),
    ("demo_film", "胶片旅人"),
    ("demo_screen", "屏幕考古学家"),
    ("demo_city", "城市观影团"),
    ("demo_excerpt", "豆瓣短评摘录"),
]

FOLLOWS = [
    ("demo_zhou", "demo_you"), ("demo_zhou", "demo_midnight"),
    ("demo_zhou", "demo_film"), ("demo_zhou", "demo_screen"),
    ("demo_you", "demo_zhou"), ("demo_you", "demo_city"),
    ("demo_midnight", "demo_zhou"), ("demo_midnight", "demo_you"),
    ("demo_film", "demo_zhou"), ("demo_film", "demo_screen"),
    ("demo_screen", "demo_midnight"), ("demo_screen", "demo_city"),
    ("demo_city", "demo_you"), ("demo_city", "demo_film"),
]

TEMPLATES = {
    "high": [
        "镜头与配乐都很克制，情绪却一直悬着，后劲很大。",
        "叙事节奏干净利落，人物动机立得住，值得二刷。",
        "在大银幕上看完，散场后很久没说话，五星。",
        "细节埋得很深，第二遍才发现前面的伏笔，编剧功力在线。",
        "表演自然到不像在演，几个长镜头尤其惊艳。",
        "把一个并不新鲜的主题拍出了新的层次，推荐。",
        "视听语言成熟，情绪落点准确，是今年少有的惊喜。",
        "故事讲得诚恳，不煽情也不回避，看完心里发沉。",
    ],
    "mid": [
        "优点和缺点都很明显，整体及格，可以一看。",
        "前半段节奏偏慢，后半段才渐入佳境，三星半。",
        "设定有趣，落地一般，属于看完不会后悔的类型。",
        "演员在线，剧本拖了后腿，中规中矩。",
        "有想法，但表达得不够完整，留白太多。",
    ],
    "low": [
        "服化道还行，故事逻辑经不起推敲，比较失望。",
        "剪辑零碎，情绪始终没建立起来，没能看完。",
        "预告片比正片好看，角色动机太牵强。",
        "两星给美术，其他部分比较勉强。",
    ],
}

COLLECTIONS = [
    ("demo_zhou", "周末一口气看完", "适合窝在沙发里连刷的类型片清单。"),
    ("demo_you", "视觉系必看", "摄影、美术和色彩都值得单独拉片。"),
    ("demo_midnight", "深夜片单", "零点以后看更有味道，慎选恐怖片。"),
    ("demo_film", "华语电影补完计划", "按年份慢慢补，欢迎留言交换片单。"),
]

COLLECTION_NOTES = [
    "看完久久不能平静，排进我的年度前三。",
    "适合周末一个人安静地看。",
    "类型片的教科书，值得反复拉片。",
    "情绪浓度很高，备好纸巾。",
    "画面和声音都值得大银幕。",
    "节奏稍慢，但余味很长。",
]


def clamp_rating(value):
    return max(1, min(5, int(value)))


def normalize_comment(text):
    if not text:
        return None
    text = " ".join(str(text).split())
    if 8 <= len(text) <= 160:
        return text
    return None


def load_clean_items(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return data.get("items", data)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="生成演示数据")
    parser.add_argument("--data", default=DATA_FILE)
    parser.add_argument("--schema", default=None)
    parser.add_argument("--seed", type=int, default=20241211)
    args = parser.parse_args()

    if not os.path.exists(args.data):
        print(f"找不到清洗数据 {args.data}，请先运行 crawler/clean_import.py",
              file=sys.stderr)
        sys.exit(1)

    items = load_clean_items(args.data)
    conn = db.connect(schema=args.schema)
    rng = random.Random(args.seed)
    now = datetime.now()

    with conn.cursor() as cur:
        # 清理旧演示账号（级联删除其评分/点赞/关注/片单，统计触发器自动回滚）
        usernames = [u[0] for u in DEMO_USERS]
        cur.execute("DELETE FROM users WHERE username = ANY(%s)", (usernames,))

        # 1. 演示用户
        user_ids = {}
        pwd_hash = generate_password_hash(DEMO_PASSWORD)
        for username, nickname in DEMO_USERS:
            cur.execute(
                """INSERT INTO users (username, password_hash, nickname)
                   VALUES (%s, %s, %s) RETURNING user_id""",
                (username, pwd_hash, nickname),
            )
            user_ids[username] = cur.fetchone()[0]

        # 2. 作品 ID 映射
        cur.execute("SELECT douban_id, work_id FROM works WHERE douban_id IS NOT NULL")
        work_by_douban = dict(cur.fetchall())
        works = []
        for item in items:
            wid = work_by_douban.get(item.get("douban_id"))
            if wid:
                works.append((wid, item))

        if not works:
            conn.rollback()
            print("数据库中没有作品，请先运行爬虫清洗导入脚本", file=sys.stderr)
            sys.exit(1)

        # 3. 评分与短评：约 8% 的作品保持无评分，便于展示榜单过滤逻辑
        regular_ids = [user_ids[u] for u, _ in DEMO_USERS if u != "demo_excerpt"]
        excerpt_id = user_ids["demo_excerpt"]
        all_reviews = []          # (review_id, work_id, user_id, created_at)
        for wid, item in works:
            if rng.random() < 0.08:
                continue
            douban_rate = item.get("douban_rate") or 7.0
            base = clamp_rating(round(float(douban_rate) / 2))
            reviewers = rng.sample(regular_ids, rng.randint(2, 4))
            for uid in reviewers:
                rating = clamp_rating(
                    round(float(douban_rate) / 2 + rng.gauss(0, 0.65)))
                if rating >= 4:
                    content = rng.choice(TEMPLATES["high"])
                elif rating == 3:
                    content = rng.choice(TEMPLATES["mid"])
                else:
                    content = rng.choice(TEMPLATES["low"])
                created = now - timedelta(days=rng.randint(0, 45),
                                          minutes=rng.randint(0, 1440))
                cur.execute(
                    """INSERT INTO reviews (user_id, work_id, rating, content,
                                            created_at, updated_at)
                       VALUES (%s, %s, %s, %s, %s, %s)
                       ON CONFLICT (user_id, work_id) DO NOTHING
                       RETURNING review_id""",
                    (uid, wid, rating, content, created, created),
                )
                row = cur.fetchone()
                if row:
                    all_reviews.append((row[0], wid, uid, created))

            # 豆瓣公开短评单独摘录到专门账号，注明来源，避免与普通演示用户混淆
            source_comment = normalize_comment(item.get("short_comment"))
            if source_comment:
                created = now - timedelta(days=rng.randint(1, 50),
                                          minutes=rng.randint(0, 1440))
                cur.execute(
                    """INSERT INTO reviews (user_id, work_id, rating, content,
                                            created_at, updated_at)
                       VALUES (%s, %s, %s, %s, %s, %s)
                       ON CONFLICT (user_id, work_id) DO NOTHING
                       RETURNING review_id""",
                    (excerpt_id, wid, base, source_comment, created, created),
                )
                row = cur.fetchone()
                if row:
                    all_reviews.append((row[0], wid, excerpt_id, created))

        # 4. 观看状态
        statuses = ["看过"] * 5 + ["想看"] * 3 + ["在看"] * 2
        for uid in regular_ids:
            for wid, _item in works:
                if rng.random() < 0.6:
                    cur.execute(
                        """INSERT INTO work_marks (user_id, work_id, status, updated_at)
                           VALUES (%s, %s, %s, %s)
                           ON CONFLICT DO NOTHING""",
                        (uid, wid, rng.choice(statuses),
                         now - timedelta(days=rng.randint(0, 40))),
                    )

        # 5. 关注
        for follower, followee in FOLLOWS:
            cur.execute(
                """INSERT INTO follows (follower_id, followee_id, created_at)
                   VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
                (user_ids[follower], user_ids[followee],
                 now - timedelta(days=rng.randint(1, 60))),
            )

        # 6. 点赞（不给自己点赞；摘录账号只作为被点赞对象）
        for review_id, _wid, author_id, created in all_reviews:
            others = [u for u in regular_ids if u != author_id]
            for liker in rng.sample(others, rng.randint(0, min(3, len(others)))):
                cur.execute(
                    """INSERT INTO review_likes (user_id, review_id, created_at)
                       VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
                    (liker, review_id, created + timedelta(hours=rng.randint(1, 48))),
                )

        # 7. 片单
        work_ids = [wid for wid, _ in works]
        for username, title, desc in COLLECTIONS:
            uid = user_ids[username]
            cur.execute(
                """INSERT INTO collections (user_id, title, description, created_at)
                   VALUES (%s, %s, %s, %s) RETURNING collection_id""",
                (uid, title, desc, now - timedelta(days=rng.randint(1, 60))),
            )
            cid = cur.fetchone()[0]
            for wid in rng.sample(work_ids, rng.randint(4, min(7, len(work_ids)))):
                cur.execute(
                    """INSERT INTO collection_items (collection_id, work_id, note)
                       VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
                    (cid, wid, rng.choice(COLLECTION_NOTES)),
                )

    conn.commit()
    conn.close()
    print(f"演示数据完成：{len(DEMO_USERS)} 个用户，注册了 {len(all_reviews)} 条评分短评，"
          f"账号密码均为 {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
