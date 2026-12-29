/* 新豆瓣 · 极简前端（原生 JS） */

const state = {
  user: null,
  view: "works",
  workId: null,
  collectionId: null,
  profileId: null,
  works: { q: "", tag: "", sort: "rating", page: 1, size: 20, total: 0, items: [] },
  tags: [],
  authMode: "login",
};

const $ = (sel, root = document) => root.querySelector(sel);
const appEl = $("#app");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[c]));

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.add("hidden"), 2600);
}

async function api(path, options = {}) {
  const opts = { credentials: "same-origin", ...options };
  if (opts.body && typeof opts.body !== "string") {
    opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, opts);
  let data = {};
  try { data = await res.json(); } catch (_) { /* 空响应 */ }
  if (!res.ok) {
    const err = new Error(data.error || `请求失败（${res.status}）`);
    err.status = res.status;
    throw err;
  }
  return data;
}

function fmtDate(value) {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function stars(rating) {
  const n = Math.max(0, Math.min(5, Math.round(Number(rating) || 0)));
  return "★".repeat(n) + "☆".repeat(5 - n);
}

function coverBlock(url, title, className = "cover") {
  const fallback = `<div class="fallback">${esc(String(title || "?").slice(0, 5))}</div>`;
  if (!url) return `<div class="${className}">${fallback}</div>`;
  return `<div class="${className}">${fallback}
    <img src="${esc(url)}" alt="${esc(title)}" loading="lazy"
         onerror="this.remove()"></div>`;
}

function requireLogin(action) {
  if (state.user) return true;
  toast("请先登录");
  showAuth("login", action);
  return false;
}

/* ------------------------------------------------------------ 导航 */
function setActiveTab(view) {
  const map = { work: "works", profile: "profile" };
  const active = map[view] || view;
  document.querySelectorAll("#tabs button").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === active);
  });
}

async function setView(view, params = {}) {
  Object.assign(state, params);
  state.view = view;
  setActiveTab(view);
  window.scrollTo({ top: 0 });
  await render();
}

async function render() {
  if (state.view === "works") return renderWorks();
  if (state.view === "work") return renderWorkDetail();
  if (state.view === "rankings") return renderRankings();
  if (state.view === "collections") return renderCollections();
  if (state.view === "collection") return renderCollectionDetail();
  if (state.view === "feed") return renderFeed();
  if (state.view === "profile") return renderProfile();
  return renderWorks();
}

/* ------------------------------------------------------------ 作品列表 */
async function loadTags() {
  if (state.tags.length) return;
  try { state.tags = await api("/api/tags"); } catch (_) { state.tags = []; }
}

async function renderWorks() {
  await loadTags();
  const { q, tag, sort } = state.works;
  const sortOptions = [["new", "最新收录"], ["rating", "评分最高"], ["popular", "评价最多"], ["year", "年份最新"]];
  appEl.innerHTML = `
    <div class="page-head">
      <div>
        <h1>发现作品</h1>
        <p>共收录 ${state.works.total || "…"} 部电影，支持关键词与标签筛选</p>
      </div>
      <form class="searchbar" id="search-form">
        <input type="search" name="q" placeholder="按作品名称搜索…" value="${esc(q)}">
        <select name="sort">
          ${sortOptions.map(([v, l]) => `<option value="${v}" ${v === sort ? "selected" : ""}>${l}</option>`).join("")}
        </select>
        <button class="btn btn-primary" type="submit">搜索</button>
      </form>
    </div>
    <div class="tagbar">
      <button class="tag ${tag ? "" : "active"}" data-tag="">全部</button>
      ${state.tags.map((t) => `
        <button class="tag ${tag === t.name ? "active" : ""}" data-tag="${esc(t.name)}">
          ${esc(t.name)} <span class="muted">${t.work_count}</span>
        </button>`).join("")}
    </div>
    <div class="grid" id="work-grid"></div>
    <div style="text-align:center;margin-top:24px" id="more-wrap"></div>
  `;

  $("#search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    state.works.q = String(form.get("q") || "");
    state.works.sort = String(form.get("sort") || "new");
    state.works.page = 1;
    fetchWorks(true);
  });
  document.querySelectorAll(".tagbar .tag").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.works.tag = btn.dataset.tag;
      state.works.page = 1;
      renderWorks();
    });
  });

  await fetchWorks(false);
}

