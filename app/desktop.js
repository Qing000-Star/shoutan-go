/*
 * 手谈 · 风格棋室 —— 桌面端逻辑：对弈 / 答复 / 候选 / 复盘 */
const hesc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const komiOf = (v) => (v === null || v === undefined || v === "" || isNaN(+v)) ? 7.5 : +v;
const el = (id) => document.getElementById(id);
const game = new GoGame(19);
const view = new BoardView(el("board"), game);

const S = {
  human: 1,          // 1 黑 2 白
  busy: false,
  sel: -1,           // >=0 表示正在回放第 sel 手
  persona: "",
  games: [],
  post: null,        // /api/postgame 结果
  visits: 400,
  cands: [],
  predSeq: 0,
  engineOk: true,
};

/* ---------- 网络 ---------- */
async function post(p, body) {
  const r = await fetch(p, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const j = await r.json();
  if (j.error) throw new Error(j.error);
  return j;
}
async function get(p) {
  const r = await fetch(p);
  const j = await r.json();
  if (j.error) throw new Error(j.error);
  return j;
}

const movesList = () =>
  game.history.map((m) => (m.x === null ? "pass" : gtpName(m.x, m.y, game.size)));

function st(t) { el("stLeft").textContent = t; }
function thinking(on) { el("thinking").hidden = !on; }

/* ---------- 状态与界面 ---------- */
function redraw() { view.draw(); }

function setTurnUI() {
  const replay = S.sel >= 0;
  const turn = view.game.turn;
  el("turnDot").className = "dot" + (turn === 2 ? " w" : "");
  el("plyText").textContent = replay ? `回放 第 ${S.sel} 手` : `第 ${game.history.length} 手`;
  el("komiText").textContent = `贴目 ${game.komi}`;
  if (S.archive) {
    el("nameB").textContent = S.black || "黑方";
    el("nameW").textContent = S.white || "白方";
    el("rankB").textContent = "档案";
    el("rankW").textContent = "转播";
  } else {
    el("nameB").textContent = S.human === 1 ? "你" : "黑方";
    el("nameW").textContent = S.human === 2 ? "你" : "手谈 · 引擎";
    el("rankB").textContent = S.human === 1 ? "执黑" : "";
    el("rankW").textContent = S.human === 2 ? "执白" : "";
  }
  if (replay) el("turnText").textContent = "回放中 · 点棋盘返回当前局面";
  else el("turnText").textContent = turn === 1 ? "黑方落子" : "白方落子";
  el("btnUndo").disabled = S.busy || replay || !game.history.length;
  el("btnPass").disabled = S.busy || replay;
  el("btnPredict").disabled = S.busy || !S.persona;
  el("modeBadge").textContent = replay ? "回放" : "对弈";
  el("modeBadge").className = "tb-badge" + (replay ? " review" : "");
}

function afterChange() {
  setTurnUI();
  renderMoves();
  redraw();
  if (S.sel < 0) schedulePredict();
}

/* ---------- 落子 ---------- */
function tryPlay(x, y) {
  if (S.sel >= 0) { exitReplay(); return; }
  if (S.busy) return;
  if (game.turn !== S.human) { st("等引擎落子"); return; }
  const r = game.play(x, y);
  if (!r.ok) { st("这手不能下：" + (r.error || "非法")); return; }
  S.post = null;
  afterChange();
  engineReply();
}

async function engineReply() {
  if (game.turn === S.human) return;
  S.busy = true; thinking(true); setTurnUI();
  const t0 = performance.now();
  try {
    const j = await post("/api/ai", { moves: movesList(), size: game.size, komi: game.komi, visits: S.visits });
    const xy = fromGtp(j.move, game.size);
    if (xy) game.play(xy[0], xy[1]); else game.pass();
    const ms = Math.round(performance.now() - t0);
    st(`引擎 ${j.move} · ${j.visits} visits · ${ms} ms`);
    el("stLat").textContent = `${ms} ms`;
    el("chipEngine").className = "chip"; el("chipEngine").innerHTML = "<i></i>引擎就绪";
  } catch (e) {
    S.engineOk = false;
    el("chipEngine").className = "chip off"; el("chipEngine").innerHTML = "<i></i>引擎未就绪";
    st("引擎没应答：" + e.message);
  } finally {
    S.busy = false; thinking(false); setTurnUI();
  }
  afterChange();
}

/* ---------- 风格候选 ---------- */
let predTimer = 0;
function schedulePredict() {
  if (!S.persona) return;
  clearTimeout(predTimer);
  predTimer = setTimeout(() => predict(false), 380);
}

async function predict(force) {
  if (!S.persona) { st("先选一位棋手"); return; }
  if (S.busy && !force) return;
  const seq = ++S.predSeq;
  el("candHint").textContent = "正在按棋谱统计重排这一手…";
  try {
    const j = await post("/api/predict", {
      moves: movesList(), player: S.persona, size: game.size, komi: game.komi, top: 6,
    });
    if (seq !== S.predSeq) return;
    S.cands = j.candidates || [];
    view.cands = S.cands.map((c, i) => {
      const xy = fromGtp(c.move, game.size);
      return xy ? { x: xy[0], y: xy[1], p: c.p, rank: i + 1 } : null;
    }).filter(Boolean);
    renderCands(j);
    redraw();
    st(`候选已更新 · 第 ${j.move_number} 手`);
  } catch (e) {
    if (seq !== S.predSeq) return;
    el("cands").innerHTML = `<p class="empty">推演失败：${hesc(e.message)}</p>`;
    st("推演失败：" + e.message);
  }
}

function renderCands(j) {
  const rows = (j.candidates || []).map((c, i) => `
    <div class="cand r${i + 1}">
      <span class="rk">${i + 1}</span>
      <span class="mv">${c.move}</span>
      <span class="bar"><i style="width:${Math.max(3, c.p * 100)}%"></i></span>
      <span class="pct">${(c.p * 100).toFixed(1)}%</span>
    </div>`).join("");
  el("cands").innerHTML = rows || `<p class="empty">这一手没有可解释的候选。</p>`;
  el("candHint").textContent = `${S.persona} · 第 ${j.move_number} 手 · 权重为候选内相对占比`;

  const b = j.basis || {}, pf = j.profile || {};
  const pc = (v) => (v == null ? "—" : (v * 100).toFixed(1) + "%");
  let html = "";
  if (b.mine != null) {
    html += `<div>首选在 <b>${b.line}</b>：他 ${b.line} 占比 <b>${pc(b.mine)}</b>，全体 ${pc(b.all)}；此点前 60 手出现过 <b>${b.n_here}</b> 次。</div>`;
  }
  if (pf.n_games) {
    html += `<div>样本 <b>${pf.n_games}</b> 局 · 四线 ${pc(pf.line4)}（全体 ${pc(pf.line4_all)}）· 星位开局 ${pc(pf.star_first)}</div>`;
  }
  const fr = j.freedom || {};
  if (fr.forced) {
    html += `<div class="warn">应手已被棋盘约束：顶尖棋手邻接率 ${(fr.share * 100).toFixed(0)}%，平静局面 ${(fr.calm_share * 100).toFixed(0)}%。此处主要反映棋力。</div>`;
  }
  if (j.note) html += `<div class="dim">${j.note}</div>`;
  el("basis").innerHTML = html || `<div class="dim">基于棋谱统计的相对倾向，不代表棋手本人。</div>`;
}

/* ---------- 复盘 ---------- */
async function doPostgame() {
  if (!game.history.length) { st("先下几手再复盘"); return; }
  S.busy = true; thinking(true); st("引擎逐手复盘…");
  el("anaNote").textContent = "逐手跑引擎，手数越多越慢。";
  setTurnUI();
  try {
    const j = await post("/api/postgame", { moves: movesList(), visits: 32 });
    S.post = j;
    const lg = j.avg ? ((j.avg.B + j.avg.W) / 2) : null;
    el("sLoss").textContent = lg == null ? "—" : lg.toFixed(1);
    renderCurve();
    renderBlunders();
    const c = j.curve && j.curve.length ? j.curve[j.curve.length - 1].w : null;
    const last = j.moves && j.moves.length ? j.moves[j.moves.length - 1] : null;
    el("sWin").textContent = c == null ? "—" : c.toFixed(1) + "%";
    el("sLead").textContent = last && last.lead != null ? (last.lead > 0 ? "+" : "") + last.lead.toFixed(1) : "—";
    el("curveMeta").textContent = `${j.plies} 手 · ${j.visits} visits · ${Math.round(j.seconds)}s`;
    el("anaNote").textContent = j.note || "";
    st("复盘完成");
  } catch (e) {
    st("复盘失败：" + e.message);
    el("anaNote").textContent = e.message;
  } finally {
    S.busy = false; thinking(false); setTurnUI();
  }
  renderMoves();
}

function renderCurve() {
  const cv = el("curve");
  const dpr = window.devicePixelRatio || 1;
  const w = cv.clientWidth, h = 132;
  cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const pad = { l: 30, r: 8, t: 8, b: 18 };
  const pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
  const data = (S.post && S.post.curve) || [];

  g.strokeStyle = "#2c3038"; g.lineWidth = 1;
  for (const p of [0, 25, 50, 75, 100]) {
    const y = pad.t + ph * (1 - p / 100);
    g.beginPath(); g.moveTo(pad.l, y); g.lineTo(w - pad.r, y); g.stroke();
    g.fillStyle = "#6f7680"; g.font = "10px ui-monospace,monospace"; g.textAlign = "right";
    g.fillText(p + "", pad.l - 5, y + 3);
  }
  g.strokeStyle = "#5c6472"; g.setLineDash([3, 3]);
  g.beginPath(); g.moveTo(pad.l, pad.t + ph / 2); g.lineTo(w - pad.r, pad.t + ph / 2); g.stroke();
  g.setLineDash([]);

  if (data.length) {
    const n = data.length;
    const X = (i) => pad.l + (n <= 1 ? 0 : (i / (n - 1)) * pw);
    const Y = (v) => pad.t + ph * (1 - v / 100);
    g.beginPath(); g.moveTo(X(0), Y(50));
    data.forEach((d, i) => g.lineTo(X(i), Y(d.w)));
    g.lineTo(X(n - 1), pad.t + ph); g.lineTo(X(0), pad.t + ph); g.closePath();
    const grd = g.createLinearGradient(0, pad.t, 0, pad.t + ph);
    grd.addColorStop(0, "rgba(200,161,94,.28)"); grd.addColorStop(1, "rgba(200,161,94,0)");
    g.fillStyle = grd; g.fill();

    g.beginPath();
    data.forEach((d, i) => (i ? g.lineTo(X(i), Y(d.w)) : g.moveTo(X(i), Y(d.w))));
    g.strokeStyle = "#d8b877"; g.lineWidth = 1.7; g.lineJoin = "round"; g.stroke();

    const k = S.sel >= 0 ? Math.min(S.sel, n) - 1 : n - 1;
    if (k >= 0 && k < n) {
      g.fillStyle = "#f0e2c2";
      g.beginPath(); g.arc(X(k), Y(data[k].w), 3, 0, Math.PI * 2); g.fill();
    }
  } else {
    g.fillStyle = "#6f7680"; g.font = "11px sans-serif"; g.textAlign = "center";
    g.fillText("尚无曲线", pad.l + pw / 2, pad.t + ph / 2);
  }
  cv._map = { pad, pw, n: data.length };
}

function renderBlunders() {
  const p = S.post;
  if (!p) {
    el("blunders").innerHTML = `<p class="empty">点「复盘」，看这盘棋掉分最多的是哪几手。</p>`;
    el("blunderMeta").textContent = "";
    return;
  }
  const list = (p && p.blunders) || [];
  if (!list.length) {
    el("blunders").innerHTML = `<p class="empty">这盘没有明显失着。</p>`;
    el("blunderMeta").textContent = "";
    return;
  }
  el("blunderMeta").textContent = `掉分最多 ${list.length} 手`;
  el("blunders").innerHTML = list.map((b) => `
    <div class="blunder ${b.loss < 12 ? "small" : ""}" data-ply="${b.ply}">
      <span class="ply">#${b.ply}</span>
      <span class="mv">${b.color === "B" ? "黑" : "白"} ${b.move}<span class="dim"> · 引擎 ${b.best}</span></span>
      <span class="loss">−${b.loss.toFixed(1)}</span>
    </div>`).join("");
}

/* ---------- 回放 ---------- */
function showPly(k) {
  const n = game.history.length;
  k = Math.max(0, Math.min(k, n));
  const tmp = new GoGame(game.size);
  tmp.komi = game.komi;
  for (const m of game.history.slice(0, k)) {
    tmp.turn = m.color;
    if (m.x === null) tmp.pass(); else tmp.play(m.x, m.y);
  }
  view.game = tmp;
  view.cands = [];
  S.sel = k;
  if (S.post && S.post.curve && S.post.curve.length) {
    const cv = S.post.curve[Math.min(k, S.post.curve.length - 1)];
    el("sWin").textContent = cv && cv.w != null ? cv.w.toFixed(1) + "%" : "—";
    const row = (S.post.moves || []).find((r) => r.ply === k);
    el("sLead").textContent = row && row.lead != null ? (row.lead > 0 ? "+" : "") + row.lead.toFixed(1) : "—";
  }
  setTurnUI(); renderMoves(); redraw(); renderCurve();
}
function exitReplay() {
  view.game = game;
  S.sel = -1;
  view.cands = [];
  setTurnUI(); renderMoves(); redraw(); renderCurve(); schedulePredict();
}

/* ---------- 记录 ---------- */
function renderMoves() {
  const h = game.history;
  if (!h.length) {
    el("movelist").innerHTML = `<p class="empty">对弈记录会出现在这里；在上方选择棋谱可逐步回放。</p>`;
    return;
  }
  const byPly = {};
  ((S.post && S.post.moves) || []).forEach((r) => (byPly[r.ply] = r));
  const rows = h.map((m, i) => {
    const r = byPly[i + 1];
    const tag = r && r.loss > 6 ? `−${r.loss.toFixed(1)}` : (r && r.rank ? `第${r.rank}选` : "");
    return `<div class="mrow ${S.sel === i + 1 ? "on" : ""}" data-ply="${i + 1}">
      <span class="no">${i + 1}</span>
      <span class="st ${m.color === 2 ? "w" : ""}"></span>
      <span class="mv">${m.x === null ? "停一手" : gtpName(m.x, m.y, game.size)}</span>
      <span class="tag ${tag.startsWith("−") ? "bad" : ""}">${tag}</span>
    </div>`;
  }).reverse().join("");
  el("movelist").innerHTML = rows;
}

/* ---------- 载入档案棋谱 ---------- */
async function loadPlayers() {
  try {
    let rows = [];
    try {
      const lib = await get("/api/library");
      rows = (lib.items || []).map((p) => ({ name: p.name, cn: p.cn, n: p.n_games }));
    } catch (e) { /* 退回特征表 */ }
    if (!rows.length) {
      const j = await get("/api/players");
      rows = (j.players || []).map((p) => ({ name: p.name, cn: "", n: p.n_games }));
    }
    rows.sort((a, b) => (b.n || 0) - (a.n || 0));
    el("persona").innerHTML = `<option value="">选择棋手…</option>` +
      rows.map((p) => `<option value="${p.name}">${p.cn ? p.cn + " · " : ""}${p.name}（${p.n || 0} 局）</option>`).join("");
  } catch (e) { st("棋手表加载失败：" + e.message); }
}

async function loadGameList(name) {
  const pick = el("gamePick");
  pick.innerHTML = `<option value="">载入档案棋谱…</option>`;
  if (!name) return;
  try {
    const j = await get(`/api/games?player=${encodeURIComponent(name)}&limit=40`);
    S.games = j.games || [];
    pick.innerHTML += S.games.map((g) =>
      `<option value="${g.id}">${g.date || "?"} ${g.event || ""} ${short(g.black)}–${short(g.white)}</option>`).join("");
  } catch (e) { st("棋谱列表失败：" + e.message); }
}
const short = (n) => (n ? String(n).replace(/\s*\(.*\)$/, "") : "?");

async function loadGame(id) {
  if (!id) return;
  S.busy = true; setTurnUI(); st("载入棋谱…");
  try {
    const j = await get(`/api/moves?id=${encodeURIComponent(id)}`);
    game.reset();
    game.komi = komiOf(j.komi);
    S.black = j.black; S.white = j.white;
    for (const s of j.moves) {
      const xy = fromGtp(s, game.size);
      if (xy) game.play(xy[0], xy[1]); else game.pass();
    }
    S.archive = true; S.post = null; S.sel = -1; view.game = game;
    renderCurve(); renderBlunders();
    el("sWin").textContent = "—"; el("sLoss").textContent = "—"; el("sLead").textContent = "—";
    el("curveMeta").textContent = "点「复盘」跑引擎";
    el("anaNote").textContent = `${j.black} vs ${j.white} · ${j.date || ""} · ${j.event || ""} · 共 ${j.n} 手`;
    st(`已载入 ${j.n} 手`);
    afterChange();
    showPly(j.moves.length);
  } catch (e) {
    st("载入失败：" + e.message);
  } finally {
    S.busy = false; setTurnUI();
  }
}

/* ---------- SGF ---------- */
function sgfPoint(x, y) {
  return String.fromCharCode(97 + x) + String.fromCharCode(97 + y);
}
function saveSgf() {
  const N = game.size;
  const esc = (s) => String(s || "").replace(/[\\\]]/g, "\\$&");
  let s = `(;GM[1]FF[4]CA[UTF-8]AP[手谈:0.6]SZ[${N}]KM[${game.komi}]RU[Chinese]`;
  s += `PB[${esc("你")}]PW[${esc("手谈·引擎")}]`;
  const tag = S.post && S.post.turns ? "" : "";
  game.history.forEach((m, i) => {
    const c = m.color === 1 ? "B" : "W";
    s += `;${c}[${m.x === null ? "" : sgfPoint(m.x, m.y)}]`;
  });
  s += ")";
  const blob = new Blob([s], { type: "application/x-go-sgf" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `手谈-${new Date().toISOString().slice(0, 10)}.sgf`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  st("已存 SGF");
  void tag;
}

/* ---------- 菜单 ---------- */
const MENUS = {
  file: [["存为 SGF", saveSgf], ["载入档案棋谱", () => switchTab("log")], ["——", null], ["退出", () => window.close()]],
  game: [["悔棋（撤两手）", undoPair], ["停一手", () => doPass()], ["重开一局", newGame], ["——", null],
         ["执黑", () => setHuman(1)], ["执白", () => setHuman(2)]],
  ana: [["他会怎么下", () => predict(true)], ["引擎复盘整盘", doPostgame], ["清空候选", () => { view.cands = []; S.cands = []; renderCands({}); redraw(); }]],
  view: [["显示坐标", () => { view.showCoords = !view.showCoords; redraw(); }], ["切换分析/候选", () => switchTab(el("tabNext") ? "cand" : "ana")]],
  help: [["快捷键与说明", showAbout]],
};

function openMenu(key, anchor) {
  closeMenu();
  const box = document.createElement("div");
  box.className = "menu-pop";
  box.innerHTML = (MENUS[key] || []).map(([label], i) =>
    label === "——" ? `<div class="menu-sep"></div>` : `<div class="menu-item" data-i="${i}">${label}</div>`).join("");
  document.body.appendChild(box);
  const r = anchor.getBoundingClientRect();
  box.style.left = Math.round(r.left) + "px";
  box.style.top = Math.round(r.bottom + 2) + "px";
  box.addEventListener("click", (e) => {
    const it = e.target.closest(".menu-item");
    if (!it) return;
    const fn = (MENUS[key][+it.dataset.i] || [])[1];
    closeMenu();
    if (fn) fn();
  });
  document.querySelectorAll(".mb").forEach((b) => b.classList.toggle("open", b.dataset.menu === key));
  setTimeout(() => document.addEventListener("mousedown", outside), 0);
}
function outside(e) {
  if (!e.target.closest(".menu-pop") && !e.target.closest(".mb")) closeMenu();
}
function closeMenu() {
  document.querySelectorAll(".menu-pop").forEach((n) => n.remove());
  document.querySelectorAll(".mb").forEach((b) => b.classList.remove("open"));
  document.removeEventListener("mousedown", outside);
}

/* ---------- 操作 ---------- */
function undoPair() {
  if (!game.history.length) return;
  if (S.sel >= 0) return exitReplay();
  game.undo();
  if (game.history.length && game.turn !== S.human) game.undo();
  S.post = null;
  afterChange();
  st("已悔棋");
}
function doPass() {
  if (S.sel >= 0) return exitReplay();
  game.pass();
  afterChange();
  engineReply();
}
function newGame() {
  S.archive = false;
  game.reset();
  game.komi = 7.5;
  S.post = null; S.sel = -1; view.game = game; view.cands = [];
  renderCurve(); renderBlunders(); renderMoves();
  el("sWin").textContent = "—"; el("sLoss").textContent = "—"; el("sLead").textContent = "—";
  el("curveMeta").textContent = "引擎复盘后出现";
  setTurnUI(); redraw();
  if (game.turn !== S.human) engineReply();
  st("新的一局");
}
function setHuman(c) {
  S.human = c;
  newGame();
}
function switchTab(name) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.dataset.tab === name));
  document.querySelectorAll(".pane").forEach((p) => p.classList.toggle("on", p.dataset.pane === name));
}

