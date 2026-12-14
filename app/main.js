const hesc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const game = new GoGame(19);
const view = new BoardView(document.getElementById("board"), game);

const el = (id) => document.getElementById(id);
const statusEl = el("status");
const turnEl = el("turnstate");
const predictEl = el("predict");
const recordEl = el("record");
const whenEl = el("when");
const playerSel = el("player");
const cmpA = el("cmpA");
const cmpB = el("cmpB");
const CMP_COLORS = ["#1d5c68", "#a8452f", "#7a6a3a"];

let strength = 400;
let busy = false;
let autoReply = true;

function setStatus(t) { statusEl.textContent = t; }

function movesList() {
  return game.history.filter((h) => h.x !== null).map((h) => gtpName(h.x, h.y, game.size));
}

async function api(path, body) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const j = await r.json();
  if (j.error) throw new Error(j.error);
  return j;
}

/* ---------- 渲染 ---------- */
function drawRecord() {
  const h = game.history;
  const fmt = (m) => (m ? (m.x === null ? "停一手" : gtpName(m.x, m.y, game.size)) : "");
  const parts = [];
  for (let i = 0; i < h.length; i += 2) {
    const b = h[i], w = h[i + 1];
    parts.push(`${i / 2 + 1} ${fmt(b)}${w ? "  " + fmt(w) : ""}`);
  }
  recordEl.textContent = parts.length ? parts.join(" · ") : "尚未落子";
  recordEl.scrollLeft = recordEl.scrollWidth;
}

function drawTurn() {
  const you = game.turn === 1;
  turnEl.textContent = you ? "黑方落子（你）" : "白方落子（对手）";
  if (!you && busy) turnEl.textContent = "对手思考中";
}

function redraw() {
  view.draw();
  drawRecord();
  drawTurn();
}

/* ---------- 对弈 ---------- */
async function engineMove() {
  if (busy || game.turn === 1) return;
  busy = true;
  setStatus("引擎思考中");
  redraw();
  try {
    const j = await api("/api/ai", {
      moves: movesList(), size: game.size, komi: game.komi, visits: strength,
    });
    const xy = fromGtp(j.move, game.size);
    if (xy === null) game.pass(); else game.play(xy[0], xy[1]);
    setStatus(`引擎 ${j.move} · ${j.visits} visits`);
  } catch (e) {
    setStatus("引擎未就绪：" + e.message);
  }
  busy = false;
  clearCands();
  redraw();
}

function clearCands() {
  view.cands = [];
  view.cmp = [];
}

function humanPlay(x, y) {
  if (busy || game.turn !== 1) return;
  const r = game.play(x, y);
  if (!r.ok) { setStatus(r.error); return; }
  setStatus(r.captures ? `提 ${r.captures} 子` : "就绪");
  clearCands();
  redraw();
  if (autoReply) setTimeout(engineMove, 60);
}


/* ---------- 风格定位（分位 + 最近邻） ---------- */
const QP_LABEL = {
  star_first: "星位开局", contact: "接触战率", near: "贴身率", tenuki: "脱先率",
  line3: "三线占比", line4: "四线占比", corner_ent: "角部手数熵", open_line3: "开局三线",
};
function posBlock(sim) {
  if (!sim) {
    return `<div class="fp-h">风格定位 <span class="fp-n">标定中</span></div>`
      + `<div class="fp-note">该棋手在 2010 年后的可用棋谱不足 10 局，暂不给出分位。</div>`;
  }
  const pct = sim.percentiles || {};
  const keys = ["star_first", "contact", "near", "line3"].filter((k) => pct[k] != null);
  const bars = keys.map((k) => `
    <div class="qp-r">
      <span>${QP_LABEL[k]}</span>
      <span class="qp-t"><i style="left:${pct[k]}%"></i></span>
      <b>${pct[k].toFixed(0)}</b>
    </div>`).join("");
  const nbs = (sim.neighbors || []).slice(0, 3).map((n) => `
    <div class="qp-n"><b>${n.player}</b><em>${n.dist.toFixed(2)}</em></div>`).join("");
  const st = sim.stability || {};
  const foot = `分位基准为 <b>${sim.cohort}</b> 位活跃棋手；把每位棋手的棋谱对半重算，`
    + `最近邻仍是同一人的概率 <b>${(st.top1 * 100 || 0).toFixed(0)}%</b>（前 3 中 ${(st.top3 * 100 || 0).toFixed(0)}%）`
    + `——适合看相对位置，不宜当"鉴定"。`;
  return `<div class="fp-h">风格定位 <span class="fp-n">分位 0–100</span></div>`
    + `<div class="qp">${bars}</div>`
    + (nbs ? `<div class="qp-h">风格最接近</div><div class="qp-ns">${nbs}</div>` : "")
    + `<div class="fp-note">${foot}</div>`;
}

