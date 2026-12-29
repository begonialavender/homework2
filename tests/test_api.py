"""API 功能测试：认证、浏览检索、评分、点赞、片单、关注动态、榜单。"""

from conftest import make_work, register


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.get_json()["ok"] is True


def test_register_login_logout(client):
    resp = register(client, "alice", nickname="爱丽丝")
    assert resp.status_code == 201
    assert resp.get_json()["nickname"] == "爱丽丝"

    assert register(client, "alice").status_code == 409
    assert register(client, "ab").status_code == 400
    assert register(client, "bob", password="123").status_code == 400

    client.post("/api/logout")
    assert client.post("/api/login", json={
        "username": "alice", "password": "wrongpass"}).status_code == 401
    assert client.post("/api/login", json={
        "username": "alice", "password": "secret123"}).status_code == 200
    me = client.get("/api/me").get_json()
    assert me["username"] == "alice"
    assert me["review_count"] == 0

    client.post("/api/logout")
    assert client.get("/api/me").get_json()["user"] is None


def test_required_login(client):
    assert client.get("/api/feed").status_code == 401
    assert client.post("/api/works/1/reviews", json={"rating": 5}).status_code == 401
    assert client.put("/api/works/1/mark", json={"status": "想看"}).status_code == 401
    assert client.post("/api/collections", json={"title": "x"}).status_code == 401


def test_work_search_and_tag_filter(client, conn):
    make_work(conn, "星际穿越", 2014, "诺兰", tags=("科幻", "冒险"))
    make_work(conn, "盗梦空间", 2010, "诺兰", tags=("科幻", "悬疑"))
    make_work(conn, "霸王别姬", 1993, "陈凯歌", tags=("剧情", "爱情"))

    data = client.get("/api/works?q=诺兰").get_json()
    assert data["total"] == 0  # 搜索针对作品名称，不搜导演

    data = client.get("/api/works?q=星际").get_json()
    assert data["total"] == 1
    assert data["items"][0]["title"] == "星际穿越"
    assert set(data["items"][0]["tags"]) == {"科幻", "冒险"}

    data = client.get("/api/works?tag=科幻").get_json()
    assert data["total"] == 2

    tags = client.get("/api/tags").get_json()
    assert {t["name"] for t in tags} >= {"科幻", "悬疑", "剧情"}

    invalid = client.get("/api/works/99999")
    assert invalid.status_code == 404


def test_review_flow_and_statistics(client_factory, conn):
    work_id = make_work(conn, "测试电影", tags=("剧情",))
    alice = client_factory()
    bob = client_factory()
    register(alice, "alice", nickname="Alice")
    register(bob, "bob", nickname="Bob")

    # 状态标记
    assert alice.put(f"/api/works/{work_id}/mark",
                     json={"status": "想看"}).status_code == 200
    detail = alice.get(f"/api/works/{work_id}").get_json()
    assert detail["my_mark"]["status"] == "想看"
    assert alice.put(f"/api/works/{work_id}/mark",
                     json={"status": "抛弃"}).status_code == 400

    # 新增评分：统计触发器
    resp = alice.post(f"/api/works/{work_id}/reviews",
                      json={"rating": 5, "content": "非常好看"})
    assert resp.status_code == 201
    detail = alice.get(f"/api/works/{work_id}").get_json()
    assert detail["rating_count"] == 1
    assert detail["avg_rating"] == 5.0
    assert detail["star5"] == 1
    assert detail["reviews"][0]["liked_by_me"] is False

    # 重复打分被唯一约束拦截
    assert alice.post(f"/api/works/{work_id}/reviews",
                      json={"rating": 4}).status_code == 409

    # 修改评分后统计更新
    review_id = detail["reviews"][0]["review_id"]
    assert alice.put(f"/api/reviews/{review_id}",
                     json={"rating": 3}).status_code == 200
    detail = alice.get(f"/api/works/{work_id}").get_json()
    assert detail["avg_rating"] == 3.0
    assert detail["star3"] == 1
    assert detail["star5"] == 0

    # 第二个用户评分，平均分与分布
    assert bob.post(f"/api/works/{work_id}/reviews",
                    json={"rating": 4, "content": "还不错"}).status_code == 201
    detail = alice.get(f"/api/works/{work_id}").get_json()
    assert detail["rating_count"] == 2
    assert detail["avg_rating"] == 3.5
    assert detail["star3"] == 1 and detail["star4"] == 1

    # 点赞与取消点赞
    resp = bob.post(f"/api/reviews/{review_id}/like")
    assert resp.status_code == 200 and resp.get_json()["like_count"] == 1
    assert bob.post(f"/api/reviews/{review_id}/like").status_code == 409
    resp = bob.delete(f"/api/reviews/{review_id}/like")
    assert resp.get_json()["like_count"] == 0

    # 权限：不能改/删他人短评
    assert bob.put(f"/api/reviews/{review_id}", json={"rating": 2}).status_code == 403
    assert bob.delete(f"/api/reviews/{review_id}").status_code == 403

    # 非法分值
    carol = client_factory()
    register(carol, "carol")
    assert carol.post(f"/api/works/{work_id}/reviews",
                      json={"rating": 6}).status_code == 400
    assert carol.post(f"/api/works/{work_id}/reviews",
                      json={"rating": "五"}).status_code == 400

    # 删除后统计回退
    assert alice.delete(f"/api/reviews/{review_id}").status_code == 200
    detail = alice.get(f"/api/works/{work_id}").get_json()
    assert detail["rating_count"] == 1
    assert detail["avg_rating"] == 4.0


