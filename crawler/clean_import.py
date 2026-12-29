"""清洗爬取到的豆瓣数据并导入 PostgreSQL。

用法:
    python crawler/clean_import.py              # 清洗 -> crawler/data/works_clean.json，并导入数据库
    python crawler/clean_import.py --clean-only # 只清洗，不连数据库
    python crawler/clean_import.py --input xxx.json --output yyy.json

清洗规则:
    - 去除 HTML 标签与 Unicode 方向控制符，压缩空白
    - 标题必填，年份范围 1888-2100，评分人数/评分转为数值
    - 按 douban_id 去重；同 (标题, 年份) 仅保留第一条
    - 类型去重并截断到 32 字符（与 tags.name 定义一致）
"""

import argparse
import json
import os
import re
import sys
import time

_INVISIBLE = dict.fromkeys(
    map(ord, "​‌‍‎‏‪‫‬‭‮﻿"),
    None,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)


def strip_html(text):
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", str(text))
    text = re.sub(r"<[^>]+>", "", text)
    return text


def normalize_text(text, max_len=None):
    if text is None:
        return None
    text = strip_html(text)
    text = text.translate(_INVISIBLE)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text).strip()
    if max_len and len(text) > max_len:
        text = text[:max_len].rstrip()
    return text or None


def clean_item(item, index, summary_map=None):
    summary_map = summary_map or {}
    title = normalize_text(item.get("title"), 200)
    if not title:
        return None, "标题为空"

    year = item.get("year")
    try:
        year = int(year) if year is not None else None
    except (TypeError, ValueError):
        year = None
    if year is not None and not (1888 <= year <= 2100):
        year = None

    directors = [normalize_text(d, 50) for d in (item.get("directors") or [])]
    director = " / ".join([d for d in directors if d]) or None
    if director:
        director = director[:100]

    genres, seen = [], set()
    for g in item.get("genres") or []:
        g = normalize_text(g, 32)
        if g and g not in seen:
            seen.add(g)
            genres.append(g)
    if not genres:
        return None, "无类型标签"

    def to_number(value, default=None, cast=float):
        try:
            return cast(value)
        except (TypeError, ValueError):
            return default

    cover = item.get("cover_url")
    if not (isinstance(cover, str) and cover.startswith(("http://", "https://"))):
        cover = None

    summary = normalize_text(item.get("summary"), 1200)
    if not summary:
        summary = normalize_text(summary_map.get(title), 1200)
    if not summary:
        parts = [f"《{title}》"]
        if year:
            parts.append(f"（{year}）")
        if director:
            parts.append(f"由{director}执导")
        parts.append(f"，是一部{'、'.join(genres)}类型的影片。")
        summary = "".join(parts)

    return {
        "douban_id": str(item.get("douban_id") or index),
        "title": title,
        "year": year,
        "director": director,
        "summary": summary,
        "genres": genres,
        "cover_url": cover,
        "region": normalize_text(item.get("region"), 50),
        "duration": normalize_text(item.get("duration"), 50),
        "actors": [a for a in (normalize_text(x, 50) for x in
                                (item.get("actors") or [])) if a][:10],
        "douban_rate": to_number(item.get("douban_rate"), None, float),
        "douban_rating_count": to_number(item.get("douban_rating_count"), 0, int),
        "short_comment": normalize_text(item.get("short_comment"), 200),
        "url": item.get("url"),
    }, None


def clean(raw, summary_map=None):
    items = raw.get("items", []) if isinstance(raw, dict) else raw
    cleaned, seen_ids, seen_title_year = [], set(), set()
    skipped = []
    duplicates = 0
    for idx, item in enumerate(items):
        row, err = clean_item(item, idx, summary_map)
        if err:
            skipped.append({"title": (item or {}).get("title"), "reason": err})
            continue
        if row["douban_id"] in seen_ids:
            duplicates += 1
            continue
        key = (row["title"].lower(), row["year"])
        if key in seen_title_year:
            duplicates += 1
            continue
        seen_ids.add(row["douban_id"])
        seen_title_year.add(key)
        cleaned.append(row)

    cleaned.sort(key=lambda x: (x["year"] or 0, x["title"]), reverse=True)
    return {
        "source": raw.get("source", "douban.com") if isinstance(raw, dict) else "douban.com",
        "crawled_at": raw.get("crawled_at") if isinstance(raw, dict) else None,
        "cleaned_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(cleaned),
        "duplicates_removed": duplicates,
        "skipped": skipped,
        "items": cleaned,
    }


def import_to_db(items, schema=None):
    import db

    conn = db.connect(schema=schema)
    inserted = updated = 0
    try:
        with conn.cursor() as cur:
            for item in items:
                cur.execute("""
                    INSERT INTO works (douban_id, title, year, director, summary, cover_url)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (douban_id) DO UPDATE
                       SET title = EXCLUDED.title,
                           year = EXCLUDED.year,
                           director = EXCLUDED.director,
                           summary = EXCLUDED.summary,
                           cover_url = EXCLUDED.cover_url
                    RETURNING work_id, (xmax = 0) AS inserted
                """, (item["douban_id"], item["title"], item["year"],
                      item["director"], item["summary"], item["cover_url"]))
                work_id, was_inserted = cur.fetchone()
                inserted += 1 if was_inserted else 0
                updated += 0 if was_inserted else 1

                for genre in item["genres"]:
                    cur.execute("""
                        INSERT INTO tags (name) VALUES (%s)
                        ON CONFLICT (name) DO NOTHING
                    """, (genre,))
                    cur.execute("SELECT tag_id FROM tags WHERE name = %s", (genre,))
                    tag_id = cur.fetchone()[0]
                    cur.execute("""
                        INSERT INTO work_tags (work_id, tag_id) VALUES (%s, %s)
                        ON CONFLICT DO NOTHING
                    """, (work_id, tag_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return inserted, updated


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="清洗并导入豆瓣示例数据")
    parser.add_argument("--input", default=os.path.join(BASE_DIR, "crawler", "raw",
                                                        "douban_movies_raw.json"))
    parser.add_argument("--output", default=os.path.join(BASE_DIR, "crawler", "data",
                                                         "works_clean.json"))
    parser.add_argument("--clean-only", action="store_true")
    parser.add_argument("--schema", default=None)
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"找不到原始数据: {args.input}\n请先运行 python crawler/crawl_douban.py",
              file=sys.stderr)
        sys.exit(1)

    with open(args.input, encoding="utf-8") as fh:
        raw = json.load(fh)

    summary_path = os.path.join(BASE_DIR, "crawler", "data", "summaries.json")
    summaries = {}
    if os.path.exists(summary_path):
        with open(summary_path, encoding="utf-8") as fh:
            summaries = json.load(fh)

    result = clean(raw, summaries)

    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    print(f"清洗完成：{result['count']} 条有效数据，去除重复 {result['duplicates_removed']} 条，"
          f"跳过 {len(result['skipped'])} 条 -> {args.output}")

    if args.clean_only:
        return
    inserted, updated = import_to_db(result["items"], schema=args.schema)
    print(f"导入完成：新增 {inserted} 部，更新 {updated} 部")


if __name__ == "__main__":
    main()