async function fetchWorks(refresh) {
  const grid = $("#work-grid");
  if (!grid) return;
  if (refresh) grid.innerHTML = `<div class="empty">加载中…</div>`;
  const p = new URLSearchParams({
    q: state.works.q, tag: state.works.tag, sort: state.works.sort,
    page: state.works.page, size: state.works.size,
  });
  try {
    const data = await api(`/api/works?${p}`);
    state.works.total = data.total;
    if (state.works.page === 1) state.works.items = data.items;
    else state.works.items = state.works.items.concat(data.items);
    renderWorkGrid();
  } catch (err) {
    grid.innerHTML = `<div class="empty">${esc(err.message)}</div>`;
  }
}

function renderWorkGrid() {
  const grid = $("#work-grid");
  if (!grid) return;
  const items = state.works.items;
  const head = document.querySelector(".page-head p");
  if (head) head.textContent = `共收录 ${state.works.total} 部电影，支持关键词与标签筛选`;
  if (!items.length) {
    grid.innerHTML = "";
    grid.insertAdjacentHTML("afterend", `<div class="empty" id="empty-works">没有找到匹配的作品</div>`);
    $("#more-wrap").innerHTML = "";
    return;
  }
  const empty = $("#empty-works");
  if (empty) empty.remove();
  grid.innerHTML = items.map((w) => `
    <article class="card" data-action="open-work" data-id="${w.work_id}">
      ${coverBlock(w.cover_url, w.title)}
      <div class="card-body">
        <div class="card-title">${esc(w.title)}</div>
        <div class="card-meta">${w.year || "—"} · ${esc(w.director || "未知导演")}</div>
        <div class="score-row">
          <span class="score">${w.rating_count ? Number(w.avg_rating).toFixed(1) : "暂无"}</span>
          <span class="stars">${stars(w.rating_count ? w.avg_rating : 0)}</span>
          <span class="muted small">${w.rating_count} 人</span>
        </div>
        <div class="card-tags">${(w.tags || []).slice(0, 3).map((t) => `<span>${esc(t)}</span>`).join("")}</div>
      </div>
    </article>`).join("");

  const more = $("#more-wrap");
  if (state.works.items.length < state.works.total) {
    more.innerHTML = `<button class="btn" id="load-more">加载更多</button>`;
    $("#load-more").addEventListener("click", () => {
      state.works.page += 1;
      fetchWorks(false);
    });
  } else {
    more.innerHTML = "";
  }
}

