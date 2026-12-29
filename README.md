# 新豆瓣 · 基于 PostgreSQL 的影音评分与兴趣社区

> 仓库：https://github.com/begonialavender/homework2 （分支：`分支期末作业`）

课程项目：模拟豆瓣的核心数据建模与原型开发。聚焦 **PostgreSQL 数据库设计（核心）**、数据采集与清洗、后端业务逻辑、极简前端，以及规范化的 AI 编程使用记录。

- 后台：Python 3.11 + Flask 3 + psycopg2
- 数据库：PostgreSQL 14（本机或 Docker 均可）
- 前端：原生 HTML / CSS / JavaScript，无框架、无构建步骤
- 示例数据：豆瓣公开排行榜与公开作品摘要接口，少量抓取 + 清洗入库（约 30 部电影）

---

## 一、功能一览

| 模块 | 能力 |
| --- | --- |
| 用户账号 | 注册、登录、退出、查看个人中心（标记 / 评分短评 / 片单） |
| 作品浏览 | 作品列表、名称关键词搜索、标签筛选、排序、详情页 |
| 作品详情 | 基本信息、标签、平均分与评分人数、1–5 星分布、全部短评 |
| 评分评论 | 1–5 星评分 + 短评；修改、删除自己的评价；同一作品只能评一次 |
| 状态标记 | 想看 / 在看 / 看过 |
| 榜单统计 | 高分榜、平均分、评分人数、星级分布，评分变动后实时一致 |
| 片单 | 创建 / 删除片单，加入 / 移出作品并填写推荐语 |
| 短评点赞 | 点赞 / 取消点赞，点赞总数 |
| 社区关系 | 关注 / 取消关注、粉丝与关注列表、关注动态流 |

---

## 二、快速开始

### 1. 环境要求

- Python ≥ 3.9（开发环境 3.11.9）
- PostgreSQL ≥ 12（开发环境 14.24），需包含 `pg_trgm` 扩展（PostgreSQL 官方安装包自带 contrib）
- 无需 Node.js、无需前端构建

### 2. 安装依赖

```bash
python -m pip install -r requirements.txt
```

### 3. 配置数据库连接（可选）

默认连接本机 PostgreSQL：`localhost:5432 / postgres / postgres / 123456`，业务对象放在 schema `ecnu10245501486` 中。可通过环境变量覆盖：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DB_HOST` | `localhost` | 数据库地址 |
| `DB_PORT` | `5432` | 端口 |
| `DB_NAME` | `postgres` | 数据库名 |
| `DB_USER` | `postgres` | 用户名 |
| `DB_PASSWORD` | `123456` | 密码 |
| `DB_SCHEMA` | `ecnu10245501486` | 业务 schema，脚本会自动创建 |
| `PORT` | `5000` | Web 服务端口 |
| `SECRET_KEY` | 内置开发密钥 | Flask session 密钥，生产环境请修改 |

### 4. 初始化数据库

```bash
python init_db.py
```

脚本会创建 schema 并执行 `schema.sql`（10 张表 + 1 个视图 + 触发器/索引）。重置本项目全部表和视图（不影响同一 schema 中的其他课程对象）：

```bash
python init_db.py --reset
```

### 5. 准备示例数据

仓库已附带爬取结果 `crawler/raw/douban_movies_raw.json` 和清洗结果 `crawler/data/works_clean.json`，可直接导入：

```bash
python crawler/clean_import.py
```

如需重新抓取（访问豆瓣公开接口，约 30 部、耗时 2–3 分钟）：

```bash
python crawler/crawl_douban.py --limit 30
python crawler/clean_import.py
```

生成演示用户、评分短评、点赞、关注与片单（可重复执行）：

```bash
python seed_demo.py
```

演示账号：`demo_zhou`、`demo_you`、`demo_midnight`、`demo_film`、`demo_screen`、`demo_city`，密码统一为 `demo123456`。另有一个 `demo_excerpt`（豆瓣短评摘录）账号，用于存放从豆瓣公开页面摘录的示例短评，便于区分演示用户与来源数据。

### 6. 启动应用

```bash
python app.py
```

浏览器访问 <http://127.0.0.1:5000>。

### 7. 运行测试

```bash
python -m pytest -v
```

测试会自动创建独立 schema `cdms_test_<pid>`，结束后删除，不影响业务数据。

---

## 三、目录结构

```
.
├─ app.py                      # Flask 应用与全部 JSON API
├─ db.py                       # 数据库连接配置（环境变量）
├─ schema.sql                  # PostgreSQL 建表 / 约束 / 索引 / 触发器 / 视图
├─ init_db.py                  # 创建 schema 并执行 schema.sql
├─ seed_demo.py                # 演示用户、评分、点赞、关注、片单
├─ requirements.txt
├─ crawler/
│  ├─ crawl_douban.py          # 豆瓣公开接口抓取（列表 + 作品摘要）
│  ├─ clean_import.py          # 清洗、去重、规范化并导入 PostgreSQL
│  ├─ raw/                     # 原始抓取数据
│  └─ data/                    # 清洗后的示例数据 + 人工校对简介
├─ static/
│  ├─ index.html
│  ├─ style.css
│  └─ app.js                   # 原生 JS 单页应用
├─ tests/
│  ├─ conftest.py              # 测试 schema 与测试数据夹具
│  ├─ test_api.py              # API 功能测试
│  └─ test_constraints.py      # 数据库约束 / 触发器测试
└─ docs/
   ├─ 数据库设计文档.md
   ├─ 测试用例.md
   ├─ AI使用日志.md
   └─ 项目报告.md