/* ---------- 预测 ---------- */
async function predict() {
  const name = playerSel.value;
  if (!name) return;
  const extra = [...new Set([cmpA.value, cmpB.value].filter((n) => n && n !== name))];
  if (extra.length) return compare([name, ...extra]);
  setStatus("推演中");
  try {
    const j = await api("/api/predict", {
      moves: movesList(), player: name, size: game.size, komi: game.komi, top: 5,
    });
    whenEl.textContent = `第 ${j.move_number} 手 · ${game.turn === 1 ? "黑" : "白"}方`;
    view.cands = j.candidates.map((c, i) => {
      const xy = fromGtp(c.move, game.size);
      return xy ? { x: xy[0], y: xy[1], p: c.p, rank: i + 1 } : null;
    }).filter(Boolean);
    const rows = j.candidates.map((c) => `
      <div class="cand">
        <span class="mv">${c.move}</span>
        <span class="bar"><i style="width:${Math.max(2, c.p * 100)}%"></i></span>
        <span class="pct">${(c.p * 100).toFixed(1)}%</span>
        <span class="sub">AI 原序第 ${c.policy_rank} · 权重 ×${c.style_ratio}</span>
      </div>`).join("");
    const b = j.basis, pf = j.profile || {};
    const pc = (v) => (v == null ? "—" : (v * 100).toFixed(1) + "%");
    const r3 = (v) => (v == null ? "—" : v.toFixed(2));
    const rows2 = [
      ["星位开局", pc(pf.star_first), "全体 " + pc(pf.star_first_all) + " · 信度 .99"],
      ["四线占比", pc(pf.line4), "全体 " + pc(pf.line4_all) + " · 信度 .73"],
      ["三线占比", pc(pf.line3), "全体 " + pc(pf.line3_all)],
      ["平均落子名次", pf.mean_rank == null ? "—" : pf.mean_rank.toFixed(2),
       "↓越低越接近首选 · 信度 .93"],
    ].map(([k, v, e]) => `<div class="fp-r"><span>${k}</span><b>${v}</b><em>${e}</em></div>`).join("");
    const rel = "分半信度：星位 .99 · 四线 .73 · 落子名次 .93 · 与首选一致 .88，都是稳定的棋手特质；"
      + "但用它们重排候选，留出集上只提升约 +0.1pp——棋风是真实的，猜下一手靠的是棋力。";
    const basis = b.mine == null
      ? `首选着法不在三四五线，未叠加线位偏好。`
      : `首选着法在<b>${b.line}</b>：该棋手 ${b.line} 占比 <b>${pc(b.mine)}</b>，全体 ${pc(b.all)}；
         此点他在前 60 手里下过 <b>${b.n_here}</b> 次。`;
    const fr = j.freedom || {};
    const forced = fr.forced
      ? `<div class="forced"><b>${fr.why}</b>　应手已被棋盘约束：这一类局面顶尖棋手的邻接率
         ${(fr.share * 100).toFixed(0)}%，平静局面只有 ${(fr.calm_share * 100).toFixed(0)}%。
         此处候选主要反映棋力，风格排序意义有限。</div>`
      : "";
    predictEl.innerHTML = forced + rows
      + `<div class="basis">${basis}<br><span class="mute">${j.note}</span></div>`
      + `<div class="fp-h">风格指纹 <span class="fp-n">样本 ${(pf.n_games || 0)} 局</span></div>`
      + `<div class="fp">${rows2}</div><div class="fp-note">${rel}</div>`
      + posBlock(j.similar);
    setStatus("就绪");
  } catch (e) {
    setStatus("推演失败：" + e.message);
    predictEl.innerHTML = `<p class="empty">推演失败：${hesc(e.message)}</p>`;
  }
  redraw();
}