function showAbout() {
  el("sheet").innerHTML = `
    <h2>手谈 · 风格棋室</h2>
    <p>对弈引擎为 <b>KataGo</b>（b18c384，本地 GPU）；棋风候选来自 64,437 局档案的统计倾向，
       复盘曲线是引擎逐手胜率。<b>「某棋手会怎么下」是统计模拟，不是该棋手本人的选择。</b></p>
    <p>快捷键：<span class="kbd">U</span> 悔棋　<span class="kbd">P</span> 候选　
       <span class="kbd">R</span> 复盘　<span class="kbd">←</span><span class="kbd">→</span> 回放　
       <span class="kbd">Esc</span> 回到当前</p>
    <div class="closeRow"><button class="ghost" id="sheetClose">知道了</button></div>`;
  el("overlay").hidden = false;
  el("sheetClose").onclick = () => (el("overlay").hidden = true);
}

/* ---------- 事件 ---------- */
el("board").addEventListener("click", (e) => {
  const p = view.hit(e.clientX, e.clientY);
  if (p) tryPlay(p[0], p[1]);
});
el("board").addEventListener("mousemove", (e) => {
  const p = view.hit(e.clientX, e.clientY);
  const same = (view.hover && p && view.hover[0] === p[0] && view.hover[1] === p[1]) || (!view.hover && !p);
  if (!same) { view.hover = p; redraw(); }
});
el("board").addEventListener("mouseleave", () => { view.hover = null; redraw(); });

