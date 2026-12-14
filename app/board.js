// 围棋规则与棋盘渲染（无依赖）
const COLS = "ABCDEFGHJKLMNOPQRST";

class GoGame {
  constructor(size = 19) {
    this.size = size;
    this.komi = 7.5;
    this.reset();
  }
  reset() {
    const n = this.size * this.size;
    this.board = new Int8Array(n);       // 0 empty, 1 black, 2 white
    this.turn = 1;                        // 1 black, 2 white
    this.history = [];                    // {color,x,y,captures,ko,t}
    this.ko = -1;
    this.captures = [0, 0, 0];            // by color index
    this.passes = 0;
    this.lastMove = null;
  }
  get(nx, ny) {
    if (nx < 0 || ny < 0 || nx >= this.size || ny >= this.size) return -1;
    return this.board[ny * this.size + nx];
  }
  neighbors(x, y) {
    const r = [];
    if (x > 0) r.push(x - 1, y);
    if (x < this.size - 1) r.push(x + 1, y);
    if (y > 0) r.push(x, y - 1);
    if (y < this.size - 1) r.push(x, y + 1);
    return r;
  }
  groupAt(x, y, b = this.board) {
    const color = b[y * this.size + x];
    const stones = new Set();
    const libs = new Set();
    if (!color) return { stones, libs, color: 0 };
    const S = this.size;
    const stack = [y * S + x];
    stones.add(y * S + x);
    while (stack.length) {
      const i = stack.pop();
      const px = i % S, py = (i / S) | 0;
      const cand = [];
      if (px > 0) cand.push(px - 1, py);
      if (px < S - 1) cand.push(px + 1, py);
      if (py > 0) cand.push(px, py - 1);
      if (py < S - 1) cand.push(px, py + 1);
      for (let k = 0; k < cand.length; k += 2) {
        const nx = cand[k], ny = cand[k + 1];
        const j = ny * S + nx;
        if (b[j] === 0) libs.add(j);
        else if (b[j] === color && !stones.has(j)) {
          stones.add(j);
          stack.push(j);
        }
      }
    }
    return { stones, libs, color };
  }
  // returns {ok, error, captures, koPoint}
  play(x, y) {
    const S = this.size;
    if (x === null) return this.pass();
    if (this.get(x, y) !== 0) return { ok: false, error: "该点已有棋子" };
    const idx = y * S + x;
    if (idx === this.ko) return { ok: false, error: "劫争禁着" };

    const b = this.board.slice();
    b[idx] = this.turn;
    let captured = 0;
    let capOne = -1;
    const opp = 3 - this.turn;
    const seen = new Set();
    const cand = [];
    if (x > 0) cand.push(x - 1, y);
    if (x < S - 1) cand.push(x + 1, y);
    if (y > 0) cand.push(x, y - 1);
    if (y < S - 1) cand.push(x, y + 1);
    for (let k = 0; k < cand.length; k += 2) {
      const nx = cand[k], ny = cand[k + 1];
      const j = ny * S + nx;
      if (b[j] !== opp || seen.has(j)) continue;
      const g = this.groupAt(nx, ny, b);
      g.stones.forEach((s) => seen.add(s));
      if (g.libs.size === 0) {
        captured += g.stones.size;
        if (g.stones.size === 1) capOne = [...g.stones][0];
        g.stones.forEach((s) => (b[s] = 0));
      }
    }
    const own = this.groupAt(x, y, b);
    if (own.libs.size === 0) return { ok: false, error: "自杀手" };

    let koPoint = -1;
    if (captured === 1 && own.stones.size === 1 && own.libs.size === 1) koPoint = capOne;

    this.board = b;
    this.ko = koPoint;
    this.captures[this.turn] += captured;
    this.history.push({ color: this.turn, x, y, captures: captured, ko: koPoint });
    this.lastMove = { x, y, color: this.turn };
    this.turn = 3 - this.turn;
    this.passes = 0;
    return { ok: true, captures: captured };
  }
  pass() {
    this.history.push({ color: this.turn, x: null, y: null, captures: 0, ko: -1 });
    this.lastMove = null;
    this.ko = -1;
    this.passes += 1;
    this.turn = 3 - this.turn;
    return { ok: true, pass: true };
  }
  undo() {
    const h = this.history.pop();
    if (!h) return false;
    // 重建：简化做法，从头重放
    const moves = this.history;
    const size = this.size;
    this.reset();
    for (const m of moves) {
      this.turn = m.color;
      if (m.x === null) this.pass();
      else this.play(m.x, m.y);
    }
    return true;
  }
  // 中国规则数子
  score() {
    const S = this.size;
    let black = 0, white = 0;
    const seen = new Int8Array(S * S);
    for (let y = 0; y < S; y++) {
      for (let x = 0; x < S; x++) {
        const c = this.board[y * S + x];
        if (c === 1) black++;
        else if (c === 2) white++;
        else if (!seen[y * S + x]) {
          const region = [];
          const colors = new Set();
          const stack = [[x, y]];
          seen[y * S + x] = 1;
          while (stack.length) {
            const [px, py] = stack.pop();
            region.push([px, py]);
            const cand = [];
            if (px > 0) cand.push(px - 1, py);
            if (px < S - 1) cand.push(px + 1, py);
            if (py > 0) cand.push(px, py - 1);
            if (py < S - 1) cand.push(px, py + 1);
            for (let k = 0; k < cand.length; k += 2) {
              const nx = cand[k], ny = cand[k + 1];
              const j = ny * S + nx;
              const v = this.board[j];
              if (v === 0 && !seen[j]) { seen[j] = 1; stack.push([nx, ny]); }
              else if (v) colors.add(v);
            }
          }
          if (colors.size === 1) {
            if (colors.has(1)) black += region.length; else white += region.length;
          }
        }
      }
    }
    white += this.komi;
    return { black, white };
  }
}