/* ---------- 多棋手对比 ---------- */
async function compare(names) {
  setStatus("对比推演中");
  try {
    const j = await api("/api/compare", {
      moves: movesList(), players: names, size: game.size, komi: game.komi,
    });
    whenEl.textContent = `第 ${j.move_number} 手 · ${j.color === "B" ? "黑" : "白"}方`;
    view.cands = [];
    view.cmp = [];
    j.items.forEach((it, i) => {
      if (it.error || !it.candidates || !it.candidates.length) return;
      const xy = fromGtp(it.candidates[0].move, game.size);
      if (xy) view.cmp.push({ x: xy[0], y: xy[1], color: CMP_COLORS[i], tag: String(i + 1) });
    });
    const rows = j.items.map((it, i) => {
      const dot = `<span class="dot" style="background:${CMP_COLORS[i]}"></span>`;
      if (it.error) {
        return `<div class="cmp-r">${dot}<b>${it.player}</b><em class="mute">${it.error}</em></div>`;
      }
      const cs = it.candidates.map((c) =>
        `<span class="cm"><i>${c.move}</i>${(c.p * 100).toFixed(0)}%</span>`).join("");
      return `<div class="cmp-r">${dot}<b>${it.player}</b><em>${cs}</em></div>`;
    }).join("");
    predictEl.innerHTML =
      `<div class="cmp-h">同一局面 · 各自首选</div>` + rows +
      `<div class="basis"><span class="mute">${j.note}</span></div>`;
    setStatus("就绪");
  } catch (e) {
    setStatus("推演失败：" + e.message);
    predictEl.innerHTML = `<p class="empty">推演失败：${hesc(e.message)}</p>`;
  }
  redraw();
}

/* ---------- 事件 ---------- */
view.cv.addEventListener("mousemove", (e) => {
  view.hover = view.hit(e.clientX, e.clientY);
  view.draw();
});
view.cv.addEventListener("mouseleave", () => { view.hover = null; view.draw(); });
view.cv.addEventListener("click", (e) => {
  const p = view.hit(e.clientX, e.clientY);
  if (p) humanPlay(p[0], p[1]);
});

el("undo").onclick = () => {
  if (busy) return;
  // 退回到自己可落子的状态
  game.undo();
  if (autoReply && game.turn === 2) game.undo();
  clearCands();
  setStatus("已悔棋");
  redraw();
};
el("pass").onclick = () => {
  if (busy) return;
  game.pass();
  clearCands();
  redraw();
  if (autoReply) setTimeout(engineMove, 60);
};
el("analyze").onclick = predict;
el("savesgf").onclick = saveSGF;
el("share").onclick = shareURL;
if (el("postgame")) el("postgame").onclick = postgame;

document.querySelectorAll("#strength button").forEach((b) => {
  b.onclick = () => {
    document.querySelectorAll("#strength button").forEach((x) => x.classList.remove("on"));
    b.classList.add("on");
    strength = parseInt(b.dataset.v, 10);
  };
});

window.addEventListener("resize", () => view.draw());

/* ---------- 存档：SGF 导出与局面链接 ---------- */
function sgfPt(x, y) {
  return String.fromCharCode(97 + x) + String.fromCharCode(97 + y);
}

function buildSGF() {
  const who = playerSel.value || "风格模拟";
  const d = new Date();
  const dt = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const tag = `对手为「${who}」的统计风格模拟，不代表棋手本人；引擎 ${strength} visits。`;
  let out = `(;GM[1]FF[4]CA[UTF-8]AP[Shoutan:1.0]SZ[${game.size}]KM[${game.komi}]RU[Chinese]`;
  out += `PB[你]PW[${who}·风格模拟]DT[${dt}]GN[手谈 ${dt}]C[${tag}]`;
  game.history.forEach((m) => {
    const c = m.color === 1 ? "B" : "W";
    out += m.x === null ? `;${c}[]` : `;${c}[${sgfPt(m.x, m.y)}]`;
  });
  return out + ")";
}