el("btnUndo").onclick = undoPair;
el("btnPass").onclick = doPass;
el("btnPredict").onclick = () => predict(true);
el("btnReview").onclick = doPostgame;
el("btnSgf").onclick = saveSgf;
el("btnAsk").onclick = () => predict(true);
el("btnLoad").onclick = () => loadGame(el("gamePick").value);

el("persona").addEventListener("change", (e) => {
  S.persona = e.target.value;
  setTurnUI();
  loadGameList(S.persona);
  if (S.persona) predict(false);
  else { view.cands = []; redraw(); }
});

document.querySelectorAll(".tab").forEach((t) => (t.onclick = () => switchTab(t.dataset.tab)));
document.querySelectorAll(".railbtn").forEach((b) => {
  b.onclick = () => {
    document.querySelectorAll(".railbtn").forEach((x) => x.classList.remove("on"));
    b.classList.add("on");
    const v = b.dataset.view;
    if (v === "review") { switchTab("ana"); doPostgame(); }
    else if (v === "library") window.open("/players", "_blank");
    else if (v === "about") showAbout();
    else switchTab("ana");
  };
});
document.querySelectorAll(".mb").forEach((b) => (b.onclick = (e) => openMenu(b.dataset.menu, b)));

el("blunders").addEventListener("click", (e) => {
  const row = e.target.closest(".blunder");
  if (row) showPly(+row.dataset.ply);
});
el("movelist").addEventListener("click", (e) => {
  const row = e.target.closest(".mrow");
  if (row) showPly(+row.dataset.ply);
});
el("curve").addEventListener("click", (e) => {
  const m = el("curve")._map;
  if (!m || !m.n) return;
  const r = el("curve").getBoundingClientRect();
  const x = e.clientX - r.left - m.pad.l;
  const k = Math.round((x / m.pw) * (m.n - 1));
  showPly(k + 1);
});