/* ------------------------------------------------------------ 作品详情 */
async function renderWorkDetail() {
  appEl.innerHTML = `<div class="empty">加载中…</div>`;
  let w;
  try { w = await api(`/api/works/${state.workId}`); }
  catch (err) { appEl.innerHTML = `<div class="empty">${esc(err.message)}</div>`; return; }

  const dist = [5, 4, 3, 2, 1].map((star) => {
    const count = w[`star${star}`] || 0;
    const pct = w.rating_count ? Math.round(count / w.rating_count * 100) : 0;
    return `
      <div class="dist-row">
        <span>${star} 星</span>
        <div class="dist-track"><div class="dist-fill" style="width:${pct}%"></div></div>
        <span style="width:52px;text-align:right">${count} 人</span>
      </div>`;
  }).join("");

  const marks = ["想看", "在看", "看过"].map((s) => `
    <button class="btn btn-sm ${w.my_mark && w.my_mark.status === s ? "btn-primary" : ""}"
            data-mark="${s}">${w.my_mark && w.my_mark.status === s ? "✓ " : ""}${s}</button>`).join("");

  const reviewCard = w.my_review ? `
    <div class="form-card">
      <div class="section-head">
        <h2 style="margin:0">修改我的评价</h2>
        <button class="link-btn" id="delete-review">删除评价</button>
      </div>
      <label>评分</label>
      <div class="star-picker" id="star-picker" data-value="${w.my_review.rating}">
        ${[1, 2, 3, 4, 5].map((n) => `<button type="button" data-star="${n}" class="${n <= w.my_review.rating ? "on" : ""}">★</button>`).join("")}
      </div>
      <label>短评（可选，500 字以内）</label>
      <textarea id="review-content" placeholder="说说你的看法…">${esc(w.my_review.content || "")}</textarea>
      <div class="modal-actions"><button class="btn btn-primary" id="save-review">保存修改</button></div>
    </div>` : `
    <div class="form-card">
      <h2 style="margin:0 0 6px;font-size:18px">给它打分</h2>
      <p class="muted small" style="margin:0 0 8px">同一作品只能评分一次，之后可修改或删除</p>
      <label>评分（1-5 星）</label>
      <div class="star-picker" id="star-picker" data-value="0">
        ${[1, 2, 3, 4, 5].map((n) => `<button type="button" data-star="${n}">★</button>`).join("")}
      </div>
      <label>短评（可选，500 字以内）</label>
      <textarea id="review-content" placeholder="一句话说说你的感受…"></textarea>
      <div class="modal-actions"><button class="btn btn-primary" id="submit-review">发布评分与短评</button></div>
    </div>`;

  const reviews = w.reviews.length ? w.reviews.map((r) => `
    <div class="review" data-review="${r.review_id}">
      <div class="review-head">
        <div class="avatar">${esc(String(r.nickname || "?").slice(0, 1))}</div>
        <span class="review-user" data-action="open-profile" data-id="${r.user_id}">${esc(r.nickname)}</span>
        <span class="stars">${stars(r.rating)}</span>
        <span class="muted small">${fmtDate(r.created_at)}${r.updated_at && r.updated_at !== r.created_at ? "（已编辑）" : ""}</span>
      </div>
      ${r.content ? `<div class="review-body">${esc(r.content)}</div>` : ""}
      <div class="review-foot">
        <button class="like-btn ${r.liked_by_me ? "liked" : ""}" data-like="${r.review_id}">
          ${r.liked_by_me ? "♥ 已觉得有用" : "♡ 觉得有用"} · <span>${r.like_count}</span>
        </button>
      </div>
    </div>`).join("") : `<div class="empty">还没有短评，来抢沙发吧</div>`;

  appEl.innerHTML = `
    <button class="link-btn" id="back-btn">← 返回作品列表</button>
    <div class="detail" style="margin-top:16px">
      ${coverBlock(w.cover_url, w.title, "detail-cover")}
      <div class="detail-info">
        <h1>${esc(w.title)}</h1>
        <div class="detail-meta">
          ${w.year || "—"} · 导演：${esc(w.director || "未知")} ·
          ${w.tags.map((t) => `<span class="tag" style="cursor:default">${esc(t)}</span>`).join(" ")}
        </div>
        <div class="pill-group" id="mark-group">${marks}</div>
        ${w.summary ? `<div class="detail-summary">${esc(w.summary)}</div>` : ""}
      </div>
    </div>

    <div class="score-panel">
      <div>
        <div class="big-score">${w.rating_count ? Number(w.avg_rating).toFixed(1) : "暂无"}</div>
        <div class="muted small">${w.rating_count} 人评分</div>
      </div>
      <div class="dist">${dist}</div>
    </div>

    <div class="section">
      <h2>我的操作</h2>
      ${state.user ? reviewCard : `<div class="form-card"><p class="muted" style="margin:0">登录后可以标记状态、评分与发表短评。<button class="link-btn" id="need-login">去登录</button></p></div>`}
      ${state.user ? `
        <div class="form-card" style="margin-top:12px">
          <label style="margin-top:0">加入我的片单</label>
          <div class="form-row">
            <select id="add-collection" style="max-width:240px"></select>
            <input type="text" id="add-note" placeholder="推荐语（可选）" style="max-width:280px">
            <button class="btn" id="add-to-collection">加入</button>
          </div>
        </div>` : ""}
    </div>

    <div class="section">
      <h2>全部短评 <span class="muted small">(${w.reviews.length})</span></h2>
      ${reviews}
    </div>
  `;

  $("#back-btn").addEventListener("click", () => setView("works"));

  document.querySelectorAll("#mark-group [data-mark]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!requireLogin()) return;
      try {
        await api(`/api/works/${w.work_id}/mark`, { method: "PUT", body: { status: btn.dataset.mark } });
        toast(`已标记为「${btn.dataset.mark}」`);
        renderWorkDetail();
      } catch (err) { toast(err.message); }
    });
  });

  const picker = $("#star-picker");
  if (picker) {
    picker.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-star]");
      if (!btn) return;
      const value = Number(btn.dataset.star);
      picker.dataset.value = String(value);
      picker.querySelectorAll("button").forEach((b) => {
        b.classList.toggle("on", Number(b.dataset.star) <= value);
      });
    });
  }

  const submitBtn = $("#submit-review") || $("#save-review");
  if (submitBtn) {
    submitBtn.addEventListener("click", async () => {
      const rating = Number($("#star-picker").dataset.value);
      const content = $("#review-content").value.trim();
      if (!rating) return toast("请先选择 1-5 星评分");
      const body = { rating, content };
      try {
        if (w.my_review) {
          await api(`/api/reviews/${w.my_review.review_id}`, { method: "PUT", body });
          toast("评价已更新");
        } else {
          await api(`/api/works/${w.work_id}/reviews`, { method: "POST", body });
          toast("评分与短评已发布");
        }
        renderWorkDetail();
      } catch (err) { toast(err.message); }
    });
  }

  const delBtn = $("#delete-review");
  if (delBtn) {
    delBtn.addEventListener("click", async () => {
      if (!confirm("确定删除这条评分与短评吗？")) return;
      try {
        await api(`/api/reviews/${w.my_review.review_id}`, { method: "DELETE" });
        toast("已删除");
        renderWorkDetail();
      } catch (err) { toast(err.message); }
    });
  }

  const needLogin = $("#need-login");
  if (needLogin) needLogin.addEventListener("click", () => showAuth("login"));

  document.querySelectorAll("[data-like]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!requireLogin()) return;
      const id = btn.dataset.like;
      const liked = btn.classList.contains("liked");
      try {
        const data = await api(`/api/reviews/${id}/like`, { method: liked ? "DELETE" : "POST" });
        btn.classList.toggle("liked", data.liked);
        btn.innerHTML = `${data.liked ? "♥ 已觉得有用" : "♡ 觉得有用"} · <span>${data.like_count}</span>`;
      } catch (err) { toast(err.message); }
    });
  });

  if (state.user) {
    try {
      const mine = await api(`/api/collections?user_id=${state.user.user_id}`);
      const sel = $("#add-collection");
      if (sel) {
        sel.innerHTML = mine.length
          ? mine.map((c) => `<option value="${c.collection_id}">${esc(c.title)}</option>`).join("")
          : `<option value="">还没有片单，请先到「片单」创建</option>`;
        $("#add-to-collection").addEventListener("click", async () => {
          const cid = sel.value;
          if (!cid) return toast("请先创建一个片单");
          try {
            await api(`/api/collections/${cid}/items`, {
              method: "POST",
              body: { work_id: w.work_id, note: $("#add-note").value.trim() },
            });
            toast("已加入片单");
            $("#add-note").value = "";
          } catch (err) { toast(err.message); }
        });
      }
    } catch (_) { /* 忽略片单加载失败 */ }
  }
}

