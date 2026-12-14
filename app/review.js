/*
 * 复盘室：选局 → 服务端逐手分析 → 本地回放 */
const hesc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const komiOf = (v) => (v === null || v === undefined || v === "" || isNaN(+v)) ? 7.5 : +v;
const $ = id => document.getElementById(id);
const SIZE = 19;
const game = new GoGame(SIZE);
const view = new BoardView($("board"), game);

const state = {
  moves: [], n: 0, own: 0, color: "B", step: 0,
  timer: null, loading: false, summary: null, filterDev: false,
};

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error("HTTP " + r.status);
  return r.json();
}

/* ---------- 深链：review.html?player=&game=&step=&cmp= ---------- */
const QS0 = new URLSearchParams(location.search);   // 快照：syncUrl 会改写地址栏
function qs(k) {
  const v = QS0.get(k);
  return v ? v : "";
}

/* ---------- 选局 ---------- */
async function boot() {
  const data = await api("/api/players");
  const sel = $("player");
  sel.innerHTML = "";
  for (const p of data.players) {
    const o = document.createElement("option");
    o.value = p.name;
    o.textContent = p.name;
    sel.appendChild(o);
  }
  const prefer = data.players.find(p => p.name === "Lee Sedol") || data.players[0];
  if (prefer) sel.value = prefer.name;
  let wantPlayer = qs("player");
  let wantGame = qs("game") || qs("id");   // ?id= 与 ?game= 等价，缺棋手名就向服务端反查
  if (wantGame && !wantPlayer) {
    try {
      const gm = await api("/api/game?id=" + encodeURIComponent(wantGame));
      if (!gm.player) {
        $("gmeta").textContent = gm.err || "找不到这局棋。";
        return;
      }
      wantPlayer = gm.player;
      wantGame = gm.id;
      if (![...sel.options].some(o => o.value === wantPlayer)) {
        const o = document.createElement("option");
        o.value = wantPlayer; o.textContent = wantPlayer;
        sel.appendChild(o);
      }
    } catch (e) {
      $("gmeta").textContent = "深链解析失败：" + e.message;
      return;
    }
  }
  if (wantPlayer && [...sel.options].some(o => o.value === wantPlayer)) sel.value = wantPlayer;
  const rawStep = qs("step");                      // 缺省 = 走到终局；step=0 表示开局
  const wantStep = rawStep === null ? -1 : (parseInt(rawStep, 10) || 0);
  const wantCmp = qs("cmp");

  fillCompare(sel.value);
  sel.onchange = () => { loadGames(sel.value); fillCompare(sel.value); };
  await loadGames(sel.value, wantGame);
  if (wantCmp && [...$("cmpPlayer").options].some(o => o.value === wantCmp)) {
    $("cmpPlayer").value = wantCmp;
  }
  if (qs("dev") === "1") { $("onlyDev").checked = true; state.filterDev = true; renderList(); }
  if (wantStep >= 0) jump(Math.min(wantStep, state.moves.length));
}

async function loadGames(name, wantGame) {
  const gs = $("game");
  gs.innerHTML = "";
  $("gmeta").textContent = "载入对局…";
  const data = await api("/api/games?player=" + encodeURIComponent(name));
  if (!data.games.length) {
    $("gmeta").textContent = data.n_all
      ? `档案里有 ${data.n_all} 局，但没有 100–420 手且日期可识别的对局可复盘。`
      : "这位棋手没有可复盘的存档对局。";
    return;
  }
  $("gmeta").textContent = `可选 ${data.n} 局` +
    (data.n_all && data.n_all !== data.n ? ` · 档案共 ${data.n_all} 局` : "") + "，选一局开始。";
  for (const g of data.games) {
    const isBlack = g.black === name;
    const o = document.createElement("option");
    o.value = g.id;
    o.textContent = `${g.date} · ${isBlack ? "执黑" : "执白"} vs ${isBlack ? g.white : g.black}`;
    o.dataset.meta = JSON.stringify(Object.assign({}, g, {
      color: isBlack ? "B" : "W",
      opp: isBlack ? g.white : g.black,
    }));
    gs.appendChild(o);
  }
  if (wantGame) {
    // 深链指定的局可能不在最近 30 局里，单独补一条
    if (![...gs.options].some(o => o.value === String(wantGame))) {
      try {
        const gm = await api("/api/game?id=" + encodeURIComponent(wantGame));
        if (gm && gm.id) {
          const isB = gm.black === name;
          const o = document.createElement("option");
          o.value = gm.id;
          o.textContent = `${gm.date} · ${isB ? "执黑" : "执白"} vs ${isB ? gm.white : gm.black}`;
          o.dataset.meta = JSON.stringify(Object.assign({}, gm, {
            color: isB ? "B" : "W", opp: isB ? gm.white : gm.black,
          }));
          gs.appendChild(o);
        }
      } catch (e) { /* 下面统一提示 */ }
    }
    if ([...gs.options].some(o => o.value === String(wantGame))) gs.value = String(wantGame);
    else {
      $("gmeta").textContent = "这局不在可复盘范围（手数 100–420、日期可识别），或不在该棋手名下。";
      return;
    }
  }
  gs.onchange = () => loadReview();
  await loadReview();
}