document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "SELECT" || e.target.tagName === "INPUT") return;
  const n = game.history.length;
  if (e.key === "Escape") return exitReplay();
  if (e.key === "ArrowLeft") return showPly((S.sel < 0 ? n : S.sel) - 1);
  if (e.key === "ArrowRight") return showPly((S.sel < 0 ? 0 : S.sel) + 1);
  const k = e.key.toLowerCase();
  if (k === "u") undoPair();
  else if (k === "p") predict(true);
  else if (k === "r") doPostgame();
});

el("tbMax").onclick = () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen && document.documentElement.requestFullscreen();
};
el("tbClose").onclick = () => window.close();
el("overlay").addEventListener("click", (e) => { if (e.target === el("overlay")) el("overlay").hidden = true; });

window.addEventListener("resize", () => { redraw(); renderCurve(); });

/* ---------- 启动 ---------- */
(async function init() {
  view.layout(); redraw();
  setTurnUI();
  renderCurve();
  await loadPlayers();
  st("就绪 · 选一位棋手，或直接落子对弈");
  const opts = Array.from(el("persona").options).filter((o) => o.value);
  const seed = (opts.find((o) => /申真谞/.test(o.textContent)) || opts[0]);
  if (seed) {
    el("persona").value = seed.value;
    S.persona = seed.value;
    loadGameList(seed.value);
    setTimeout(() => predict(false), 600);
  }
  setTurnUI();
  const m = location.hash.match(/(?:#|&)(?:g|game)=([A-Za-z0-9]+)/);
  const tab = (location.hash.match(/tab=(\w+)/) || [])[1];
  const t = (location.hash.match(/t=(\w+)/) || [])[1];
  if (m) await loadGame(m[1]);
  if (tab) switchTab(tab);
  if (t === "review") setTimeout(doPostgame, 200);
})();