/* ------------------------------------------------------------ 排行榜 */
async function renderRankings() {
  appEl.innerHTML = `<div class="empty">加载中…</div>`;
  let rows;
  try { rows = await api("/api/rankings?limit=20&min_count=1"); }
  catch (err) { appEl.innerHTML = `<div class="empty">${esc(err.message)}</div>`; return; }

  appEl.innerHTML = `
    <div class="page-head">
      <div><h1>高分榜</h1><p>按平均分排序，至少 1 人评分</p></div>
    </div>
    ${rows.length ? rows.map((w, i) => `
      <div class="list-row" data-action="open-work" data-id="${w.work_id}" style="cursor:pointer">
        <div class="rank-no ${i < 3 ? "top" : ""}">${i + 1}</div>
        <div class="thumb">${w.cover_url ? `<img src="${esc(w.cover_url)}" alt="" loading="lazy" onerror="this.remove()">` : ""}</div>
        <div class="grow">
          <div class="title">${esc(w.title)}</div>
          <div class="sub">${w.year || "—"} · ${esc(w.director || "未知导演")}</div>
        </div>
        <div style="text-align:right">
          <div class="score">${Number(w.avg_rating).toFixed(1)}</div>
          <div class="muted small">${w.rating_count} 人评分</div>
        </div>
      </div>`).join("") : `<div class="empty">暂无评分数据</div>`}
  `;
}