async function loadReview() {
  if (state.timer) stop();
  const opt = $("game").selectedOptions[0];
  if (!opt) return;
  const meta = JSON.parse(opt.dataset.meta);
  const player = $("player").value;

  state.loading = true;
  const komiTxt = (meta.komi === null || meta.komi === undefined)
    ? "贴目 未记录（按 7.5 估算）" : `贴目 ${meta.komi}`;
  $("gmeta").textContent = `${meta.event || "对局"} · ${meta.moves} 手 · ${komiTxt} · ${meta.result || "?"}`;
  $("summary").innerHTML = `<p class="empty">正在分析 ${meta.moves} 手（约 ${(meta.moves * 0.022).toFixed(0)} 秒）…</p>`;
  $("moveList").innerHTML = `<p class="empty">分析中…</p>`;

  let r;
  try {
    r = await api("/api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: meta.id, player }),
    });
  } catch (e) {
    $("summary").innerHTML = `<p class="empty">分析失败：${hesc(e.message)}</p>`;
    state.loading = false;
    return;
  }
  if (r.error) {
    $("summary").innerHTML = `<p class="empty">${hesc(r.error)}</p>`;
    state.loading = false;
    return;
  }

  state.moves = r.moves;
  state.n = r.summary.n;
  state.own = r.summary.n_own;
  state.color = r.summary.color;
  state.komi = komiOf(meta.komi);
  state.summary = r.summary;
  state.loading = false;

  renderSummary(r.summary, meta, player);
  renderList();
  jump(r.moves.length);
  if (QS0.get("pg") === "1") setTimeout(() => { const b = $("engineReview"); if (b && !b.disabled) b.click(); }, 900);
}

/* ---------- 概览 ---------- */
function pct(v) { return (v * 100).toFixed(1) + "%"; }

function renderSummary(s, meta, player) {
  const hasP = s.has_profile !== false && s.player_hit1 !== null && s.player_hit1 !== undefined;
  const better = s.hit1 - (hasP ? s.player_hit1 : s.hit1);
  const sign = better >= 0 ? "+" : "−";
  const devs = (s.dev || []).slice(0, 3);
  const baseLine = hasP
    ? `他自己在 ${s.n_own} 手里的平均命中 ${pct(s.player_hit1)}，本局${better >= 0 ? "高于" : "低于"}其均值 ${sign}${(Math.abs(better) * 100).toFixed(1)}pp；全体棋手平均 ${pct(s.pop_hit1)}。`
    : `这位棋手不在风格模型名单（档案里有名，但可用的典型着法样本不够），所以没有个人基线可比较；全体棋手平均 ${pct(s.pop_hit1)}。`;
  $("summary").innerHTML = `
    <div class="rv-kpi">
      <div class="kpi"><b>${pct(s.hit1)}</b><span>AI 首选命中</span></div>
      <div class="kpi"><b>${s.mean_rank.toFixed(2)}</b><span>平均名次</span></div>
      <div class="kpi"><b>×${s.human_mean.toFixed(2)}</b><span>人味均值</span></div>
    </div>
    <p class="rv-note">${baseLine}</p>
    <h3 class="rv-sub">最大偏离</h3>
    <ul class="rv-dev">${devs.map(d => `
      <li><span class="dv-t">第 ${d.t} 手</span><span class="dv-mv">${d.move}</span>
      <span class="dv-rk">AI 第 ${d.rank} 位</span><span class="dv-b">AI 首选 ${d.best}</span></li>`).join("")}
    </ul>
    <p class="rv-note">偏离是"这手不像引擎首选"，不代表失误——棋手风格常在这里显形。</p>`;
}

/* ---------- 换人下：同一局面多位棋手 ---------- */
const CMPC = ["#1d5c68", "#a8452f"];
let cmpSeq = 0, cmpTimer = null;