```

---

## 四、核心 API

所有接口返回 JSON；写操作使用当前登录会话（Cookie）。

### 认证

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/register` | 注册并登录，`{username, password, nickname}` |
| POST | `/api/login` | 登录 |
| POST | `/api/logout` | 退出 |
| GET | `/api/me` | 当前用户与统计 |

### 作品与统计

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/works?q=&tag=&sort=&page=&size=` | 列表 / 搜索 / 标签筛选 |
| GET | `/api/works/<id>` | 详情：标签、统计、星级分布、全部短评、我的标记/评价 |
| GET | `/api/tags` | 标签及作品数 |
| GET | `/api/rankings?limit=&min_count=` | 高分榜 |

### 标记、评分、点赞

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| PUT / DELETE | `/api/works/<id>/mark` | 设置 / 取消 想看·在看·看过 |
| POST | `/api/works/<id>/reviews` | 发表评分 + 短评 |
| PUT / DELETE | `/api/reviews/<id>` | 修改 / 删除自己的评价 |
| POST / DELETE | `/api/reviews/<id>/like` | 点赞 / 取消点赞 |

### 片单与社区

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET / POST | `/api/collections` | 片单列表 / 创建 |
| GET / DELETE | `/api/collections/<id>` | 片单详情 / 删除 |
| POST / DELETE | `/api/collections/<id>/items[/<work_id>]` | 加入 / 移出作品 |
| GET | `/api/users/<id>` | 个人主页与记录 |
| POST / DELETE | `/api/users/<id>/follow` | 关注 / 取消关注 |
| GET | `/api/users/<id>/followers`、`/following` | 粉丝 / 关注列表 |
| GET | `/api/feed` | 关注动态（含自己的动态） |

---

## 五、数据库要点（详见 `docs/数据库设计文档.md`）

- 11 张表：`users`、`works`、`tags`、`work_tags`、`work_stats`、`reviews`、`work_marks`、`review_likes`、`follows`、`collections`、`collection_items`（其中 `work_stats` 为汇总表）。
- 全部关系用主键 / 外键表达；多对多用联合主键；关键唯一性由 `UNIQUE` 保证：
  - 用户名唯一；同一用户对同一作品只能评分一次；同一用户对同一短评只能点赞一次；不能重复关注、不能关注自己。
- 评分合法范围由 `CHECK (rating BETWEEN 1 AND 5)` 保证。
- 平均分 / 评分人数 / 星级分布存放在 `work_stats`，由 `reviews` 上的触发器在同一事务内重算；`reviews.like_count` 由 `review_likes` 触发器维护，保证冗余字段强一致。
- 作品名称使用 `pg_trgm` GIN 索引支持模糊搜索；标签、作品、用户、时间线等高频查询字段均建有索引。

---

## 六、测试与文档

- 测试用例与执行结果：`docs/测试用例.md`
- 数据库设计文档（ER 图、表结构、设计思路）：`docs/数据库设计文档.md`
- AI 使用日志与总结：`docs/AI使用日志.md`
- 项目完成报告：`docs/项目报告.md`

---

## 七、常见问题

1. **`psql: command not found` / 连不上数据库**  
   本项目通过 Python 驱动连接，不依赖 `psql` 命令；请确认 PostgreSQL 服务已启动，并用环境变量覆盖连接参数。

2. **`could not open extension control file "pg_trgm"`**  
   安装 PostgreSQL 时需包含 contrib 扩展（官方 Windows/Linux 安装包默认包含）。

3. **端口 5000 被占用**  
   `PORT=5001 python app.py`。

4. **想换一个 schema 演示**  
   `DB_SCHEMA=demo python init_db.py --schema demo`，之后启动/导入时保持相同的 `DB_SCHEMA`。

5. **豆瓣抓取失败或频率受限**  
   仓库已附带抓取与清洗结果，可直接执行 `python crawler/clean_import.py`，不影响演示。