/* ------------------------------------------------------------ 片单 */
async function renderCollections() {
  appEl.innerHTML = `<div class="empty">加载中…</div>`;
  let list;
  try { list = await api("/api/collections"); }
  catch (err) { appEl.innerHTML = `<div class="empty">${esc(err.message)}</div>`; return; }

  appEl.innerHTML = `
    <div class="page-head">
      <div><h1>片单</h1><p>用户创建的主题片单，点击查看详情</p></div>
    </div>
    ${state.user ? `
      <div class="form-card" style="margin-bottom:22px">
        <div class="section-head"><h2 style="margin:0;font-size:17px">创建我的片单</h2></div>
        <div class="form-row" style="margin-top:10px">
          <input type="text" id="coll-title" placeholder="片单名称（必填）" style="max-width:260px">
          <input type="text" id="coll-desc" placeholder="简介（可选）" style="max-width:360px">
          <button class="btn btn-primary" id="create-coll">创建</button>
        </div>
      </div>` : ""}
    <div class="collection-grid">
      ${list.length ? list.map((c) => `
        <div class="collection-card" data-action="open-collection" data-id="${c.collection_id}">
          <h3>${esc(c.title)}</h3>
          <p>${esc(c.description || "暂无简介")}</p>
          <p class="small" style="margin-top:10px">
            ${esc(c.nickname)} · ${c.item_count} 部作品 · ${fmtDate(c.created_at)}
          </p>
        </div>`).join("") : `<div class="empty" style="grid-column:1/-1">还没有片单</div>`}
    </div>
  `;

  const createBtn = $("#create-coll");
  if (createBtn) {
    createBtn.addEventListener("click", async () => {
      const title = $("#coll-title").value.trim();
      if (!title) return toast("请输入片单名称");
      try {
        const c = await api("/api/collections", {
          method: "POST",
          body: { title, description: $("#coll-desc").value.trim() },
        });
        toast("片单已创建");
        await setView("collection", { collectionId: c.collection_id });
      } catch (err) { toast(err.message); }
    });
  }
}

async function renderCollectionDetail() {
  appEl.innerHTML = `<div class="empty">加载中…</div>`;
  let c;
  try { c = await api(`/api/collections/${state.collectionId}`); }
  catch (err) { appEl.innerHTML = `<div class="empty">${esc(err.message)}</div>`; return; }
  const isOwner = state.user && state.user.user_id === c.user_id;

  appEl.innerHTML = `
    <button class="link-btn" id="back-coll">← 返回片单</button>
    <div class="page-head" style="margin-top:14px">
      <div>
        <h1>${esc(c.title)}</h1>
        <p>${esc(c.description || "暂无简介")}</p>
        <p class="small" style="margin-top:6px">
          by <button class="link-btn" data-action="open-profile" data-id="${c.user_id}">${esc(c.nickname)}</button>
          · 创建于 ${fmtDate(c.created_at)}
        </p>
      </div>
      ${isOwner ? `<button class="btn btn-danger btn-sm" id="delete-coll">删除片单</button>` : ""}
    </div>
    ${c.items.length ? c.items.map((it) => `
      <div class="list-row">
        <div class="thumb">${it.cover_url ? `<img src="${esc(it.cover_url)}" alt="" loading="lazy" onerror="this.remove()">` : ""}</div>
        <div class="grow">
          <div class="title" data-action="open-work" data-id="${it.work_id}" style="cursor:pointer">${esc(it.title)}</div>
          <div class="sub">${it.year || "—"} · ${esc(it.director || "未知导演")} · ★ ${Number(it.avg_rating).toFixed(1)}（${it.rating_count} 人）</div>
          ${it.note ? `<div class="small" style="margin-top:4px">推荐语：${esc(it.note)}</div>` : ""}
        </div>
        ${isOwner ? `<button class="btn btn-sm" data-remove="${it.work_id}">移除</button>` : ""}
      </div>`).join("") : `<div class="empty">片单还是空的，到作品详情页添加吧</div>`}
  `;

  $("#back-coll").addEventListener("click", () => setView("collections"));
  const del = $("#delete-coll");
  if (del) {
    del.addEventListener("click", async () => {
      if (!confirm("确定删除整个片单吗？")) return;
      try {
        await api(`/api/collections/${c.collection_id}`, { method: "DELETE" });
        toast("片单已删除");
        setView("collections");
      } catch (err) { toast(err.message); }
    });
  }
  document.querySelectorAll("[data-remove]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api(`/api/collections/${c.collection_id}/items/${btn.dataset.remove}`, { method: "DELETE" });
        toast("已移出片单");
        renderCollectionDetail();
      } catch (err) { toast(err.message); }
    });
  });
}

