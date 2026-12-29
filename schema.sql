-- =====================================================================
--  “新豆瓣”影音评分与兴趣社区系统 —— PostgreSQL 建表脚本
--  执行方式：python init_db.py（推荐，可指定 schema）
--  对象将创建在当前 search_path 指向的 schema 中
-- =====================================================================

-- 作品名称模糊检索依赖 pg_trgm（三元组索引），安装到 public 便于不同 schema 复用
CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public;

-- ---------------------------------------------------------------------
-- 1. 用户
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id       SERIAL PRIMARY KEY,
    username      VARCHAR(32)  NOT NULL,
    password_hash TEXT         NOT NULL,
    nickname      VARCHAR(32)  NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_users_username UNIQUE (username),
    CONSTRAINT ck_users_username_format
        CHECK (username ~ '^[A-Za-z0-9_]{3,32}$')
);

COMMENT ON TABLE  users IS '用户账号';
COMMENT ON COLUMN users.password_hash IS 'werkzeug pbkdf2 哈希，绝不存明文';

-- ---------------------------------------------------------------------
-- 2. 作品（本项目聚焦电影，可扩展为图书）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS works (
    work_id    SERIAL PRIMARY KEY,
    douban_id  VARCHAR(20),
    title      VARCHAR(200) NOT NULL,
    year       SMALLINT,
    director   VARCHAR(100),
    summary    TEXT,
    cover_url  TEXT,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_works_douban_id UNIQUE (douban_id),
    CONSTRAINT ck_works_year CHECK (year IS NULL OR year BETWEEN 1888 AND 2100)
);