function gtpName(x, y, size) {
  return COLS[x] + (size - y);
}
function fromGtp(s, size) {
  if (!s || s === "pass" || s === "PASS") return null;
  const c = COLS.indexOf(s[0].toUpperCase());
  const r = parseInt(s.slice(1), 10);
  if (c < 0 || isNaN(r)) return null;
  return [c, size - r];
}

/* ---------- 渲染 ---------- */
class BoardView {
  constructor(canvas, game) {
    this.cv = canvas;
    this.ctx = canvas.getContext("2d");
    this.game = game;
    this.hover = null;
    this.cands = [];
    this.cmp = [];      // [{x,y,p,rank}]
    this.showCoords = true;
    this.dpr = window.devicePixelRatio || 1;
  }
  layout() {
    const rect = this.cv.getBoundingClientRect();
    const dpr = this.dpr;
    this.cv.width = Math.round(rect.width * dpr);
    this.cv.height = Math.round(rect.height * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.w = rect.width;
    this.h = rect.height;
    const n = this.game.size;
    const pad = this.w * 0.055;
    this.pad = pad;
    this.cell = (this.w - pad * 2) / (n - 1);
    this.ox = pad;
    this.oy = pad;
  }
  px(x) { return this.ox + x * this.cell; }
  py(y) { return this.oy + y * this.cell; }
  hit(clientX, clientY) {
    const r = this.cv.getBoundingClientRect();
    const x = Math.round((clientX - r.left - this.ox) / this.cell);
    const y = Math.round((clientY - r.top - this.oy) / this.cell);
    if (x < 0 || y < 0 || x >= this.game.size || y >= this.game.size) return null;
    const dx = clientX - r.left - this.px(x);
    const dy = clientY - r.top - this.py(y);
    if (Math.hypot(dx, dy) > this.cell * 0.55) return null;
    return [x, y];
  }
  draw() {
    this.layout();
    const { ctx, w, h, cell } = this;
    const n = this.game.size;

    // 木面
    const g = ctx.createLinearGradient(0, 0, w, h);
    g.addColorStop(0, "#dcc08a");
    g.addColorStop(0.45, "#d8b87e");
    g.addColorStop(1, "#c9a05f");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);

    // 细木纹
    ctx.save();
    ctx.globalAlpha = 0.05;
    ctx.strokeStyle = "#6b4a1e";
    for (let i = 0; i < 26; i++) {
      ctx.beginPath();
      const y0 = (i / 26) * h;
      ctx.moveTo(0, y0);
      ctx.bezierCurveTo(w * 0.3, y0 + 6, w * 0.7, y0 - 6, w, y0 + 2);
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    ctx.restore();

    // 盘沿
    ctx.strokeStyle = "rgba(92,63,24,0.35)";
    ctx.lineWidth = 1;
    ctx.strokeRect(0.5, 0.5, w - 1, h - 1);

    // 网格
    ctx.strokeStyle = "rgba(48,32,12,0.72)";
    ctx.lineWidth = Math.max(1, cell * 0.028);
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      ctx.moveTo(this.px(0), this.py(i) + 0.5);
      ctx.lineTo(this.px(n - 1), this.py(i) + 0.5);
      ctx.moveTo(this.px(i) + 0.5, this.py(0));
      ctx.lineTo(this.px(i) + 0.5, this.py(n - 1));
    }
    ctx.stroke();

    // 星位
    const stars = n === 19 ? [3, 9, 15] : n === 13 ? [3, 6, 9] : n === 9 ? [2, 4, 6] : [];
    ctx.fillStyle = "rgba(48,32,12,0.8)";
    for (const sx of stars) for (const sy of stars) {
      ctx.beginPath();
      ctx.arc(this.px(sx), this.py(sy), Math.max(2, cell * 0.085), 0, Math.PI * 2);
      ctx.fill();
    }

    // 坐标
    if (this.showCoords) {
      ctx.fillStyle = "rgba(48,32,12,0.55)";
      ctx.font = `${Math.max(9, cell * 0.32)}px ui-monospace, "Cascadia Code", monospace`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      for (let i = 0; i < n; i++) {
        ctx.fillText(COLS[i], this.px(i), this.py(0) - cell * 0.62);
        ctx.fillText(String(n - i), this.px(0) - cell * 0.62, this.py(i));
      }
    }

    // 棋子
    const R = cell * 0.475;
    for (let y = 0; y < n; y++) {
      for (let x = 0; x < n; x++) {
        const c = this.game.board[y * n + x];
        if (c) this.stone(this.px(x), this.py(y), R, c);
      }
    }

    // 最后一手
    const lm = this.game.lastMove;
    if (lm) {
      ctx.beginPath();
      ctx.arc(this.px(lm.x), this.py(lm.y), R * 0.28, 0, Math.PI * 2);
      ctx.fillStyle = lm.color === 1 ? "rgba(255,255,255,0.9)" : "rgba(20,20,20,0.85)";
      ctx.fill();
    }

    // 候选着法
    for (const cd of this.cands) {
      if (this.game.board[cd.y * n + cd.x]) continue;
      const X = this.px(cd.x), Y = this.py(cd.y);
      ctx.beginPath();
      ctx.arc(X, Y, R * 1.02, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(28,92,104,0.16)";
      ctx.fill();
      ctx.lineWidth = Math.max(1.2, cell * 0.05);
      ctx.strokeStyle = cd.rank === 1 ? "rgba(18,74,86,0.95)" : "rgba(28,92,104,0.45)";
      ctx.stroke();
      const label = Math.round(cd.p * 100) + "%";
      ctx.font = `700 ${Math.max(10, cell * 0.33)}px "PingFang SC","Microsoft YaHei",sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.lineWidth = Math.max(2.4, cell * 0.09);
      ctx.lineJoin = "round";
      ctx.strokeStyle = "rgba(246,243,234,0.96)";
      ctx.strokeText(label, X, Y + 0.5);
      ctx.fillStyle = cd.rank === 1 ? "#0e3a44" : "#2b5b64";
      ctx.fillText(label, X, Y + 0.5);
    }

    // 多棋手对比：各自首选一个色环
    if (this.cmp && this.cmp.length) {
      this.cmp.forEach((c, i) => {
        if (this.game.board[c.y * n + c.x]) return;
        const X = this.px(c.x), Y = this.py(c.y);
        ctx.beginPath();
        ctx.arc(X, Y, R * (1.14 + i * 0.155), 0, Math.PI * 2);
        ctx.lineWidth = Math.max(2, cell * 0.075);
        ctx.strokeStyle = c.color;
        ctx.stroke();
      });
    }

    // 悬停虚影
    if (this.hover && this.game.board[this.hover[1] * n + this.hover[0]] === 0) {
      const [hx, hy] = this.hover;
      ctx.globalAlpha = 0.35;
      this.stone(this.px(hx), this.py(hy), R, this.game.turn);
      ctx.globalAlpha = 1;
    }
  }
  stone(cx, cy, R, color) {
    const ctx = this.ctx;
    ctx.beginPath();
    ctx.arc(cx, cy + R * 0.08, R, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(60,40,15,0.28)";
    ctx.fill();
    const g = ctx.createRadialGradient(cx - R * 0.32, cy - R * 0.38, R * 0.1, cx, cy, R * 1.05);
    if (color === 1) {
      g.addColorStop(0, "#5c6166");
      g.addColorStop(0.45, "#2b3034");
      g.addColorStop(1, "#14181b");
    } else {
      g.addColorStop(0, "#ffffff");
      g.addColorStop(0.5, "#f3f0e8");
      g.addColorStop(1, "#cfc9bb");
    }
    ctx.beginPath();
    ctx.arc(cx, cy, R, 0, Math.PI * 2);
    ctx.fillStyle = g;
    ctx.fill();
    ctx.lineWidth = 0.8;
    ctx.strokeStyle = color === 1 ? "rgba(0,0,0,0.5)" : "rgba(120,110,90,0.45)";
    ctx.stroke();
  }
}