function fillCompare(me) {
  const sel = $("cmpPlayer");
  const keep = sel.value;
  sel.innerHTML = "";
  const off = document.createElement("option");
  off.value = ""; off.textContent = "— 不对比 —";
  sel.appendChild(off);
  for (const o of $("player").options) {
    if (!o.value || o.value === me) continue;
    const c = document.createElement("option");
    c.value = o.value; c.textContent = o.value;
    sel.appendChild(c);
  }
  if ([...sel.options].some(o => o.value === keep)) sel.value = keep;
  sel.onchange = () => scheduleCompare();
}

function scheduleCompare() {
  clearTimeout(cmpTimer);
  view.cmp = [];
  const other = $("cmpPlayer").value;
  if (!other) {
    $("cmpOut").innerHTML = `<p class="empty">走到任意一手，看别人在这个局面会下在哪。</p>`;
    view.draw();
    return;
  }
  cmpTimer = setTimeout(runCompare, 240);
}

async function runCompare() {
  const other = $("cmpPlayer").value;
  const me = $("player").value;
  if (!other || !state.moves.length) return;
  const seq = ++cmpSeq;
  const step = state.step;
  const moves = state.moves.slice(0, step).map(m => [m.color, m.move]);
  $("cmpOut").innerHTML = `<p class="empty">计算中…</p>`;
  let r;
  try {
    r = await api("/api/compare", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ moves, players: [me, other], top: 2, size: SIZE }),
    });
  } catch (e) {
    if (seq === cmpSeq) $("cmpOut").innerHTML = `<p class="empty">失败：${hesc(e.message)}</p>`;
    return;
  }
  if (seq !== cmpSeq || step !== state.step) return;   // 已经翻到别的手了
  if (r.error) { $("cmpOut").innerHTML = `<p class="empty">${hesc(r.error)}</p>`; return; }
  renderCompare(r, step);
}

function renderCompare(r, step) {
  const actual = state.moves[step] || null;
  const side = r.color === "B" ? "黑" : "白";
  const head = actual
    ? `第 ${r.move_number} 手 · ${side}方 · 实战 <b>${actual.move}</b>` +
      (actual.rank ? `（AI 第 ${actual.rank} 位）` : "")
    : `第 ${r.move_number} 手 · ${side}方 · 已到终局`;

  const ok = r.items.filter(x => !x.error);
  const fades = ok.map(it => (it.basis && it.basis.fade) || 0);
  const styleOff = ok.length > 1 && Math.max(0, ...fades) < 0.15;
  view.cmp = ok.slice(0, 2).map((it, i) => {
    const c = it.candidates && it.candidates[0];
    const xy = c ? fromGtp(c.move, SIZE) : null;
    return xy ? { x: xy[0], y: xy[1], color: CMPC[i % 2] } : null;
  }).filter(Boolean);
  view.draw();

  const rows = r.items.map((it, i) => {
    const tag = i === 0 ? "本手" : "对比";
    if (it.error) {
      return `<div class="c2-row"><span class="sw" style="background:${CMPC[i % 2]}"></span>
        <span class="nm">${it.player}<em>${tag}</em></span>
        <span class="c2-err">${it.error}</span></div>`;
    }
    const chips = (it.candidates || []).slice(0, 2).map(c =>
      `<span class="c2-ch"><b>${c.move}</b>${(c.p * 100).toFixed(1)}%</span>`).join("");
    const off = (!styleOff && ((it.basis && it.basis.fade) || 0) < 0.15)
      ? `<em class="c2-off">无个人信号</em>` : "";
    return `<div class="c2-row"><span class="sw" style="background:${CMPC[i % 2]}"></span>
      <span class="nm">${it.player}<em>${tag}</em>${off}</span>${chips}</div>`;
  }).join("");

  const headFlag = styleOff ? ` <em class="c2-off">无个人信号</em>` : "";
  const note = styleOff
    ? "这一手在棋风样本覆盖之外（棋风只在布局阶段有据可依），两人都退回 AI 原序，所以数字相同——"
      + "不代表两人真会下同一手。"
    : "两人概率各自归一，不能跨人相加；棋盘上的色环是各自首选。统计风格模拟，非棋手本人。";
  $("cmpOut").innerHTML = `<p class="c2-head">${head}${headFlag}</p>${rows}
    <p class="c2-note">${note}</p>`;
}