CREATE INDEX IF NOT EXISTS idx_works_title_trgm
    ON works USING gin (title gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_works_year ON works (year);

COMMENT ON TABLE works IS '作品基本信息；豆瓣数据入库前按 douban_id 去重';
COMMENT ON COLUMN works.douban_id IS '来源站点作品 ID，用于清洗去重，可空';

-- ---------------------------------------------------------------------
-- 3. 标签与作品-标签关联（多对多）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tags (
    tag_id SERIAL PRIMARY KEY,
    name   VARCHAR(32) NOT NULL,
    CONSTRAINT uq_tags_name UNIQUE (name)
);

CREATE TABLE IF NOT EXISTS work_tags (
    work_id INT NOT NULL REFERENCES works(work_id) ON DELETE CASCADE,
    tag_id  INT NOT NULL REFERENCES tags(tag_id)   ON DELETE CASCADE,
    PRIMARY KEY (work_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_work_tags_tag ON work_tags (tag_id);

COMMENT ON TABLE work_tags IS '作品与标签的多对多关联，联合主键天然防重复';

-- ---------------------------------------------------------------------
-- 4. 作品评分统计（冗余汇总表，由触发器与 reviews 保持同步）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS work_stats (
    work_id      INT PRIMARY KEY REFERENCES works(work_id) ON DELETE CASCADE,
    rating_count INT NOT NULL DEFAULT 0 CHECK (rating_count >= 0),
    rating_sum   INT NOT NULL DEFAULT 0 CHECK (rating_sum   >= 0),
    avg_rating   NUMERIC(3,2) NOT NULL DEFAULT 0
                 CHECK (avg_rating BETWEEN 0 AND 5),
    star1 INT NOT NULL DEFAULT 0 CHECK (star1 >= 0),
    star2 INT NOT NULL DEFAULT 0 CHECK (star2 >= 0),
    star3 INT NOT NULL DEFAULT 0 CHECK (star3 >= 0),
    star4 INT NOT NULL DEFAULT 0 CHECK (star4 >= 0),
    star5 INT NOT NULL DEFAULT 0 CHECK (star5 >= 0),
    CONSTRAINT ck_work_stats_star_sum
        CHECK (star1 + star2 + star3 + star4 + star5 = rating_count),
    CONSTRAINT ck_work_stats_rating_sum
        CHECK (rating_sum = star1*1 + star2*2 + star3*3 + star4*4 + star5*5)
);

CREATE INDEX IF NOT EXISTS idx_work_stats_rank
    ON work_stats (avg_rating DESC, rating_count DESC);

COMMENT ON TABLE work_stats IS
    '评分汇总冗余表：平均分/人数/星级分布。reviews 触发器增量维护，CHECK 约束保证自洽';

-- ---------------------------------------------------------------------
-- 5. 评分与短评（同一用户对同一作品仅一条）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reviews (
    review_id  SERIAL PRIMARY KEY,
    user_id    INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    work_id    INT NOT NULL REFERENCES works(work_id) ON DELETE CASCADE,
    rating     SMALLINT NOT NULL,
    content    TEXT,
    like_count INT NOT NULL DEFAULT 0 CHECK (like_count >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_reviews_user_work UNIQUE (user_id, work_id),
    CONSTRAINT ck_reviews_rating CHECK (rating BETWEEN 1 AND 5),
    CONSTRAINT ck_reviews_content_len
        CHECK (content IS NULL OR char_length(content) <= 500)
);

CREATE INDEX IF NOT EXISTS idx_reviews_work
    ON reviews (work_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_reviews_user
    ON reviews (user_id, created_at DESC);

COMMENT ON TABLE reviews IS
    '评分 + 短评合并为一条记录；UNIQUE(user_id, work_id) 防重复打分';

-- ---------------------------------------------------------------------
-- 6. 观看状态标记（想看 / 在看 / 看过）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS work_marks (
    user_id    INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    work_id    INT NOT NULL REFERENCES works(work_id) ON DELETE CASCADE,
    status     VARCHAR(8) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, work_id),
    CONSTRAINT ck_work_marks_status
        CHECK (status IN ('想看', '在看', '看过'))
);

CREATE INDEX IF NOT EXISTS idx_work_marks_work ON work_marks (work_id);

COMMENT ON TABLE work_marks IS '作品状态标记，与评分评价相互独立';

-- ---------------------------------------------------------------------
-- 7. 短评点赞
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS review_likes (
    user_id    INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    review_id  INT NOT NULL REFERENCES reviews(review_id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, review_id)
);
CREATE INDEX IF NOT EXISTS idx_review_likes_review ON review_likes (review_id);

COMMENT ON TABLE review_likes IS '联合主键保证同一用户对同一短评只能点赞一次';

-- ---------------------------------------------------------------------
-- 8. 关注关系
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS follows (
    follower_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    followee_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (follower_id, followee_id),
    CONSTRAINT ck_follows_not_self CHECK (follower_id <> followee_id)
);
CREATE INDEX IF NOT EXISTS idx_follows_followee ON follows (followee_id);

COMMENT ON TABLE follows IS '关注关系；主键防重复关注，CHECK 防自关注';

-- ---------------------------------------------------------------------
-- 9. 片单与片单条目
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS collections (
    collection_id SERIAL PRIMARY KEY,
    user_id       INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    title         VARCHAR(100) NOT NULL,
    description   TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_collections_user
    ON collections (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS collection_items (
    collection_id INT NOT NULL REFERENCES collections(collection_id) ON DELETE CASCADE,
    work_id       INT NOT NULL REFERENCES works(work_id) ON DELETE CASCADE,
    note          TEXT,
    added_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (collection_id, work_id),
    CONSTRAINT ck_collection_items_note_len
        CHECK (note IS NULL OR char_length(note) <= 200)
);
CREATE INDEX IF NOT EXISTS idx_collection_items_work
    ON collection_items (work_id);

COMMENT ON TABLE collections IS '用户自建片单';
COMMENT ON COLUMN collection_items.note IS '片单推荐语';

-- =====================================================================
--  触发器：冗余统计字段同步
-- =====================================================================

-- 新作品插入时初始化统计行
CREATE OR REPLACE FUNCTION trg_works_init_stats() RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO work_stats (work_id) VALUES (NEW.work_id)
    ON CONFLICT (work_id) DO NOTHING;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS works_init_stats ON works;
CREATE TRIGGER works_init_stats
    AFTER INSERT ON works
    FOR EACH ROW EXECUTE FUNCTION trg_works_init_stats();

-- 按作品全量重算统计（用于人工修复/数据核对；日常写入走增量触发器）
CREATE OR REPLACE FUNCTION refresh_work_stats(p_work_id INT) RETURNS VOID AS $$
BEGIN
    UPDATE work_stats ws
       SET rating_count = s.cnt,
           rating_sum   = s.sum_rating,
           star1        = s.s1,
           star2        = s.s2,
           star3        = s.s3,
           star4        = s.s4,
           star5        = s.s5,
           avg_rating   = CASE WHEN s.cnt = 0 THEN 0
                               ELSE ROUND(s.sum_rating::numeric / s.cnt, 2) END
      FROM (
            SELECT COUNT(*)::int                        AS cnt,
                   COALESCE(SUM(rating), 0)::int        AS sum_rating,
                   COUNT(*) FILTER (WHERE rating = 1)::int AS s1,
                   COUNT(*) FILTER (WHERE rating = 2)::int AS s2,
                   COUNT(*) FILTER (WHERE rating = 3)::int AS s3,
                   COUNT(*) FILTER (WHERE rating = 4)::int AS s4,
                   COUNT(*) FILTER (WHERE rating = 5)::int AS s5
              FROM reviews
             WHERE work_id = p_work_id
      ) s
     WHERE ws.work_id = p_work_id;
END;
$$ LANGUAGE plpgsql;

-- 评分增删改后原子更新统计
CREATE OR REPLACE FUNCTION apply_rating_delta(
    p_work_id INT, p_delta_count INT, p_delta_sum INT, p_delta_star INT
) RETURNS VOID AS $$
BEGIN
    UPDATE work_stats
       SET rating_count = rating_count + p_delta_count,
           rating_sum   = rating_sum   + p_delta_sum,
           star1 = star1 + CASE WHEN p_delta_star = 1 THEN p_delta_count ELSE 0 END,
           star2 = star2 + CASE WHEN p_delta_star = 2 THEN p_delta_count ELSE 0 END,
           star3 = star3 + CASE WHEN p_delta_star = 3 THEN p_delta_count ELSE 0 END,
           star4 = star4 + CASE WHEN p_delta_star = 4 THEN p_delta_count ELSE 0 END,
           star5 = star5 + CASE WHEN p_delta_star = 5 THEN p_delta_count ELSE 0 END,
           avg_rating = CASE WHEN rating_count + p_delta_count = 0 THEN 0
                             ELSE ROUND((rating_sum + p_delta_sum)::numeric
                                        / (rating_count + p_delta_count), 2) END
     WHERE work_id = p_work_id;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION trg_reviews_refresh_stats() RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        PERFORM apply_rating_delta(NEW.work_id, 1, NEW.rating, NEW.rating);
    ELSIF TG_OP = 'DELETE' THEN
        PERFORM apply_rating_delta(OLD.work_id, -1, -OLD.rating, OLD.rating);
    ELSE
        IF NEW.work_id = OLD.work_id AND NEW.rating = OLD.rating THEN
            RETURN NEW;
        END IF;
        PERFORM apply_rating_delta(OLD.work_id, -1, -OLD.rating, OLD.rating);
        PERFORM apply_rating_delta(NEW.work_id, 1, NEW.rating, NEW.rating);
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS reviews_refresh_stats ON reviews;
CREATE TRIGGER reviews_refresh_stats
    AFTER INSERT OR UPDATE OR DELETE ON reviews
    FOR EACH ROW EXECUTE FUNCTION trg_reviews_refresh_stats();

-- 点赞增删后同步 reviews.like_count
CREATE OR REPLACE FUNCTION trg_likes_count() RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        UPDATE reviews SET like_count = like_count + 1
         WHERE review_id = NEW.review_id;
        RETURN NEW;
    ELSE
        UPDATE reviews SET like_count = GREATEST(like_count - 1, 0)
         WHERE review_id = OLD.review_id;
        RETURN OLD;
    END IF;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS review_likes_count ON review_likes;
CREATE TRIGGER review_likes_count
    AFTER INSERT OR DELETE ON review_likes
    FOR EACH ROW EXECUTE FUNCTION trg_likes_count();

-- 仅当评分或内容变化时刷新 updated_at，点赞不影响
CREATE OR REPLACE FUNCTION trg_reviews_updated_at() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.rating IS DISTINCT FROM OLD.rating
       OR NEW.content IS DISTINCT FROM OLD.content THEN
        NEW.updated_at = now();
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS reviews_updated_at ON reviews;
CREATE TRIGGER reviews_updated_at
    BEFORE UPDATE ON reviews
    FOR EACH ROW EXECUTE FUNCTION trg_reviews_updated_at();

-- =====================================================================
--  视图：作品列表 + 统计（应用层查询复用）
-- =====================================================================
CREATE OR REPLACE VIEW v_works AS
SELECT w.work_id, w.douban_id, w.title, w.year, w.director,
       w.summary, w.cover_url,
       COALESCE(s.avg_rating, 0)   AS avg_rating,
       COALESCE(s.rating_count, 0) AS rating_count,
       COALESCE(s.star1, 0) AS star1, COALESCE(s.star2, 0) AS star2,
       COALESCE(s.star3, 0) AS star3, COALESCE(s.star4, 0) AS star4,
       COALESCE(s.star5, 0) AS star5
  FROM works w
  LEFT JOIN work_stats s ON s.work_id = w.work_id;

COMMENT ON VIEW v_works IS '作品详情 + 汇总统计，供列表/详情/榜单复用';
