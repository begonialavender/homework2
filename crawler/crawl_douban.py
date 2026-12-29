"""从豆瓣公开接口抓取少量电影元数据（仅用于课程示例数据）。

用法:
    python crawler/crawl_douban.py --limit 30

输出:
    crawler/raw/douban_movies_raw.json

说明:
    - 列表接口: /j/search_subjects、/j/new_search_subjects（公开排行榜）
    - 详情接口: /j/subject_abstract（公开作品摘要，含年份/导演/类型/短评）
    - 请求间隔 2 秒以上，失败重试 3 次；不携带登录态，不抓取用户隐私数据
"""

import argparse
import json
import os
import random
import re
import sys
import time
import urllib.parse
import urllib.request

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
]

SEARCH_URL = "https://movie.douban.com/j/search_subjects"
NEW_SEARCH_URL = "https://movie.douban.com/j/new_search_subjects"
ABSTRACT_URL = "https://movie.douban.com/j/subject_abstract"

LIST_SOURCES = [
    (SEARCH_URL, {"type": "movie", "tag": "豆瓣高分", "sort": "rank",
                  "page_limit": 20, "page_start": 0}),
    (SEARCH_URL, {"type": "movie", "tag": "热门", "sort": "recommend",
                  "page_limit": 20, "page_start": 0}),
    (SEARCH_URL, {"type": "movie", "tag": "经典", "sort": "rank",
                  "page_limit": 20, "page_start": 0}),
    (NEW_SEARCH_URL, {"sort": "S", "range": "8,10", "tags": "", "start": 0}),
]


def fetch_json(url, params=None, retries=3, sleep=2.0):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers={
            "User-Agent": random.choice(USER_AGENTS),
            "Referer": "https://movie.douban.com/",
            "Accept": "application/json, text/plain, */*",
        })
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = resp.read().decode("utf-8", "ignore")
            return json.loads(body)
        except Exception as exc:  # noqa: BLE001 - 网络异常统一重试
            print(f"  [warn] {type(exc).__name__}: {exc} (attempt {attempt}/{retries})",
                  file=sys.stderr)
            if attempt < retries:
                time.sleep(sleep * attempt)
    return None


def clean_title(raw_title):
    """去掉豆瓣标题里的年份与方向控制符。"""
    title = re.sub(r"[​-‏‪-‮﻿]", "", raw_title or "")
    title = re.sub(r"\s*\(\d{4}\)\s*$", "", title.strip())
    return re.sub(r"\s+", " ", title).strip()


def collect_subjects(limit):
    """从公开排行榜收集作品，按 ID 去重，保留列表页封面。"""
    subjects, seen = [], set()
    for url, params in LIST_SOURCES:
        if len(subjects) >= limit:
            break
        data = fetch_json(url, params)
        time.sleep(2.0)
        if not data:
            continue
        if "subjects" in data:
            rows = data["subjects"]
        else:
            rows = data.get("data", [])
        for row in rows:
            sid = str(row.get("id") or "").strip()
            if not sid or sid in seen:
                continue
            seen.add(sid)
            subjects.append({
                "id": sid,
                "list_title": row.get("title"),
                "cover_url": row.get("cover") or row.get("cover_url") or "",
                "list_rate": row.get("rate"),
            })
            if len(subjects) >= limit:
                break
    return subjects


def fetch_detail(sid):
    data = fetch_json(ABSTRACT_URL, {"subject_id": sid})
    time.sleep(2.0)
    subject = (data or {}).get("subject") or {}
    if not subject or subject.get("subtype") not in (None, "Movie"):
        return None

    def names(key):
        result = []
        for item in subject.get(key, []):
            if isinstance(item, dict):
                value = item.get("name")
            else:
                value = item
            if value:
                result.append(str(value).strip())
        return result

    short_comment = (subject.get("short_comment") or {}).get("content") or ""
    return {
        "douban_id": str(subject.get("id") or sid),
        "title": clean_title(subject.get("title")),
        "year": subject.get("release_year"),
        "directors": names("directors"),
        "actors": names("actors"),
        "genres": subject.get("types") or [],
        "region": subject.get("region") or "",
        "duration": subject.get("duration") or "",
        "douban_rate": subject.get("rate"),
        "douban_star": subject.get("star"),
        "short_comment": short_comment,
        "summary": "",
        "cover_url": "",
        "url": subject.get("url") or f"https://movie.douban.com/subject/{sid}/",
    }


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="抓取豆瓣电影公开元数据")
    parser.add_argument("--limit", type=int, default=30, help="作品数量上限")
    parser.add_argument("--output", default=None, help="输出文件路径")
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_path = args.output or os.path.join(root, "crawler", "raw",
                                           "douban_movies_raw.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    print(f"收集作品（上限 {args.limit}）...", flush=True)
    subjects = collect_subjects(args.limit)
    print(f"共 {len(subjects)} 部，开始抓取摘要...", flush=True)

    results, failed = [], []
    for idx, meta in enumerate(subjects, 1):
        sid = meta["id"]
        print(f"[{idx}/{len(subjects)}] {meta.get('list_title') or sid}", flush=True)
        detail = fetch_detail(sid)
        if detail and detail["title"]:
            detail["cover_url"] = meta.get("cover_url") or ""
            results.append(detail)
        else:
            failed.append(sid)
        time.sleep(1.5 + random.random())

    payload = {
        "source": "douban.com",
        "crawled_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(results),
        "failed": failed,
        "items": results,
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print(f"完成：成功 {len(results)} 部，失败 {len(failed)} 部 -> {out_path}")


if __name__ == "__main__":
    main()