def test_collections(client_factory, conn):
    work_id = make_work(conn)
    alice = client_factory()
    bob = client_factory()
    register(alice, "alice")
    register(bob, "bob")

    resp = alice.post("/api/collections",
                      json={"title": "周末片单", "description": "慢慢看"})
    assert resp.status_code == 201
    cid = resp.get_json()["collection_id"]

    assert alice.post(f"/api/collections/{cid}/items",
                      json={"work_id": work_id, "note": "值得二刷"}).status_code == 201
    detail = alice.get(f"/api/collections/{cid}").get_json()
    assert detail["title"] == "周末片单"
    assert len(detail["items"]) == 1
    assert detail["items"][0]["note"] == "值得二刷"

    # 非本人不可修改
    assert bob.post(f"/api/collections/{cid}/items",
                    json={"work_id": work_id}).status_code == 403
    assert bob.delete(f"/api/collections/{cid}").status_code == 403

    listed = alice.get("/api/collections").get_json()
    assert listed[0]["item_count"] == 1

    assert alice.delete(f"/api/collections/{cid}/items/{work_id}").status_code == 200
    assert alice.get(f"/api/collections/{cid}").get_json()["items"] == []
    assert alice.delete(f"/api/collections/{cid}").status_code == 200
    assert alice.get(f"/api/collections/{cid}").status_code == 404


def test_follow_and_feed(client_factory, conn):
    work_id = make_work(conn, "动态测试")
    alice = client_factory()
    bob = client_factory()
    alice_id = register(alice, "alice").get_json()["user_id"]
    bob_id = register(bob, "bob").get_json()["user_id"]

    assert bob.post(f"/api/works/{work_id}/reviews",
                    json={"rating": 4, "content": "Bob 的短评"}).status_code == 201

    assert alice.post(f"/api/users/{bob_id}/follow").status_code == 200
    assert alice.post(f"/api/users/{bob_id}/follow").status_code == 409
    assert alice.post(f"/api/users/{alice_id}/follow").status_code == 400
    assert alice.post("/api/users/99999/follow").status_code == 404

    feed = alice.get("/api/feed").get_json()
    assert len(feed) == 1
    assert feed[0]["content"] == "Bob 的短评"
    assert feed[0]["is_self"] is False

    followers = bob.get(f"/api/users/{bob_id}/followers").get_json()
    assert [u["username"] for u in followers] == ["alice"]
    following = alice.get(f"/api/users/{alice_id}/following").get_json()
    assert [u["username"] for u in following] == ["bob"]

    profile = alice.get(f"/api/users/{bob_id}").get_json()
    assert profile["is_following"] is True
    assert profile["review_count"] == 1

    assert alice.delete(f"/api/users/{bob_id}/follow").status_code == 200
    assert alice.get("/api/feed").get_json() == []


def test_rankings(client_factory, conn):
    low = make_work(conn, "低分片")
    high = make_work(conn, "高分片")
    alice = client_factory()
    bob = client_factory()
    register(alice, "alice")
    register(bob, "bob")
    alice.post(f"/api/works/{low}/reviews", json={"rating": 2})
    bob.post(f"/api/works/{high}/reviews", json={"rating": 5})

    rows = client_factory().get("/api/rankings?limit=10").get_json()
    assert [r["title"] for r in rows] == ["高分片", "低分片"]
    assert rows[0]["avg_rating"] == 5.0

    empty = make_work(conn, "无人评分")
    rows = client_factory().get("/api/rankings").get_json()
    assert all(r["work_id"] != empty for r in rows)