/* ---------- 手顺表 ---------- */
function renderList() {
  const box = $("moveList");
  box.innerHTML = "";
  const rows = state.filterDev ? state.moves.filter(m => m.rank >= 10) : state.moves;
  if (!rows.length) {
    $("moveList").innerHTML = `<p class="empty">本局没有偏离到第 10 位以后的手。</p>`;
    return;
  }
  const frag = document.createDocumentFragment();
  for (const m of rows) {
    const row = document.createElement("div");
    row.className = "rv-row" + (m.color === state.color ? " own" : "");
    if (m.rank >= 10) row.classList.add("dev");
    if (m.rank <= 3) row.classList.add("hit");
    row.dataset.t = m.t;
    const human = m.human || 1;
    row.innerHTML = `
      <span class="rv-t">${m.t}</span>
      <span class="rv-c ${m.color === "B" ? "b" : "w"}"></span>
      <span class="rv-mv">${m.move}</span>
      <span class="rv-rk">${m.rank === 1 ? "首选" : "#" + m.rank}</span>
      <span class="rv-bar"><i style="width:${Math.min(100, human * 33).toFixed(0)}%"></i></span>`;
    row.onclick = () => jump(m.t);
    frag.appendChild(row);
  }
  box.appendChild(frag);
  box.scrollTop = 0;
}

/* ---------- 回放 ---------- */
function replayTo(n) {
  game.reset();
  for (let i = 0; i < n; i++) {
    const mv = state.moves[i];
    if (!mv) break;
    if (mv.move === "pass") { game.turn = 3 - game.turn; continue; }
    const xy = fromGtp(mv.move, SIZE);
    if (!xy) continue;
    const res = game.play(xy[0], xy[1]);
    if (!res.ok) game.turn = 3 - game.turn;   // 罕见：ko 复核冲突时跳过该手并换手
  }
  view.cands = [];
  view.draw();
}

/* ---------- 这一手：实际 / 引擎首选 / 棋风首选 ---------- */
const TRIC = new Map();            // "player|n" -> Promise<响应>
let triSeq = 0;                    // 防串号：切走后旧响应不许写入新面板

function triStyle(player, n) {
  const key = `${player}|${n}`;
  if (TRIC.has(key)) return TRIC.get(key);
  const moves = state.moves.slice(0, n - 1).map(x => x.move);
  const pr = api("/api/predict", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ moves, player, top: 3, size: SIZE, komi: komiOf(state.komi) }),
  }).catch(() => null);
  TRIC.set(key, pr);
  return pr;
}

function renderTri(n) {
  const box = $("tri");
  $("tri-when").textContent = n ? `第 ${n} 手` : "";
  if (!n || !state.moves.length) {
    box.innerHTML = `<p class="empty">走到某一手，看「实际 / 引擎 / 棋风」三个答案。</p>`;
    return;
  }
  const m = state.moves[n - 1];
  const mine = m.color === state.color;
  const eng = m.best || "—";
  box.innerHTML = `
    <div class="tri-row"><span class="tri-k">实际</span>
      <span class="tri-v mono">${m.move}</span>
      <span class="tri-n">${m.rank === 1 ? "引擎排序第一" : `引擎排序第 ${m.rank} 位`} · ${mine ? "本人" : "对手"}</span></div>
    <div class="tri-row"><span class="tri-k">引擎</span>
      <span class="tri-v mono">${eng}</span>
      <span class="tri-n">${m.move === eng ? "与实际一致" : "引擎首选"}</span></div>
    <div class="tri-row" id="triStyleRow"><span class="tri-k">棋风</span>
      <span class="tri-v mono">…</span>
      <span class="tri-n">${mine ? "正在算" : "对手的手，不算"}</span></div>
    <p class="tri-verdict" id="triVerdict"></p>`;
  if (!mine) {
    $("triVerdict").textContent = "这一手是对手下的；棋风模型只回答「这位棋手会怎么下」。";
    return;
  }
  const seq = ++triSeq;
  triStyle($("player").value, n).then(r => {
    if (seq !== triSeq) return;             // 期间已切到别的手
    const row = $("triStyleRow");
    if (!row) return;
    if (!r || r.error || !(r.candidates || []).length) {
      row.querySelector(".tri-v").textContent = "—";
      row.querySelector(".tri-n").textContent = (r && r.error) || "无结果";
      return;
    }
    const c = r.candidates[0];
    row.querySelector(".tri-v").textContent = c.move;
    row.querySelector(".tri-n").textContent =
      `p ${(c.p * 100).toFixed(1)}% · 他历史首选 ${(r.profile.hit1 * 100).toFixed(0)}%`;
    const v = $("triVerdict");
    if (!v) return;
    if (m.move === c.move) v.textContent = "棋风模型站在这边——这一手正是他的习惯。";
    else if (eng === c.move) v.textContent = `引擎和棋风都指向 ${c.move}，实际没下。`;
    else if (m.move === eng) v.textContent = "引擎认同、棋风不认：这是棋力，不是习惯。";
    else v.textContent = "三个答案各不相同：实际、引擎、棋风各说各的。";
  });
}