/* ------------------------------------------------------------ 动态 */
async function renderFeed() {
  if (!state.user) {
    appEl.innerHTML = `<div class="empty">登录后查看关注动态。<button class="link-btn" id="feed-login">去登录</button></div>`;
    $("#feed-login").addEventListener("click", () => showAuth("login"));
    return;
  }
  appEl.innerHTML = `<div class="empty">加载中…</div>`;
  let rows;
  try { rows = await api("/api/feed?limit=30"); }
  catch (err) { appEl.innerHTML = `<div class="empty">${esc(err.message)}</div>`; return; }

  appEl.innerHTML = `
    <div class="page-head"><div><h1>关注动态</h1><p>你和关注的人最近发布的评分与短评</p></div></div>
    ${rows.length ? rows.map((r) => `
      <div class="review">
        <div class="review-head">
          <div class="avatar">${esc(String(r.nickname).slice(0, 1))}</div>
          <span class="review-user" data-action="open-profile" data-id="${r.user_id}">${esc(r.nickname)}</span>
          ${r.is_self ? `<span class="tag" style="cursor:default">我</span>` : ""}
          <span class="muted small">评价了</span>
          <button class="link-btn" data-action="open-work" data-id="${r.work_id}">《${esc(r.title)}》</button>
          <span class="stars">${stars(r.rating)}</span>
          <span class="muted small">${fmtDate(r.created_at)}</span>
        </div>
        ${r.content ? `<div class="review-body">${esc(r.content)}</div>` : `<div class="review-body muted">（未写短评）</div>`}
        <div class="review-foot"><span>♡ ${r.like_count} 人觉得有用</span></div>
      </div>`).join("") : `<div class="empty">还没有动态，去关注几位用户吧</div>`}
  `;
}

