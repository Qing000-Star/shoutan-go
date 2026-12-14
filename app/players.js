// 棋手库：846 位建档棋手，一次取全量，前端筛选。
(function () {
  const FEATS = [
    ["contact", "接触率"],
    ["star_first", "星位开局"],
    ["near", "贴身率"],
    ["tenuki", "脱先率"],
    ["line3", "三线占比"],
    ["corner_ent", "角部进点"],
    ["open_line3", "开放三线"],
    ["line4", "四线占比"],
  ];

  const $ = (s) => document.querySelector(s);
  const el = (t, cls, txt) => {
    const n = document.createElement(t);
    if (cls) n.className = cls;
    if (txt != null) n.textContent = txt;
    return n;
  };
  const pct = (v) => (v == null ? "—" : (v * 100).toFixed(1) + "%");
  const num = (v, d = 2) => (v == null ? "—" : v.toFixed(d));

  let ALL = [], filter = "all", sort = "games";
  const status = (s) => ($("#status").textContent = s);

  function tickBar(p) {
    const has = p && FEATS.some(([k]) => p[k] != null);
    const wrap = el("div", "pc-ticks");
    if (!has) {
      wrap.className = "pc-ticks none";
      wrap.appendChild(document.createTextNode("无队列百分位"));
      return wrap;
    }
    FEATS.forEach(([k, label]) => {
      const v = p[k] != null ? p[k] : null;
      const t = el("i");
      t.style.height = (v == null ? 3 : 4 + Math.max(0, Math.min(100, v)) * 0.24) + "px";
      t.className = v == null ? "off" : v >= 50 ? "hi" : "lo";
      t.title = label + " " + (v == null ? "无百分位" : v.toFixed(1));
      wrap.appendChild(t);
    });
    return wrap;
  }

  function card(x) {
    const c = el("article", "pcard");
    c.tabIndex = 0;
    const top = el("div", "pc-top");
    const nm = x.display || x.name;
    top.appendChild(el("span", "pc-cn", x.cn || nm));
    if (x.cn) top.appendChild(el("span", "pc-ro", nm));
    c.appendChild(top);

    const meta = el("div", "pc-meta", [x.school, x.group].filter(Boolean).join(" · ") || "档案未登记棋院");
    c.appendChild(meta);

    const st = el("div", "pc-stats");
    const add = (v, k) => {
      const s = el("span");
      s.appendChild(el("b", null, v));
      s.appendChild(document.createTextNode(" " + k));
      st.appendChild(s);
    };
    const nRes = x.n_res || x.archive_games || x.n_games;
    add(nRes != null ? nRes : "—", "局");
    add(x.rate != null ? (x.rate * 100).toFixed(0) + "%" : "—", "胜");
    add(pct(x.hit1), "首位");
    c.appendChild(st);

    c.appendChild(tickBar(x.pct));
    c.addEventListener("click", () => open(x));
    c.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(x); }
    });
    return c;
  }

  function open(x) {
    const d = $("#drawer"), b = $("#drawerbody");
    b.innerHTML = "";
    b.appendChild(el("p", "dw-kicker", x.group ? "棋手库 · " + x.group : "棋手档案"));
    b.appendChild(el("h2", "dw-name", x.cn || x.display || x.name));
    b.appendChild(el("p", "dw-sub", [x.cn ? (x.display || x.name) : "", x.school].filter(Boolean).join(" · ") || "棋院未登记"));

    const stats = el("div", "dw-stats");
    [["档案对局", x.n_res || x.archive_games], ["胜负", x.n_res ? x.win + " 胜 " + x.loss + " 负" : "—"],
      ["档案胜率", x.rate != null ? (x.rate * 100).toFixed(1) + "%" : "—"],
      ["建模局数", x.n_games], ["首位命中", pct(x.hit1)], ["平均名次", num(x.mean_rank, 2)]].forEach(([k, v]) => {
      const s = el("div", "dw-stat");
      s.appendChild(el("b", null, v == null ? "—" : v));
      s.appendChild(el("span", null, k));
      stats.appendChild(s);
    });
    b.appendChild(stats);

    const hs = ALL.map((i) => i.hit1).filter((v) => v != null);
    const hmean = hs.length ? hs.reduce((a, b) => a + b, 0) / hs.length : null;
    b.appendChild(el("p", "dw-fine",
      "「首位命中」= 他这一手正好是引擎第一推荐的比例（候选 8 点，随机 12.5%，全库均值 " +
      pct(hmean) + "）。这是落子可预测性，不是风格识别准确率——单局辨识另有一套指标（约 12%）。"));

    if (x.pct && Object.keys(x.pct).length) {
      b.appendChild(el("h3", "dw-h", "风格分位（376 人队列）"));
      const list = el("div", "dw-bars");
      FEATS.forEach(([k, label]) => {
        const v = x.pct[k];
        if (v == null) return;
        const row = el("div", "dw-bar");
        row.appendChild(el("span", "b-l", label));
        const track = el("span", "b-t");
        const fill = el("i");
        fill.style.width = Math.max(1, Math.min(100, v)) + "%";
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el("span", "b-v", v.toFixed(0)));
        list.appendChild(row);
      });
      b.appendChild(list);
    } else {
      b.appendChild(el("p", "dw-empty", "这位还没有进入 376 人风格队列（可标注的棋局太少），只有基础统计。"));
    }

    if (x.thick) {
      b.appendChild(el("h3", "dw-h", "棋形实测（每手重放）"));
      const list = el("div", "dw-bars");
      const row = el("div", "dw-bar");
      row.appendChild(el("span", "b-l", "厚味"));
      const track = el("span", "b-t");
      const fill = el("i");
      fill.style.width = Math.max(1, Math.min(100, x.thick.thick_pct)) + "%";
      track.appendChild(fill);
      row.appendChild(track);
      row.appendChild(el("span", "b-v", Math.round(x.thick.thick_pct)));
      list.appendChild(row);
      b.appendChild(list);
      b.appendChild(el("p", "dw-fine",
        "被叫吃 " + (x.thick.w1r * 100).toFixed(1) + "%　叫吃对方 " +
        x.thick.atari.toFixed(1) + "%　紧气攻 " + x.thick.attack.toFixed(1) +
        "%（" + x.thick.games + " 局 " + x.thick.plies + " 手）"));
      b.appendChild(el("p", "dw-fine",
        "「厚」在这里指自己的棋很少被叫吃，与中腹率、四线率是两件事。分半信度 0.45，局数少时跳动大。"));
    }

    if (x.atk && x.atk.pct != null) {
      b.appendChild(el("h3", "dw-h", "攻击收益（紧气之后）"));
      const l2 = el("div", "dw-bars");
      const r2 = el("div", "dw-bar");
      r2.appendChild(el("span", "b-l", "收益"));
      const t2 = el("span", "b-t");
      const f2 = el("i");
      f2.style.width = Math.max(1, Math.min(100, x.atk.pct)) + "%";
      t2.appendChild(f2);
      r2.appendChild(t2);
      r2.appendChild(el("span", "b-v", Math.round(x.atk.pct)));
      l2.appendChild(r2);
      b.appendChild(l2);
      b.appendChild(el("p", "dw-fine",
        "每次紧气攻后 16 手内平均提 " + x.atk.cap.toFixed(2) + " 子　击杀 " +
        (x.atk.kill * 100).toFixed(1) + "%　对方脱困 " +
        (x.atk.esc * 100).toFixed(1) + "%（" + x.atk.games + " 局 " + x.atk.atk + " 次攻）"));
      b.appendChild(el("p", "dw-fine",
        "只数「攻了几手」会漏掉加藤这类人（他 −0.6σ）；改数「攻完拿到什么」，他是 +0.9σ。职业对局平均只有 5% 的紧气最后真的吃掉了对方。分半信度 0.46。"));
    }

    if (x.layout && x.layout.corner) {
      const L = x.layout;
      b.appendChild(el("h3", "dw-h", "布局口味（前 12 手的角部点位）"));
      const lb = el("div", "dw-bars");
      [["星", L.star], ["小目", L.komoku], ["三三", L.sansan]].forEach(([k, v]) => {
        const rr = el("div", "dw-bar");
        rr.appendChild(el("span", "b-l", k));
        const tt = el("span", "b-t");
        const ff = el("i");
        ff.style.width = Math.max(1, Math.min(100, v * 100)) + "%";
        tt.appendChild(ff);
        rr.appendChild(tt);
        rr.appendChild(el("span", "b-v", (v * 100).toFixed(0)));
        lb.appendChild(rr);
      });
      b.appendChild(lb);
      const fst = Object.keys(L.first || {}).sort((a, b2) => L.first[b2] - L.first[a])[0];
      const fmap = { star: "星", komoku: "小目", sansan: "三三",
        mokuhazushi: "目外", takamoku: "高目", other: "其他" };
      b.appendChild(el("p", "dw-fine",
        "角部着手 " + L.corner + " 次（" + L.games + " 局）　目外 " +
        (L.mokuhazushi * 100).toFixed(1) + "%　高目 " + (L.takamoku * 100).toFixed(1) + "%" +
        (fst && L.first_n
          ? "　执黑第一手多为「" + (fmap[fst] || fst) + "」(" +
            (L.first[fst] * 100).toFixed(0) + "%，" + L.first_n + " 局)"
          : "")));
      if (x.struct) {
        b.appendChild(el("p", "dw-fine",
          "占角之后：点三三 " + (x.struct.sansan * 100).toFixed(1) + "%　小飞挂 " +
          (x.struct.knight * 100).toFixed(1) + "%　守角 " + (x.struct.encl * 100).toFixed(1) +
          "%（" + x.struct.corners + " 个角）"));
      }
      b.appendChild(el("p", "dw-fine",
        "星位率分半信度 0.77、点三三 0.91——这是全站最稳的两条轴。昭和棋手的小目、2016 之后的三三点角，都直接体现在这里。"));
    }

    if (x.neighbors && x.neighbors.length) {
      b.appendChild(el("h3", "dw-h", "风格上最像的三人"));
      const nb = el("div", "dw-nb");
      x.neighbors.forEach((n) => {
        const a = el("button", "nb-item");
        a.appendChild(el("span", "nb-n", n.cn || n.player));
        a.appendChild(el("span", "nb-d", "距离 " + n.dist.toFixed(2)));
        a.addEventListener("click", () => {
          const t = ALL.find((y) => y.name === n.player);
          if (t) open(t);
        });
        nb.appendChild(a);
      });
      b.appendChild(nb);
      b.appendChild(el("p", "dw-note",
        "距离 = 8 项特征按信度加权后的 z 距离；队列半局重算复现率 top1 14.9% / top3 28.7%（随机 0.27%）。"));
    }

    if (x.ten && x.ten.n >= 200) {
      const t = x.ten;
      b.appendChild(el("h3", "dw-h", "局面性格 · 弃子倾向（实验）"));
      const st2 = el("div", "dw-stats");
      [["叫吃后脱先", (t.raw * 100).toFixed(1) + "%"],
       ["95% 区间", (t.lo * 100).toFixed(1) + "–" + (t.hi * 100).toFixed(1)],
       ["相对人群", t.label],
       ["决策数", t.n.toLocaleString()]].forEach(([k, v]) => {
        const s = el("div", "dw-stat");
        s.appendChild(el("b", null, v));
        s.appendChild(el("span", null, k));
        st2.appendChild(s);
      });
      b.appendChild(st2);
      b.appendChild(el("p", "dw-note",
        "对手刚叫吃、本方又能救回时，选择就地应对还是转战他处。分半信度 0.87、跨年代 0.74；扣除棋院/年代/棋力后仍有 98/196 人与人群可分。" +
        "此项是小幅倾向（±2.6pp），不是强弱指标。"));
    }

    const cta = el("a", "dw-cta", "用这个风格对弈 →");
    cta.href = "index.html?player=" + encodeURIComponent(x.name);
    b.appendChild(cta);
    b.appendChild(el("p", "dw-fine", "统计风格模拟，不代表棋手本人；候选着法仍以引擎先验为主。"));

    d.hidden = false;
    document.body.classList.add("drawer-open");
    $("#drawerx").focus();
  }

  window.__openPlayer = open;

  function close() {
    $("#drawer").hidden = true;
    document.body.classList.remove("drawer-open");
  }

  function render() {
    const q = $("#q").value.trim().toLowerCase();
    let rows = ALL.filter((x) => {
      if (filter === "roster" && !x.in_roster) return false;
      if (filter === "cohort" && !(x.pct && Object.keys(x.pct).length)) return false;
      if (filter === "cn" && !x.cn) return false;
      if (!q) return true;
      return (x.name + " " + x.cn + " " + x.school).toLowerCase().includes(q);
    });
    if (sort === "games") rows.sort((a, b) => (b.n_games || 0) - (a.n_games || 0));
    if (sort === "rate") rows.sort((a, b) => (b.rate || 0) - (a.rate || 0));
    if (sort === "hit") rows.sort((a, b) => (b.hit1 || 0) - (a.hit1 || 0));
    if (sort === "name") rows.sort((a, b) => a.name.localeCompare(b.name));

    const g = $("#grid");
    g.innerHTML = "";
    const frag = document.createDocumentFragment();
    rows.forEach((x) => frag.appendChild(card(x)));
    g.appendChild(frag);
    $("#libnote").textContent = "当前 " + rows.length + " 位" + (q || filter !== "all" ? "（筛选后）" : "");
  }

  function boot() {
    const done = (d) => {
      ALL = d.items || [];
      const nRoster = ALL.filter((x) => x.in_roster).length;
      const nCohort = ALL.filter((x) => x.pct && Object.keys(x.pct).length).length;
      const chips = $("#chips").children;
      chips[0].textContent = "全部 " + ALL.length;
      chips[1].textContent = "档案有名 " + nRoster;
      chips[2].textContent = "有百分位 " + nCohort;
      chips[3].textContent = "有中文名 " + ALL.filter((x) => x.cn).length;
      status(ALL.length + " 位建档 · 队列 " + (d.cohort || "—") + " 人");
      render();
      const want = new URLSearchParams(location.search).get("open");
      if (want) {
        const t = ALL.find((y) => y.name === want || y.cn === want);
        if (t) setTimeout(() => open(t), 60);
      }
    };
    if (window.__LIB__) { done(window.__LIB__); return; }
    fetch("/api/library").then((r) => r.json()).then(done).catch((e) => {
      status("载入失败");
      $("#libnote").textContent = "接口不可用：" + e;
    });
  }

  $("#q").addEventListener("input", render);
  $("#sort").addEventListener("change", (e) => { sort = e.target.value; render(); });
  $("#chips").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    [...$("#chips").children].forEach((x) => x.classList.remove("on"));
    b.classList.add("on");
    filter = b.dataset.f;
    render();
  });
  $("#drawerx").addEventListener("click", close);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });

  boot();

})();