function jump(n) {
  n = Math.max(0, Math.min(state.moves.length, n));
  state.step = n;
  replayTo(n);
  $("turnstate").textContent = n === 0 ? "开局" : `第 ${n} 手 · ${state.moves[n - 1].move}`;
  const tail = state.moves.slice(Math.max(0, n - 8), n).map(m => `${m.t} ${m.move}`).join(" · ");
  $("record").textContent = n === 0 ? "空枰" : (tail || "");
  scheduleCompare();
  renderTri(n);
  syncUrl();
  const cur = document.querySelector(`.rv-row[data-t="${n}"]`);
  document.querySelectorAll(".rv-row.on").forEach(el => el.classList.remove("on"));
  if (cur) {
    cur.classList.add("on");
    const box = $("moveList");
    const r = cur.getBoundingClientRect(), b = box.getBoundingClientRect();
    if (r.top < b.top || r.bottom > b.bottom) box.scrollTop += r.top - b.top - box.clientHeight / 2;
  }
}

function step(d) { jump(state.step + d); }

function syncUrl() {
  const q = new URLSearchParams();
  q.set("player", $("player").value || "");
  const g = $("game").selectedOptions[0];
  if (g) q.set("game", g.value);
  q.set("step", state.step);                       // 0 也写，分享“开局”不丢
  if (state.filterDev) q.set("dev", "1");
  if ($("cmpPlayer").value) q.set("cmp", $("cmpPlayer").value);
  try { history.replaceState(null, "", "?" + q.toString()); } catch (e) { /* file:// 下忽略 */ }
}

function play() {
  if (state.timer) { stop(); return; }
  $("play").textContent = "⏸ 暂停";
  state.timer = setInterval(() => {
    if (state.step >= state.moves.length) { stop(); return; }
    step(1);
  }, 420);
}

function stop() {
  if (state.timer) clearInterval(state.timer);
  state.timer = null;
  $("play").textContent = "▶ 播放";
}

/* ---------- 事件 ---------- */
$("first").onclick = () => { stop(); jump(0); };
$("prev").onclick = () => { stop(); step(-1); };
$("next").onclick = () => { stop(); step(1); };
$("last").onclick = () => { stop(); jump(state.moves.length); };
$("play").onclick = play;

/* 引擎复盘：整盘逐手胜率（黑方视角），与分析用的策略查询是两件事 */
$("engineReview").onclick = async () => {
  const opt = $("game").selectedOptions[0];
  if (!opt) return;
  const meta = JSON.parse(opt.dataset.meta);
  const btn = $("engineReview");
  if (btn.disabled) return;
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = "复盘…";
  try {
    const d = await api("/api/postgame", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: meta.id, visits: 30 }),
    });
    if (d.error) {
      $("summary").insertAdjacentHTML("afterbegin", `<p class="empty">复盘失败：${d.error}</p>`);
    } else {
      Review.open(d, { title: "引擎复盘", sub: `${d.plies} 手 · 每手 ${d.visits} visits` });
    }
  } catch (e) {
    $("summary").insertAdjacentHTML("afterbegin", `<p class="empty">复盘失败：${e.message}</p>`);
  } finally {
    btn.disabled = false;
    btn.textContent = old;
  }
};
$("onlyDev").onchange = e => { state.filterDev = e.target.checked; renderList(); jump(state.step); };

document.addEventListener("keydown", e => {
  if (e.target.tagName === "SELECT") return;
  if (e.key === "ArrowLeft") { stop(); step(-1); e.preventDefault(); }
  if (e.key === "ArrowRight") { stop(); step(1); e.preventDefault(); }
  if (e.key === "Home") { stop(); jump(0); }
  if (e.key === "End") { stop(); jump(state.moves.length); }
});

window.addEventListener("resize", () => view.draw());
view.layout();
boot().catch(e => {
  $("gmeta").textContent = "无法连接服务端：" + e.message;
});