/* ------------------------------------------------------------ 个人主页 */
async function renderProfile() {
  if (!state.user) {
    appEl.innerHTML = `<div class="empty">登录后查看个人记录。<button class="link-btn" id="profile-login">去登录</button></div>`;
    $("#profile-login").addEventListener("click", () => showAuth("login"));
    return;
  }
  const uid = state.profileId || state.user.user_id;
  appEl.innerHTML = `<div class="empty">加载中…</div>`;
  let u;
  try { u = await api(`/api/users/${uid}`); }
  catch (err) { appEl.innerHTML = `<div class="empty">${esc(err.message)}</div>`; return; }

  const isSelf = u.user_id === state.user.user_id;
  appEl.innerHTML = `
    <div class="profile-head">
      <div class="profile-avatar">${esc(String(u.nickname).slice(0, 1))}</div>
      <div style="flex:1;min-width:220px">
        <h1 style="margin:0;font-size:24px">${esc(u.nickname)}</h1>
        <div class="muted small">@${esc(u.username)} · 注册于 ${fmtDate(u.created_at)}</div>
        <div class="profile-stats">
          <span><b>${u.review_count}</b> 评分短评</span>
          <span><b>${u.mark_count}</b> 标记</span>
          <span><b>${u.collection_count}</b> 片单</span>
          <button class="link-btn" data-follow-list="followers" data-owner="${u.user_id}"><b>${u.follower_count}</b> 粉丝</button>
          <button class="link-btn" data-follow-list="following" data-owner="${u.user_id}"><b>${u.following_count}</b> 关注</button>
        </div>
      </div>
      ${isSelf ? `<span class="tag" style="cursor:default">我自己</span>`
        : `<button class="btn ${u.is_following ? "" : "btn-primary"}" id="follow-btn">
             ${u.is_following ? "已关注（点击取消）" : "+ 关注"}
           </button>`}
    </div>

    <div class="section">
      <h2>标记的作品</h2>
      ${u.marks.length ? u.marks.map((m) => `
        <div class="list-row">
          <div class="grow">
            <button class="link-btn title" data-action="open-work" data-id="${m.work_id}">${esc(m.title)}</button>
            <div class="sub">${esc(m.status)} · ${fmtDate(m.updated_at)}</div>
          </div>
        </div>`).join("") : `<div class="empty">暂无标记</div>`}
    </div>

    <div class="section">
      <h2>评分与短评</h2>
      ${u.reviews.length ? u.reviews.map((r) => `
        <div class="review">
          <div class="review-head">
            <button class="link-btn" data-action="open-work" data-id="${r.work_id}">《${esc(r.title)}》</button>
            <span class="stars">${stars(r.rating)}</span>
            <span class="muted small">${fmtDate(r.created_at)} · ${r.like_count} 人觉得有用</span>
          </div>
          ${r.content ? `<div class="review-body">${esc(r.content)}</div>` : ""}
        </div>`).join("") : `<div class="empty">暂无评分短评</div>`}
    </div>

    <div class="section">
      <h2>创建/参与的片单</h2>
      <div class="collection-grid">
        ${u.collections.length ? u.collections.map((c) => `
          <div class="collection-card" data-action="open-collection" data-id="${c.collection_id}">
            <h3>${esc(c.title)}</h3>
            <p>${esc(c.description || "暂无简介")}</p>
            <p class="small" style="margin-top:10px">${fmtDate(c.created_at)}</p>
          </div>`).join("") : `<div class="empty" style="grid-column:1/-1">暂无片单</div>`}
      </div>
    </div>
  `;

  const followBtn = $("#follow-btn");
  if (followBtn) {
    followBtn.addEventListener("click", async () => {
      try {
        await api(`/api/users/${u.user_id}/follow`, { method: u.is_following ? "DELETE" : "POST" });
        toast(u.is_following ? "已取消关注" : "已关注");
        renderProfile();
      } catch (err) { toast(err.message); }
    });
  }

  document.querySelectorAll("[data-follow-list]").forEach((btn) => {
    btn.addEventListener("click", () => {
      showFollowList(Number(btn.dataset.owner), btn.dataset.followList);
    });
  });
}

async function showFollowList(userId, kind) {
  const label = kind === "followers" ? "粉丝" : "关注";
  let rows = [];
  try { rows = await api(`/api/users/${userId}/${kind}`); }
  catch (err) { return toast(err.message); }
  $("#modal-box").innerHTML = `
    <h2>${label}</h2>
    <p class="hint">共 ${rows.length} 人</p>
    ${rows.length ? rows.map((u) => `
      <div class="list-row" style="margin-bottom:8px">
        <div class="avatar">${esc(String(u.nickname).slice(0, 1))}</div>
        <div class="grow">
          <div class="title">${esc(u.nickname)}</div>
          <div class="sub">@${esc(u.username)}</div>
        </div>
        <button class="btn btn-sm" data-open-uid="${u.user_id}">查看</button>
      </div>`).join("") : `<div class="empty">暂无${label}</div>`}
    <div class="modal-actions"><button class="btn" id="close-follow">关闭</button></div>
  `;
  $("#modal").classList.remove("hidden");
  $("#close-follow").addEventListener("click", closeModal);
  document.querySelectorAll("[data-open-uid]").forEach((btn) => {
    btn.addEventListener("click", () => {
      closeModal();
      setView("profile", { profileId: Number(btn.dataset.openUid) });
    });
  });
}