function saveSGF() {
  if (!game.history.length) { setStatus("还没有落子"); return; }
  const blob = new Blob([buildSGF()], { type: "application/x-go-sgf;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const d = new Date();
  const stamp = `${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`
    + `-${String(d.getHours()).padStart(2, "0")}${String(d.getMinutes()).padStart(2, "0")}`;
  const a = document.createElement("a");
  a.href = url;
  a.download = `shoutan-${stamp}-${(playerSel.value || "go").replace(/\s+/g, "_")}.sgf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
  setStatus("已导出 SGF（可用任何围棋软件打开）");
}

window.shoutan = { sgf: () => buildSGF(), share: () => shareURL() };

function shareURL() {
  const mv = game.history.map((m) => (m.x === null ? "pass" : gtpName(m.x, m.y, game.size))).join(",");
  const u = new URL(location.href);
  u.search = "";
  u.hash = "";
  if (playerSel.value) u.searchParams.set("player", playerSel.value);
  if (mv) u.searchParams.set("m", mv);
  history.replaceState(null, "", u);
  const txt = u.toString();
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).then(
      () => setStatus("局面链接已复制"),
      () => setStatus("地址栏已更新，可手动复制"));
  } else {
    setStatus("地址栏已更新，可手动复制");
  }
}

/* ---------- 复盘：引擎胜率曲线 ---------- */
const REV = { busy: false };

async function postgame() {
  if (REV.busy) return;
  const n = game.history.length;
  if (n < 6) { setStatus("至少 6 手才值得复盘"); return; }
  const moves = game.history.map((m) => (m.x === null ? "pass" : gtpName(m.x, m.y, game.size)));
  REV.busy = true;
  el("postgame").disabled = true;
  const est = Math.max(6, Math.round(n * 0.09 + 5));
  setStatus(`复盘计算中 · 约 ${est} 秒`);
  try {
    const r = await fetch("/api/postgame", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ moves, size: game.size, komi: game.komi }),
    });
    const d = await r.json();
    if (d.error) { setStatus(d.error); return; }
    Review.open(d, { sub: `${d.plies} 手 · 每手 ${d.visits} visits` });
    setStatus(`复盘完成 · ${d.plies} 手 · ${d.seconds} 秒`);
  } catch (e) {
    setStatus("复盘请求失败");
  } finally {
    REV.busy = false;
    el("postgame").disabled = false;
  }
}

/* ---------- 启动 ---------- */
async function boot() {
  redraw();
  try {
    const r = await fetch("/api/players");
    const j = await r.json();
    const ps = j.players || [];
    if (!ps.length) {
      playerSel.innerHTML = `<option value="">（棋手库为空，先跑 s7_features.py）</option>`;
      setStatus("棋手库为空");
      return;
    }
    playerSel.innerHTML = ps.map((p) =>
      `<option value="${p.name}">${p.cn ? p.cn + " · " : ""}${p.name}　${p.n_games} 局</option>`).join("");
    const opts = (label) => `<option value="">${label}</option>` +
      ps.map((p) => `<option value="${p.name}">${p.name}</option>`).join("");
    cmpA.innerHTML = opts("对比一：无");
    cmpB.innerHTML = opts("对比二：无");
    const tot = j.roster_n || ps.length;
    setStatus(`棋手库 ${tot} 位 · ${ps.length} 位有落子画像`);
    const mv = new URLSearchParams(location.search).get("m");
    if (mv) {
      let ok = 0, bad = 0;
      mv.split(",").forEach((t) => {
        t = (t || "").trim();
        if (!t) return;
        if (t.toLowerCase() === "pass") { game.pass(); ok += 1; return; }
        const xy = fromGtp(t, game.size);
        if (!xy) { bad += 1; return; }
        const r = game.play(xy[0], xy[1]);
        if (r.ok) ok += 1; else bad += 1;
      });
      redraw();
      clearCands();
      setStatus(`载入局面 ${ok} 手` + (bad ? ` · 跳过 ${bad} 手非法` : ""));
      if (bad) setTimeout(() => setStatus(`链接里有 ${bad} 手无法识别，已跳过`), 1200);
      if (ok && new URLSearchParams(location.search).get("pg") === "1") setTimeout(postgame, 1400);
      else if (ok) setTimeout(predict, 320);
    }
    const want = new URLSearchParams(location.search).get("player");
    if (want) {
      const hit = [...playerSel.options].some((o) => o.value === want);
      if (hit) {
        playerSel.value = want;
        setStatus(`${want} · 棋手库 ${ps.length} 位可预测`);
        setTimeout(() => { if (!game.moves || !game.moves.length) predict(); }, 350);
      } else {
        setStatus(`未建档：${want}`);
      }
    }
    if (new URLSearchParams(location.search).get("autotest") === "1") {
      ["Q16", "D4", "Q4", "D16", "R14", "C14"].forEach((g) => {
        const xy = fromGtp(g, game.size);
        if (xy) game.play(xy[0], xy[1]);
      });
      const cl = (new URLSearchParams(location.search).get("cmp") || "")
        .split(",").map((x) => x.trim()).filter(Boolean);
      if (cl[0]) cmpA.value = cl[0];
      if (cl[1]) cmpB.value = cl[1];
      redraw();
      setTimeout(predict, 400);
    }
  } catch (e) {
    playerSel.innerHTML = `<option value="">（无法连接服务）</option>`;
    setStatus("服务未启动");
  }
}
boot();
