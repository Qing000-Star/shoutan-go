/* 复盘弹层：胜率曲线 + 失分表。对弈室与复盘室共用。
   用法：Review.open(apiPostgameResponse, {title, sub, verdict}) */
(function () {
  const el = (id) => document.getElementById(id);

  function ensure() {
    if (el("pgmodal")) return;
    const d = document.createElement("div");
    d.className = "modal";
    d.id = "pgmodal";
    d.setAttribute("role", "dialog");
    d.setAttribute("aria-modal", "true");
    d.setAttribute("aria-labelledby", "pgtitle");
    d.innerHTML = `
      <div class="mcard">
        <button class="mclose" id="pgclose" aria-label="关闭">×</button>
        <h3 id="pgtitle">复盘 <span id="pgsub" class="pg-sub"></span></h3>
        <p class="pg-verdict" id="pgverdict"></p>
        <div class="pg-chart" id="pgchart"></div>
        <h4>掉得最狠的几手</h4>
        <table class="pg-table">
          <thead><tr><th>手数</th><th>执</th><th>着法</th><th>失分</th><th>引擎首选</th></tr></thead>
          <tbody id="pgrows"></tbody>
        </table>
        <p class="hint" id="pgnote"></p>
      </div>`;
    document.body.appendChild(d);
    el("pgclose").onclick = close;
    d.onclick = (e) => { if (e.target === d) close(); };
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  }

  function close() { const d = el("pgmodal"); if (d) d.classList.remove("on"); }

  function svg(d) {
    const W = 660, H = 210, L = 40, R = 16, T = 22, B = 28;
    const n = Math.max(1, d.plies);
    const w0 = d.curve[0].w;
    const rel = (w) => 50 + (w - w0);
    const vals = d.curve.map((c) => rel(c.w));
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const pad = Math.max(3, (hi - lo) * 0.22);
    lo = lo - pad; hi = hi + pad;
    if (hi - lo < 10) { const mid = (hi + lo) / 2; lo = mid - 5; hi = mid + 5; }
    const px = (i) => L + (i / n) * (W - L - R);
    const py = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
    const pts = d.curve.map((c) => `${px(c.ply).toFixed(1)},${py(rel(c.w)).toFixed(1)}`).join(" ");
    const step = n <= 60 ? 10 : n <= 150 ? 25 : 50;
    const ticks = [];
    for (let t = 0; t <= n; t += step) ticks.push(t);
    // 末尾那一格离前一个刻度太近时不再补，否则「100」和「101」会叠成「1001」
    if (ticks[ticks.length - 1] !== n && n - ticks[ticks.length - 1] >= Math.max(2, step * 0.5)) ticks.push(n);
    const xlab = ticks.map((t) =>
      `<text x="${px(t).toFixed(1)}" y="${H - 9}" class="ax" text-anchor="middle">${t}</text>`).join("");
    const gridVals = [hi, 50, lo].filter((v, i, a) => a.indexOf(v) === i);
    const grid = gridVals.map((v) => {
      const abs = Math.max(0, Math.min(100, Math.round(w0 + (v - 50))));
      return `<line x1="${L}" x2="${W - R}" y1="${py(v).toFixed(1)}" y2="${py(v).toFixed(1)}" ` +
        `class="${v === 50 ? "mid" : "grid"}"/>` +
        `<text x="${L - 6}" y="${(py(v) + 3).toFixed(1)}" class="ax" text-anchor="end">${abs}%</text>`;
    }).join("");
    const dots = (d.blunders || []).map((b) => {
      const y = py(Math.max(lo, Math.min(hi, rel(b.w_after))));
      return `<circle cx="${px(b.ply).toFixed(1)}" cy="${y.toFixed(1)}" r="3.4">` +
        `<title>第 ${b.ply} 手 ${b.move} · 黑方胜率 ${b.w_before}% → ${b.w_after}%</title></circle>`;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}" class="curve" role="img" aria-label="黑方胜率走势">
      <text x="${L}" y="12" class="ax">黑方胜率（开局 ${w0.toFixed(1)}% 记为 50，纵轴按实际范围缩放）</text>
      ${grid}${xlab}<polyline points="${pts}" class="line"/>${dots}</svg>`;
  }

  function open(d, opts) {
    ensure();
    opts = opts || {};
    el("pgtitle").firstChild.nodeValue = (opts.title || "复盘") + " ";
    el("pgsub").textContent = opts.sub || `${d.plies} 手 · 每手 ${d.visits} visits`;
    el("pgverdict").textContent = opts.verdict || d.verdict;
    const tb = el("pgrows");
    const bl = d.blunders || [];
    tb.innerHTML = bl.length
      ? bl.map((b) => `<tr><td>${b.ply}</td><td>${b.color === "B" ? "黑" : "白"}</td>` +
          `<td class="mv">${b.move}</td><td class="loss">−${b.loss.toFixed(1)}</td>` +
          `<td class="mv">${b.best || "—"}</td></tr>`).join("")
      : `<tr><td colspan="5" class="none">整盘没有单手指失分 ≥ 1.5 点</td></tr>`;
    el("pgnote").textContent = `${d.note} 开局基准 ${d.curve[0].w.toFixed(1)}%（黑方）；` +
      `黑方平均每手 ${d.avg.B} 点、白方 ${d.avg.W} 点。`;
    el("pgchart").innerHTML = svg(d);
    el("pgmodal").classList.add("on");
  }

  window.Review = { open, close, svg };
})();