/* ------------------------------------------------------------ 登录注册 */
function showAuth(mode = "login", afterLogin) {
  state.authMode = mode;
  const isLogin = mode === "login";
  const box = $("#modal-box");
  box.innerHTML = `
    <h2>${isLogin ? "登录新豆瓣" : "注册新账号"}</h2>
    <p class="hint">${isLogin ? "演示账号：demo_zhou / demo123456" : "用户名 3-32 位字母、数字或下划线"}</p>
    <div class="auth-switch">
      <button class="btn ${isLogin ? "btn-primary" : ""}" id="tab-login">登录</button>
      <button class="btn ${isLogin ? "" : "btn-primary"}" id="tab-register">注册</button>
    </div>
    <form id="auth-form">
      <label>用户名</label>
      <input type="text" name="username" autocomplete="username" required>
      ${isLogin ? "" : `<label>昵称</label><input type="text" name="nickname" placeholder="显示名称（可选）">`}
      <label>密码</label>
      <input type="password" name="password" autocomplete="${isLogin ? "current-password" : "new-password"}" required>
      <div class="modal-actions">
        <button class="btn btn-primary" type="submit">${isLogin ? "登录" : "注册并登录"}</button>
        <button class="btn" type="button" id="auth-cancel">取消</button>
      </div>
    </form>
  `;
  $("#modal").classList.remove("hidden");
  $("#tab-login").addEventListener("click", () => showAuth("login", afterLogin));
  $("#tab-register").addEventListener("click", () => showAuth("register", afterLogin));
  $("#auth-cancel").addEventListener("click", closeModal);
  $("#auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    const body = {
      username: String(form.get("username") || "").trim(),
      password: String(form.get("password") || ""),
    };
    if (!isLogin) body.nickname = String(form.get("nickname") || "").trim();
    try {
      const user = await api(isLogin ? "/api/login" : "/api/register", { method: "POST", body });
      state.user = user;
      updateAccountUI();
      closeModal();
      toast(isLogin ? "欢迎回来" : "注册成功，欢迎加入");
      if (afterLogin) { afterLogin(); }
      else await render();
    } catch (err) { toast(err.message); }
  });
  setTimeout(() => $("#auth-form input")?.focus(), 30);
}

function closeModal() {
  $("#modal").classList.add("hidden");
}

function updateAccountUI() {
  const chip = $("#user-chip");
  const loginBtn = $("#login-btn");
  const logoutBtn = $("#logout-btn");
  if (state.user) {
    chip.textContent = state.user.nickname;
    chip.classList.remove("hidden");
    loginBtn.classList.add("hidden");
    logoutBtn.classList.remove("hidden");
  } else {
    chip.classList.add("hidden");
    loginBtn.classList.remove("hidden");
    logoutBtn.classList.add("hidden");
  }
}

/* ------------------------------------------------------------ 全局事件 */
document.addEventListener("click", async (e) => {
  const target = e.target.closest("[data-action]");
  if (target) {
    const { action, id } = target.dataset;
    if (action === "open-work") { await setView("work", { workId: Number(id) }); return; }
    if (action === "open-profile") {
      if (!state.user) return showAuth("login");
      await setView("profile", { profileId: Number(id) });
      return;
    }
    if (action === "open-collection") { await setView("collection", { collectionId: Number(id) }); return; }
  }
  if (e.target.id === "login-btn") showAuth("login");
  if (e.target.id === "logout-btn") {
    try { await api("/api/logout", { method: "POST" }); } catch (_) { /* 忽略 */ }
    state.user = null;
    state.profileId = null;
    updateAccountUI();
    toast("已退出登录");
    await setView("works");
  }
  if (e.target.id === "user-chip") {
    state.profileId = state.user ? state.user.user_id : null;
    await setView("profile", { profileId: null });
  }
  if (e.target.id === "brand") await setView("works");
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeModal();
});

document.querySelectorAll("#tabs button").forEach((btn) => {
  btn.addEventListener("click", () => {
    const view = btn.dataset.view;
    if (view === "profile") {
      state.profileId = state.user ? state.user.user_id : null;
      setView("profile", { profileId: null });
    } else {
      setView(view);
    }
  });
});

async function init() {
  try { state.user = await api("/api/me"); } catch (_) { state.user = null; }
  if (state.user && state.user.user_id === undefined) state.user = null;
  updateAccountUI();
  $("#modal").addEventListener("click", (e) => {
    if (e.target.id === "modal") closeModal();
  });
  await setView("works");
}

init();
