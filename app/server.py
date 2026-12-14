"""M1 本地单机服务：静态页 + 引擎对弈 + 棋风预测。

    python app/server.py --port 8765

依赖：engine/katago.exe、engine/b18c384.bin.gz、engine/gtp_example.cfg
数据：_work/style_feats.json（由 pipeline/s7_features.py 生成）
"""
import os
import sys, re, json, math, subprocess, threading, argparse, time, bisect
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = "0.1.0"
STARTED = time.time()

APP = os.path.join(ROOT, "app")
WORK = os.path.join(ROOT, "_work")
PIPELINE = os.path.join(ROOT, "pipeline")
ENG = os.path.join(ROOT, "engine")

COLS = "ABCDEFGHJKLMNOPQRST"
BUCKETS = [(1, 1), (2, 2), (3, 3), (4, 5), (6, 10), (11, 20), (21, 10 ** 9)]
LABELS = ["1", "2", "3", "4-5", "6-10", "11-20", "21+"]


def bucket_of(rank):
    for i, (lo, hi) in enumerate(BUCKETS):
        if lo <= rank <= hi:
            return i
    return len(BUCKETS) - 1


def idx_to_gtp(i):
    return COLS[i % 19] + str(19 - i // 19)


# ---- 棋手库（846 位建档棋手）----

_LIB = None
_STAB = {}
_COHORT = None
_TEN = None


def load_tenuki():
    """E9 弃子率（叫吃后脱先），按中文名索引；未进实验的棋手没有。"""
    global _TEN
    if _TEN is not None:
        return _TEN
    _TEN = {}
    try:
        e = json.load(open(os.path.join(WORK, "e9_tenuki_stable.json"), encoding="utf-8"))
        for p in e.get("players") or []:
            _TEN[p["name_cn"]] = dict(
                n=p.get("n"), raw=p.get("raw"), post=p.get("post"),
                lo=p.get("lo"), hi=p.get("hi"), label=p.get("label"))
    except Exception:
        pass
    return _TEN


_THICK = None


def load_thick():
    """E13 棋形轴：薄棋率（被叫吃块占比）与紧气攻率，按罗马字名索引。"""
    global _THICK
    if _THICK is not None:
        return _THICK
    _THICK = {}
    try:
        raw = json.load(open(os.path.join(WORK, "thick_axes.json"), encoding="utf-8"))
        vals = sorted((v["w1r"], k) for k, v in raw.items() if v.get("w1r") is not None)
        n = max(1, len(vals))
        for i, (_, k) in enumerate(vals):
            v = raw[k]
            _THICK[k] = dict(
                w1r=v.get("w1r"), atari=v.get("atari"), attack=v.get("attack"),
                press=v.get("press"), games=v.get("games"), plies=v.get("plies"),
                # 厚味分位：w1r 越低越厚
                thick_pct=round(100.0 * (n - i) / n, 1))
    except Exception:
        pass
    return _THICK


_ATK = None


def load_atk():
    """E14 攻击收益：每次「紧气攻」之后提掉多少子，按罗马字名索引。"""
    global _ATK
    if _ATK is not None:
        return _ATK
    _ATK = {}
    try:
        raw = json.load(open(os.path.join(WORK, "attack_payoff.json"), encoding="utf-8"))
        vals = sorted((v["cap"], k) for k, v in raw.items() if v.get("cap") is not None)
        n = max(1, len(vals))
        pct = {k: round(100.0 * (i + 1) / n, 1) for i, (_, k) in enumerate(vals)}
        for k, v in raw.items():
            _ATK[k] = dict(cap=v.get("cap"), capn=v.get("capn"), kill=v.get("kill"),
                           esc=v.get("esc"), atk=v.get("atk"), games=v.get("games"),
                           pct=pct.get(k))
    except Exception:
        pass
    return _ATK


_LAYOUT = None


def load_layout():
    """E16 布局口味：前 12 手自己落在角上的点位（星/小目/三三/目外/高目）占比。

    角部着手数量大，分半信度 0.56–0.77，是目前信度最高的一组轴。
    """
    global _LAYOUT
    if _LAYOUT is not None:
        return _LAYOUT
    _LAYOUT = {}
    try:
        raw = json.load(open(os.path.join(WORK, "layout_axes.json"), encoding="utf-8"))
        vals = sorted((v["star"], k) for k, v in raw.items() if v.get("star") is not None)
        n = max(1, len(vals))
        pct = {k: round(100.0 * (i + 1) / n, 1) for i, (_, k) in enumerate(vals)}
        for k, v in raw.items():
            _LAYOUT[k] = dict(
                star=v.get("star"), komoku=v.get("komoku"), sansan=v.get("sansan"),
                mokuhazushi=v.get("mokuhazushi"), takamoku=v.get("takamoku"),
                games=v.get("games"), corner=v.get("corner"),
                first=v.get("first") or {}, first_n=v.get("first_n"),
                pct=pct.get(k))
    except Exception:
        pass
    return _LAYOUT


_STRUCT = None


def load_struct():
    """E17 布局结构：占角之后先挂还是先守，点三三/小飞挂/守角占比。"""
    global _STRUCT
    if _STRUCT is not None:
        return _STRUCT
    _STRUCT = {}
    try:
        raw = json.load(open(os.path.join(WORK, "layout_struct.json"), encoding="utf-8"))
        vals = sorted((v["sansan"], k) for k, v in raw.items() if v.get("sansan") is not None)
        n = max(1, len(vals))
        pct = {k: round(100.0 * (i + 1) / n, 1) for i, (_, k) in enumerate(vals)}
        for k, v in raw.items():
            _STRUCT[k] = dict(sansan=v.get("sansan"), knight=v.get("knight"),
                              encl=v.get("encl"), d1=v.get("d1"),
                              corners=v.get("corners"), games=v.get("games"),
                              pct=pct.get(k))
    except Exception:
        pass
    return _STRUCT


_ROSTER_CN = None


def roster_cn():
    """罗马字 → 中文名（来自 棋手库_v1.csv），供名字解析与前端显示。"""
    global _ROSTER_CN
    if _ROSTER_CN is not None:
        return _ROSTER_CN
    _ROSTER_CN = {}
    try:                      # 档案棋手页抽取的中文名（覆盖更广）
        _ROSTER_CN.update(json.load(open(os.path.join(WORK, "name_map.json"), encoding="utf-8")))
    except Exception:
        pass
    try:
        import csv
        with open(os.path.join(ROOT, "棋手库_v1.csv"), encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                ro = (r.get("name_ro") or "").strip()
                cn = (r.get("name_cn") or "").strip()
                if ro and cn:
                    _ROSTER_CN[ro] = cn
    except Exception:
        pass
    return _ROSTER_CN


def _cn_ok(s):
    """档案里的中文名字段大量是「未收录（待核验）」这类占位，不能当成名字用。"""
    s = (s or "").strip()
    return bool(s) and not ("未收录" in s or "未提供" in s or "待核验" in s)


_ROSTER_ROWS = None


def roster_rows():
    """棋手库名册（罗马字 → 整行），名字解析与档案卡都要用。"""
    global _ROSTER_ROWS
    if _ROSTER_ROWS is not None:
        return _ROSTER_ROWS
    d = {}
    try:
        import csv
        with open(os.path.join(ROOT, "棋手库_v1.csv"), encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                ro = (r.get("name_ro") or "").strip()
                if ro:
                    d[ro] = r
    except Exception:
        pass
    _ROSTER_ROWS = d
    return d


def resolve_player(name):
    """把用户输入的名字落到特征表的键上：中文名、罗马字、大小写、唯一子串都认。

    档案里确有重名（林汉杰、中野宽也、李维各有两条），所以中文名命中多个键时
    取有画像且对局多的那个；都没有画像就返回 None（宁可不认，也不张冠李戴）。
    """
    doc = load_doc() or {}
    P = doc.get("players") or {}
    if not name:
        return None
    n = str(name).strip()
    if n in P:
        return n
    if not _cn_ok(n):
        return None
    cands = [ro for ro, cn in roster_cn().items() if cn == n]
    if cands:
        # 有画像的优先，其次按档案对局数：同一个中文名在档案里可能对到两个人
        def _weight(k):
            v = P.get(k) or {}
            if v.get("n_games"):
                return 10 ** 6 + v["n_games"]
            try:
                return int(roster_rows().get(k, {}).get("games") or 0)
            except Exception:
                return 0
        cands.sort(key=_weight, reverse=True)
        return cands[0]
    low = n.lower().replace(" ", "").replace("·", "")
    for k in P:
        if k.lower().replace(" ", "") == low:
            return k
    hits = [k for k in P if low and low in k.lower().replace(" ", "")]
    if len(hits) == 1:
        return hits[0]
    return None


def build_library():
    """把特征表、棋手库、风格队列、对局记录合成一份棋手档案，进程内缓存一次。"""
    global _LIB, _STAB, _COHORT
    if _LIB is not None:
        return _LIB

    doc = load_doc() or {}
    feats = doc.get("players") or {}

    nb_players, stability, cohort = {}, {}, None
    try:
        nb = json.load(open(os.path.join(WORK, "style_neighbors.json"), encoding="utf-8"))
        nb_players = nb.get("players") or {}
        stability = nb.get("stability") or {}
        cohort = (nb.get("meta") or {}).get("cohort")
    except Exception:
        pass
    _STAB, _COHORT = stability, cohort

    roster = {}
    try:
        import csv
        with open(os.path.join(ROOT, "棋手库_v1.csv"), encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                roster[(r.get("name_ro") or "").strip()] = r
    except Exception:
        pass

    ten = load_tenuki()

    rec = {}
    try:
        with open(os.path.join(WORK, "games_norm.jsonl"), encoding="utf-8") as f:
            for line in f:
                g = json.loads(line)
                win = g.get("winner")
                if win not in ("B", "W"):
                    continue          # 结果缺失/和棋不计入胜负
                for side, tag in (("black", "B"), ("white", "W")):
                    nm = g.get(side)
                    if not nm:
                        continue
                    cell = rec.setdefault(nm, [0, 0])
                    cell[0 if win == tag else 1] += 1
    except Exception:
        pass

    items = []
    for name, v in feats.items():
        r = roster.get(name) or {}
        nx = nb_players.get(name) or {}
        w, l = rec.get(name, [0, 0])
        # 有一条名册记录没有罗马字，键名成了「未提供（站点以中文名记录）」：显示时换回中文名
        disp = (r.get("name_cn") or name) if name.startswith("未提供") else name
        if not _cn_ok(disp):
            disp = name
        cn = (r.get("name_cn") or roster_cn().get(name)
              or (name if re.search(r"[\u4e00-\u9fff]", name) else ""))
        if not _cn_ok(cn):
            cn = ""            # 「未收录（待核验）」这类占位串不能当中文名显示
        items.append(dict(
            name=name,
            display=disp,
            cn=cn,
            school=r.get("school") or "",
            group=r.get("group") or "",
            in_roster=bool(r),
            archive_games=int(r.get("games") or 0),
            n_games=v.get("n_games"),
            n_pos=v.get("n_pos"),
            hit1=v.get("hit1"),
            hit3=v.get("hit3"),
            mean_rank=v.get("mean_rank"),
            star_first=v.get("star_first"),
            line3=v.get("line3"),
            line4=v.get("line4"),
            win=w, loss=l, n_res=(w + l),
            rate=(round(w / (w + l), 3) if (w + l) else None),
            neighbors=[dict(player=x.get("player"),
                            cn=(roster.get(x.get("player")) or {}).get("name_cn") or roster_cn().get(x.get("player")) or "",
                            dist=x.get("dist"))
                       for x in (nx.get("neighbors") or [])[:3]],
            ten=ten.get(r.get("name_cn") or ""),
            thick=load_thick().get(name),
            atk=load_atk().get(name), layout=load_layout().get(name),
            struct=load_struct().get(name),
            pct=nx.get("percentiles") or {},
            values=nx.get("values") or {},
        ))
    # 名册里有、但没进风格队列的（局数不够）：也给一张档案卡，只是没有分位与命中率
    seen = {x["name"] for x in items}
    for name, r in roster.items():
        if not name or name in seen:
            continue
        w, l = rec.get(name, [0, 0])
        items.append(dict(
            name=name,
            display=(r.get("name_cn") or name) if name.startswith("未提供") else name,
            cn=(r.get("name_cn") if _cn_ok(r.get("name_cn")) else ""), school=r.get("school") or "",
            group=r.get("group") or "", in_roster=True,
            archive_games=int(r.get("games") or 0),
            n_games=None, n_pos=None, hit1=None, hit3=None, mean_rank=None,
            star_first=None, line3=None, line4=None,
            win=w, loss=l, n_res=(w + l),
            rate=(round(w / (w + l), 3) if (w + l) else None),
            neighbors=[], ten=ten.get(r.get("name_cn") or ""),
            thick=load_thick().get(name), atk=load_atk().get(name),
            layout=load_layout().get(name), struct=load_struct().get(name),
            pct={}, values={},
        ))
    items.sort(key=lambda x: -(x.get("n_games") or 0))
    _LIB = items
    return items


NO_ENGINE = ("引擎未就绪：engine/katago.exe 或模型文件缺失。"
             "对弈与逐手分析不可用，棋手档案浏览仍然可用。")
NO_ANALYSIS = ("分析引擎未就绪：缺少 katago 或 analysis 配置。"
               "风格预测与复盘不可用，档案浏览仍然可用。")


class Engine:
    """一个常驻 GTP 进程；每个请求 clear_board 后重放，避免脏状态。"""

    def __init__(self, model, cfg):
        self.model, self.cfg = model, cfg
        self.proc = None
        self.lock = threading.Lock()
        self.timed_out = False

    TIMEOUT = 300.0

    def _start(self):
        if self.proc and not self.timed_out and self.proc.poll() is None:
            return
        self.timed_out = False
        self.proc = subprocess.Popen(
            [os.path.join(ENG, "katago.exe"), "gtp", "-model", self.model, "-config", self.cfg],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", bufsize=1)

    def _watch(self, secs):
        """看门狗：引擎卡住时杀掉进程，让 readline 立刻返回，而不是永远挂着。"""
        proc = self.proc
        self.timed_out = False

        def fire():
            self.timed_out = True
            try:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=3)
            except Exception:
                pass

        timer = threading.Timer(secs, fire)
        timer.daemon = True
        timer.start()
        return timer

    def cmd(self, s):
        self._start()
        self.proc.stdin.write(s + "\n")
        self.proc.stdin.flush()
        timer = self._watch(self.TIMEOUT)
        out = []
        try:
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    break
                line = line.rstrip("\n")
                if line == "":
                    break
                out.append(line)
        finally:
            timer.cancel()
        if self.timed_out:
            raise RuntimeError("棋引擎 %d 秒没有响应，已终止，下一条请求会重新拉起" % self.TIMEOUT)
        joined = "\n".join(out)
        if joined.startswith("?"):
            raise RuntimeError(f"GTP 拒绝 {s!r}: {joined}")
        return joined.lstrip("= ").strip()

    def sync(self, moves, size, komi):
        self._start()
        self.cmd(f"boardsize {size}")
        self.cmd("clear_board")
        self.cmd(f"komi {komi}")
        for i, m in enumerate(moves):
            color = "B" if i % 2 == 0 else "W"
            self.cmd(f"play {color} {m}")

    def genmove(self, moves, size, komi, visits, color):
        with self.lock:
            self.sync(moves, size, komi)
            try:
                self.cmd(f"kata-set-param maxVisits {visits}")
            except Exception:
                pass
            mv = self.cmd(f"genmove {color}")
            return "pass" if mv.lower().startswith("pass") else mv.upper()


class Analysis:
    """常驻 analysis 进程：一条 query 一行 JSON，省掉每次启动加载模型的开销。"""

    def __init__(self, model, cfg):
        self.model, self.cfg = model, cfg
        self.proc = None
        self.lock = threading.Lock()
        self.cache = {}
        self.timed_out = False

    TIMEOUT = 240.0

    def _start(self):
        if self.proc and not self.timed_out and self.proc.poll() is None:
            return
        self.timed_out = False
        self.proc = subprocess.Popen(
            [os.path.join(ENG, "katago.exe"), "analysis",
             "-model", self.model, "-config", self.cfg],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", bufsize=1)

    def _query(self, q):
        self._start()
        self.proc.stdin.write(json.dumps(q) + "\n")
        self.proc.stdin.flush()
        proc = self.proc
        self.timed_out = False

        def fire():
            self.timed_out = True
            try:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=3)
            except Exception:
                pass

        timer = threading.Timer(self.TIMEOUT, fire)
        timer.daemon = True
        timer.start()
        try:
            return self._read_response()
        finally:
            timer.cancel()

    def _read_response(self):
        while True:
            line = self.proc.stdout.readline()
            if not line:
                if self.timed_out:
                    raise RuntimeError("分析引擎 %d 秒没有响应，已终止，下一条请求会重新拉起" % self.TIMEOUT)
                raise RuntimeError("analysis 进程退出")
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue

    def policy(self, moves, size=19, komi=7.5, visits=1):
        key = (tuple(m.upper() for m in moves), size, komi, visits)
        with self.lock:
            if key in self.cache:
                return self.cache[key]
            q = dict(id="q", moves=[["b" if i % 2 == 0 else "w", m.upper()]
                                    for i, m in enumerate(moves)],
                     rules="chinese", komi=komi, boardXSize=size, boardYSize=size,
                     analyzeTurns=[len(moves)], maxVisits=visits, includePolicy=True)
            r = self._query(q)
            if not r.get("policy"):
                raise RuntimeError("引擎未返回策略：" + json.dumps(r.get("error", r))[:300])
            out = (r["policy"], r.get("rootInfo", {}), r.get("moveInfos", []))
            if len(self.cache) > 400:
                self.cache.clear()
            self.cache[key] = out
            return out

    def policy_turns(self, moves, size=19, komi=7.5, visits=1):
        """一条 query 拿整局每一点的策略（analyzeTurns），复盘用。"""
        n = len(moves)
        if n <= 0:
            return {}
        self._start()
        q = dict(id="qt", moves=[["b" if i % 2 == 0 else "w", m.upper()]
                                 for i, m in enumerate(moves)],
                 rules="chinese", komi=komi, boardXSize=size, boardYSize=size,
                 analyzeTurns=list(range(0, n)), maxVisits=visits, includePolicy=True)
        with self.lock:
            self.proc.stdin.write(json.dumps(q) + "\n")
            self.proc.stdin.flush()
            got, read = {}, 0
            while len(got) < n and read < 4 * n + 8:
                line = self.proc.stdout.readline()
                read += 1
                if not line:
                    raise RuntimeError("analysis 进程退出")
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if d.get("id") != "qt":
                    continue
                t = d.get("turnNumber")
                if t is None:
                    continue
                got[t] = d.get("policy") or []
        return got

    def winrates(self, moves, size=19, komi=7.5, visits=30):
        """整盘逐手胜率（黑方视角，analysis_s1.cfg 的 reportAnalysisWinratesAs = BLACK）。"""
        n = len(moves)
        if n <= 0:
            return {}
        qid = "pg-%d-%d" % (n, int(time.time() * 1000) % 100000)
        q = dict(id=qid, moves=[["b" if i % 2 == 0 else "w", m.upper()]
                               for i, m in enumerate(moves)],
                 rules="chinese", komi=komi, boardXSize=size, boardYSize=size,
                 analyzeTurns=list(range(0, n + 1)), maxVisits=visits,
                 includePolicy=False)
        self._start()
        with self.lock:
            self.proc.stdin.write(json.dumps(q) + "\n")
            self.proc.stdin.flush()
            got, read = {}, 0
            while len(got) < n + 1 and read < 6 * n + 20:
                line = self.proc.stdout.readline()
                read += 1
                if not line:
                    raise RuntimeError("analysis 进程退出")
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if d.get("id") != qid:
                    if d.get("error"):
                        raise RuntimeError(str(d.get("error"))[:200])
                    continue
                t = d.get("turnNumber")
                ri = d.get("rootInfo") or {}
                if t is None or ri.get("winrate") is None:
                    continue
                mi = d.get("moveInfos") or []
                got[int(t)] = dict(w=float(ri.get("winrate")),
                                   lead=float(ri.get("scoreLead") or 0.0),
                                   visits=int(ri.get("visits") or 0),
                                   best=(mi[0].get("move") if mi else None),
                                   bestwr=(float(mi[0].get("winrate")) if mi else None))
        return got


DOC = {"data": None, "mtime": 0}
POPPT = {"key": None, "pts": None, "total": 1}


def load_doc():
    path = os.path.join(WORK, "style_feats.json")
    if not os.path.exists(path):
        return None
    mt = os.path.getmtime(path)
    if DOC["data"] is None or mt != DOC["mtime"]:
        DOC["data"] = json.load(open(path, encoding="utf-8"))
        DOC["mtime"] = mt
        POPPT["key"] = None
    return DOC["data"]


def pop_points(doc):
    if POPPT["key"] is not id(doc):
        tot, n = {}, 0
        for p in (doc.get("players") or {}).values():
            for k, v in (p.get("pt") or {}).items():
                tot[k] = tot.get(k, 0) + v
                n += v
        POPPT.update(key=id(doc), pts=tot, total=max(1, n))
    return POPPT["pts"], POPPT["total"]


def xy_of(m):
    return COLS.index(m[0]), 19 - int(m[1:]) if len(m) > 1 else 0


def line_of(x, y):
    return min(x, 18 - x, y, 18 - y) + 1


NB = {"data": None, "mtime": 0.0}


def load_nb():
    """风格分位与最近邻（pipeline/p26_style_neighbors.py 的产物）。"""
    path = os.path.join(WORK, "style_neighbors.json")
    if not os.path.exists(path):
        return None
    mt = os.path.getmtime(path)
    if NB["data"] is None or mt != NB["mtime"]:
        NB["data"] = json.load(open(path, encoding="utf-8"))
        NB["mtime"] = mt
    return NB["data"]


def similar_for(name):
    """某人的分位 + 最像的 3 人；不在队列里时只给分位或空。"""
    d = load_nb()
    if not d:
        return None
    feats = d["meta"]["features"]
    ref, w = d["reference"], d["meta"]["weights"]
    row = (d["players"].get(name) or {}).get("values")
    if row is None:
        row = (d["others"].get(name) or {}).get("values")
    if row is None:
        return None
    pct = {}
    for f in feats:
        v, lst = row.get(f), ref.get(f) or []
        if v is None or not lst:
            pct[f] = None
            continue
        i = bisect.bisect_left(lst, v)
        pct[f] = round(100.0 * i / max(1, len(lst) - 1), 1)
    nb = ((d["players"].get(name) or {}).get("neighbors") or [])
    if row is not None and name not in (d["players"] or {}):
        # 队列外：用队列均值/方差把值标准化，再和队列里的邻居比
        mu, sd = d["meta"]["mean"], d["meta"]["sd"]
        z = {f: ((row.get(f) - mu[f]) / sd[f] if row.get(f) is not None and sd.get(f) else 0.0)
             for f in feats}
        best = []
        for other, rec in d["players"].items():
            if other == name:
                continue
            zo = {f: ((rec["values"].get(f) - mu[f]) / sd[f]
                      if rec["values"].get(f) is not None and sd.get(f) else 0.0) for f in feats}
            dist = math.sqrt(sum(w[f] * (zo[f] - z[f]) ** 2 for f in feats) / sum(w.values()))
            best.append((dist, other))
        best.sort()
        nb = [dict(player=o, dist=round(x, 3)) for x, o in best[:3]]
    return dict(percentiles=pct, values=row, neighbors=nb[:3],
                stability=d.get("stability"), cohort=d["meta"]["cohort"])


TILT = {"w": None, "mtime": 0.0}


def load_tilt():
    """学习到的"人类形状偏好"权重（pipeline/s11_tilt.py 的产物）。"""
    path = os.path.join(WORK, "tilt.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None
    if TILT["mtime"] != mt:
        try:
            d = json.load(open(path, encoding="utf-8"))
            w = (d.get("global_w") or {}).get("w")
            TILT["w"] = [float(v) for v in w] if w else None
            TILT["mtime"] = mt
        except Exception:
            TILT["w"] = None
    return TILT["w"]


def _group(B, x, y, size):
    """(x,y) 所在同色棋串及其气数。"""
    c = B[y][x]
    seen = {(x, y)}
    stack = [(x, y)]
    lib = 0
    libs = set()
    while stack:
        cx, cy = stack.pop()
        for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            if nx < 0 or ny < 0 or nx >= size or ny >= size:
                continue
            v = B[ny][nx]
            if v == 0:
                libs.add((nx, ny))
            elif v == c and (nx, ny) not in seen:
                seen.add((nx, ny))
                stack.append((nx, ny))
    return seen, len(libs)


def play_on(B, x, y, c, size=19):
    """在盘面上落一子并提掉无气的敌子（就地修改）。"""
    B[y][x] = c
    for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
        if 0 <= nx < size and 0 <= ny < size and B[ny][nx] == -c:
            grp, libs = _group(B, nx, ny, size)
            if not libs:
                for gx, gy in grp:
                    B[gy][gx] = 0


def replay_board(moves, size=19):
    """按 GTP 着法重放，返回 (盘面, 最后一手)。只用于算形状特征，不判胜负。"""
    B = [[0] * size for _ in range(size)]
    last = None
    for i, m in enumerate(moves):
        try:
            x, y = xy_of(m)
        except (ValueError, IndexError):
            continue
        if not (0 <= x < size and 0 <= y < size):
            continue
        c = 1 if i % 2 == 0 else -1
        B[y][x] = c
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < size and 0 <= ny < size and B[ny][nx] == -c:
                grp, libs = _group(B, nx, ny, size)
                if not libs:
                    for gx, gy in grp:
                        B[gy][gx] = 0
        last = (x, y)
    return B, last


GDB = {"meta": None, "mv": None, "by": None, "mtime": 0.0}


ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def date_key(d):
    """按归一化日期排序：只有年/月的补 01 参与比较，不可解析的排最后。"""
    n = norm_date(d)
    if not n:
        return "0000-00-00"
    return n if len(n) == 10 else (n + "-01" if len(n) == 7 else n + "-01-01")


def norm_date(d):
    """源谱日期写法很杂，统一成 YYYY-MM-DD / YYYY-MM / YYYY。

    实测见过的写法：2009-12-24、2020.1.13、2019/1/8、20080401、2011-01-26,27
    （多日赛）、30/06/2013、20-07-2019、3.11.2014、1926-9-27~10-18、2010 年、
    以及「0年0月0日 上午 0:0」这类脏数据。日/月都有歧义又无法判断时只保留年份——
    宁可少一天，也不要把 3 月 11 日写成 11 月 3 日。
    """
    s = (d or "").strip()
    if not s or s.count("\ufffd"):
        return ""
    s = s.replace("年", "-").replace("月", "-").replace("日", "-")
    s = re.split(r"[,~（(]|\s", s)[0].strip(" -./")
    if not s:
        return ""

    def ymd(y, mo, da):
        if 1600 <= y <= 2025 and 1 <= mo <= 12 and 1 <= da <= 31:
            return "%04d-%02d-%02d" % (y, mo, da)
        return ""

    m = re.match(r"^(\d{4})(\d{2})(\d{2})$", s)          # 20080401
    if m:
        return ymd(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.match(r"^(\d{4})[-./](\d{1,2})[-./](\d{1,2})$", s)
    if m:
        return ymd(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.match(r"^(\d{1,2})[-./](\d{1,2})[-./](\d{4})$", s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12 and b <= 12:
            return ymd(y, b, a)                              # 30/06/2013
        if b > 12 and a <= 12:
            return ymd(y, a, b)                              # 06/30/2013
        return "%04d" % y if 1600 <= y <= 2025 else ""       # 日月都像月份：只留年
    m = re.match(r"^(\d{4})[-./](\d{1,2})$", s)             # 1842-03
    if m and 1600 <= int(m.group(1)) <= 2025 and 1 <= int(m.group(2)) <= 12:
        return "%04d-%02d" % (int(m.group(1)), int(m.group(2)))
    m = re.match(r"^(\d{4})$", s)                            # 只有年份
    if m and 1600 <= int(m.group(1)) <= 2025:
        return m.group(1)
    return ""



def date_ok(d):
    """源谱里有 422 局日期明显错误（如 2026 年还在下的旧谱），选局时不展示。"""
    return bool(norm_date(d))


def load_games():
    """读 games_clean（元信息）+ parsed（着手），按棋手建索引；无子棋局剔除。

    新装环境没有档案时不能 500：返回空索引，前端提示「没有可复盘的存档对局」。
    """
    path = os.path.join(WORK, "games_clean.jsonl")
    try:
        mc = os.path.getmtime(path)
    except OSError:
        mc = -1.0
    if GDB["meta"] is not None and GDB["mtime"] == mc:
        return GDB
    meta, by, mv = {}, {}, {}
    if mc >= 0:
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    g = json.loads(line)
                    if (g.get("handicap") or 0) != 0:
                        continue
                    for k in ("result", "event", "black", "white"):
                        if g.get(k):
                            g[k] = fix_text(g[k])
                    meta[g["id"]] = g
                    for nm in (g.get("black"), g.get("white")):
                        if nm:
                            by.setdefault(nm, []).append(g["id"])
        except (OSError, ValueError):
            pass
        try:
            with open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    r = json.loads(line)
                    i = r.get("id")
                    if i in meta and r.get("mv"):
                        mv[i] = r["mv"]
        except (OSError, ValueError):
            pass
    GDB.update(meta=meta, mv=mv, by=by, mtime=mc)
    return GDB
    meta, by = {}, {}
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        if (g.get("handicap") or 0) != 0:
            continue
        meta[g["id"]] = g
        for nm in (g.get("black"), g.get("white")):
            if nm:
                by.setdefault(nm, []).append(g["id"])
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        i = r.get("id")
        if i in meta and r.get("mv"):
            mv[i] = r["mv"]
    GDB.update(meta=meta, mv=mv, by=by, mtime=mc)
    return GDB


def tilt_dot(B, x, y, last, t, w, size=19):
    """与 pipeline/s11_tilt.py 的 feats() 完全同口径。"""
    dx, dy = min(x, size - 1 - x), min(y, size - 1 - y)
    line = min(dx, dy) + 1
    f = [0.0] * 8
    if line == 3:
        f[0] = 1.0
    elif line == 4:
        f[1] = 1.0
    elif line == 5:
        f[2] = 1.0
    own = opp = 0
    for ax in (x - 1, x, x + 1):
        if ax < 0 or ax >= size:
            continue
        for ay in (y - 1, y, y + 1):
            if ay < 0 or ay >= size or (ax == x and ay == y):
                continue
            v = B[ay][ax]
            if v > 0:
                own += 1
            elif v < 0:
                opp += 1
    turn = 1 if t % 2 == 1 else -1      # t 是 1 起的手数
    f[3] = (own if turn > 0 else opp) / 4.0
    f[4] = (opp if turn > 0 else own) / 4.0
    f[5] = (dx + dy) / 9.0
    if last is not None:
        f[6] = math.exp(-max(abs(x - last[0]), abs(y - last[1])) / 2.5)
    f[7] = math.exp(-max(abs(x - (size // 2)), abs(y - (size // 2))) / 6.0)
    return sum(a * b for a, b in zip(w, f))


_GT_RE = re.compile(r"^(?:[A-HJ-T](?:[1-9]|1[0-9])|PASS)$")


def norm_moves(raw):
    """前端传 [["B","Q16"],...] 或 ["Q16",...]，统一成 GTP 着法列表。

    非字符串、非法坐标一律丢弃（旧版会把 "abc" 拆成 a/b/c 送给引擎，
    引擎报错后变成 500）。最多保留 500 手，超出的对局本身也不正常。
    """
    if not isinstance(raw, (list, tuple)):
        return []
    out = []
    for m in list(raw)[:500]:
        if isinstance(m, (list, tuple)) and len(m) >= 2:
            s = m[1]
        else:
            s = m
        if not isinstance(s, str):
            continue
        s = s.strip().upper()
        if _GT_RE.match(s):
            out.append(s)
    return out


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def num(v, default, lo=None, hi=None, cast=float):
    """把外部参数收成一个合法数字：坏值用默认，NaN/Inf 用默认，再夹到区间。"""
    try:
        x = cast(v)
    except (TypeError, ValueError, OverflowError):
        return default
    if x != x or x in (float("inf"), float("-inf")):
        return default
    if lo is not None:
        x = max(lo, x)
    if hi is not None:
        x = min(hi, x)
    return x


def komi_of(v, default=7.5):
    """贴目 0 是合法值（古谱/让子），不能用 `or` 兜底成 7.5。"""
    if v is None or v == "":
        return float(default)
    try:
        return float(v)
    except (TypeError, ValueError):
        return float(default)


_MOJI = re.compile(r"[ÃÂåæçèé¤]")
def fix_text(s):
    """老档案的文本被按 latin-1 二次解码过：'é»\x91è¶\x85æ\x97¶' → '黑超时'。"""
    if not s or not _MOJI.search(s):
        return s
    try:
        t = s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s
    return t if re.search(r"[\u4e00-\u9fff]", t) else s


class Handler(SimpleHTTPRequestHandler):
    engine = None
    analysis = None

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=APP, **kw)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        enc = ""
        if len(body) > 32768 and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            import gzip
            body = gzip.compress(body, 6)
            enc = "gzip"
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if enc:
            self.send_header("Content-Encoding", enc)
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass          # 前端取消/刷新时连接已断，不该刷一堆 traceback

    def _api_get(self, p):
        """返回 dict；未知接口返回 None。异常由 do_GET 统一兜成 JSON。"""
        if p == "/api/players":
            doc = load_doc() or {}
            rows = []
            for name, v in (doc.get("players") or {}).items():
                rows.append(dict(name=name, cn=roster_cn().get(name) or "",
                                 n_games=v.get("n_games"), n_pos=v.get("n_pos"),
                                 hit1=v.get("hit1"), line4=v.get("line4"),
                                 mean_rank=v.get("mean_rank")))
            rows.sort(key=lambda r: -(r.get("n_games") or 0))
            return dict(players=rows, n=len(rows),
                        roster_n=len(build_library()),
                        meta=doc.get("meta") or {},
                        err=None if rows else "特征表为空，先跑 pipeline/s7_features.py")
        if p == "/api/library":
            items = build_library()
            return dict(n=len(items), items=items,
                        stability=_STAB, cohort=_COHORT,
                        note="按 10 项可量化特征建档；仅统计意义上近似，不代表棋手本人。")
        if p == "/api/games":
            q = parse_qs(urlparse(self.path).query)
            raw = q.get("player", [""])[0].strip()
            # 名单外的档案名（古谱、无特征棋手）直接用原名查，别被 resolve 成空串
            nm = resolve_player(raw) or raw
            limit = int(num(q.get("limit", ["30"])[0], 30, 1, 500, int))
            return self.games(nm or "", limit)
        if p == "/api/game":
            # 深链反查：只知道 id，也要能定位到棋手和这盘棋
            q = parse_qs(urlparse(self.path).query)
            gid = (q.get("id", [""])[0] or "").strip()
            g = load_games()
            m = g["meta"].get(gid)
            if not m:
                return dict(id=gid, player="", err="档案里没有这局（让子局、无着手或 id 写错）")
            feats = (load_doc() or {}).get("players") or {}
            sides = [x for x in (m.get("black"), m.get("white")) if x]
            who = next((x for x in sides if x in feats), sides[0] if sides else "")
            return dict(id=gid, player=who, black=m.get("black"), white=m.get("white"),
                        date=norm_date(m.get("date")), event=m.get("event"),
                        result=m.get("result"), moves=m.get("moves"), komi=m.get("komi"))
        if p == "/api/moves":
            q = parse_qs(urlparse(self.path).query)
            return self.moves_of(q.get("id", [""])[0])
        if p == "/api/health":
            # 排障用：一眼看出「是没数据、没引擎，还是都正常」。
            g = GDB
            doc = load_doc() or {}
            eng = getattr(self, "engine", None)
            ana = getattr(self, "analysis", None)
            return dict(
                ok=True, version=VERSION, uptime=round(time.time() - STARTED),
                players=len(doc.get("players") or {}), library=len(build_library()),
                roster=len(roster_rows()),
                games=len(g["meta"] or {}), with_moves=len(g["mv"] or {}),
                engine=bool(eng and eng.proc and eng.proc.poll() is None),
                analysis=bool(ana and ana.proc and ana.proc.poll() is None),
                has_work=os.path.isdir(WORK), has_engine_dir=os.path.isdir(ENG),
                has_feats=os.path.exists(os.path.join(WORK, "style_feats.json")))
        return None

    def do_GET(self):
        p = urlparse(self.path).path
        if p.startswith("/api/"):
            try:
                r = self._api_get(p)
            except (ValueError, TypeError, OverflowError) as e:
                return self._json(dict(error="参数不合法：%s" % e), 400)
            except Exception as e:
                return self._json(dict(error="服务端错误：%s" % e), 500)
            if r is None:
                return self._json(dict(error="未知接口"), 404)
            return self._json(r)
        # 空字节会让 open() 直接抛 ValueError，连接被掐断、客户端拿到空响应
        if "\x00" in p or "%00" in p.lower():
            return self.send_error(400)
        # app/ 是静态根：下划线开头的临时产物、引擎日志、__pycache__ 不该被外部读到
        segs = [x for x in p.split("/") if x]
        if any(x.startswith(("_", ".")) or x in ("analysis_logs", "gtp_logs", "__pycache__")
               for x in segs):
            return self.send_error(404)
        if p in ("/desktop", "/desktop/"):
            self.path = "/desktop.html"
        if p in ("/", ""):
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        p = urlparse(self.path).path
        n = int(self.headers.get("Content-Length", 0) or 0)
        if n > 4 * 1024 * 1024:
            # 先把过大的请求体读掉再回 413，否则客户端还在写、服务端已经关了，
            # 浏览器/urllib 会看到连接被重置而不是一条清楚的错误。
            left = n
            while 0 < left <= 16 * 1024 * 1024:
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    break
                left -= len(chunk)
            self.close_connection = True
            return self._json(dict(error="请求体过大（上限 4MB）"), 413)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._json(dict(error="请求体不是合法 JSON"), 400)
        if not isinstance(body, dict):
            return self._json(dict(error="请求体必须是 JSON 对象"), 400)
        try:
            if p == "/api/ai":
                return self._json(self.ai(body))
            if p == "/api/predict":
                return self._json(self.predict(body))
            if p == "/api/compare":
                return self._json(self.compare(body))
            if p == "/api/review":
                return self._json(self.review(body))
            if p == "/api/postgame":
                return self._json(self.postgame(body))
        except (ValueError, TypeError, OverflowError) as e:
            return self._json(dict(error="参数不合法：%s" % e), 400)
        except Exception as e:
            return self._json(dict(error=str(e)), 500)
        return self._json(dict(error="未知接口"), 404)

    # ---- AI 落子 ----
    def ai(self, b):
        if self.engine is None:
            return dict(error=NO_ENGINE)
        moves = norm_moves(b.get("moves"))
        try:
            size = int(b.get("size", 19))
        except (TypeError, ValueError):
            size = 19
        komi = float(num(b.get("komi", 7.5), 7.5, -100, 100))
        visits = int(num(b.get("visits", 200), 200, 1, 2000, int))
        if size != 19:
            # 引擎切换棋盘尺寸要重载模型（实测 5 秒），而棋谱与棋风档案都是 19 路：
            # 直接拒绝，既诚实又不会把下一次 19 路请求拖慢。
            return dict(error="AI 对弈目前只支持 19 路", size=size)
        color = "B" if len(moves) % 2 == 0 else "W"
        try:
            mv = self.engine.genmove(moves, size, komi, visits, color)
        except Exception as e:
            return dict(error="引擎拒绝这个请求：%s" % e)
        return dict(move=mv, color=color, visits=visits)

    # ---- 棋风预测 ----
    def predict(self, b):
        if self.analysis is None:
            return dict(error=NO_ANALYSIS)
        moves = norm_moves(b.get("moves"))
        name = resolve_player(b.get("player"))
        if not b.get("player"):
            return dict(error="先选一位棋手，再问「他会怎么下」")
        size = int(num(b.get("size", 19), 19, 9, 19, int))
        komi = float(num(b.get("komi", 7.5), 7.5, -100, 100))
        top = int(num(b.get("top", 6), 6, 1, 20, int))
        lam = float(num(b.get("lam", 1.0), 1.0, 0.0, 10.0))
        if size != 19:
            return dict(error="棋风预测目前只支持 19 路", size=size)
        t = len(moves) + 1

        doc = load_doc()
        if not doc:
            return dict(error="风格特征表还没生成：先跑 pipeline/s7_features.py")
        P = doc.get("players") or {}
        if name not in P:
            if name:
                row = roster_rows().get(name) or {}
                return dict(error="「%s」没有落子画像（档案 %s 局，够不上建模门槛）"
                                 % (row.get("name_cn") or name, row.get("games") or "少量"),
                            player=b.get("player"))
            return dict(error="棋手库未收录该棋手", player=b.get("player"),
                        hint="可以写中文名（柯洁）或罗马字（Ke Jie）",
                        players=sorted(P)[:20])
        me, pop = P[name], (doc.get("population") or {})
        ppts, ptot = pop_points(doc)

        try:
            pol, root, _ = self.analysis.policy(moves, size, komi, 1)
        except Exception as e:
            return dict(error="引擎读不了这个局面（着法可能非法或手数过多）：%s" % e,
                        player=name, move_number=t)
        cand = sorted(((idx_to_gtp(i), pol[i]) for i in range(min(361, len(pol)))),
                      key=lambda z: -z[1])
        rank = {m: k + 1 for k, (m, _) in enumerate(cand)}

        # 布局偏好的权重随手数衰减：30 手内满强度，80 手后归零
        fade = 1.0 if t <= 30 else max(0.0, (80 - t) / 50.0)
        lam_line, lam_pt = 0.60 * fade * lam, 0.30 * fade * lam

        tw = load_tilt() if b.get("tilt", True) else None
        if tw:
            board, lastmv = replay_board(moves, size)

        scored = []
        for m, prior in cand[:60]:
            x, y = xy_of(m)
            L = line_of(x, y)
            mine_l = me.get("line%d" % L) if L in (3, 4, 5) else None
            if mine_l is None:
                r_line = 1.0
            else:
                pl = (pop.get("line%d" % L) or {}).get("mean") or 0.0
                r_line = clamp((mine_l + 0.006) / (pl + 0.006), 0.6, 1.7)
            idx = str(x * 19 + y)
            cnt = (me.get("pt") or {}).get(idx, 0)
            tot = max(1, me.get("pt_tot") or 1)
            r_pt = clamp(((cnt / tot) + 2e-4) / ((ppts.get(idx, 0) / ptot) + 2e-4), 0.55, 1.8)
            w = prior * (r_line ** lam_line) * (r_pt ** lam_pt)
            hm = 1.0
            if tw:
                hm = math.exp(min(50.0, tilt_dot(board, x, y, lastmv, t, tw, size)))
                w *= hm
            scored.append((m, w, prior, rank[m], r_line, r_pt, cnt, hm))
        scored.sort(key=lambda z: -z[1])
        tot_w = sum(s[1] for s in scored) or 1.0
        out = [dict(move=m, p=round(w / tot_w, 4), raw_policy=round(pr, 4),
                    policy_rank=k, style_ratio=round(rl * rp, 2), n_here=cnt,
                    human_ratio=round(hm, 2), line=line_of(*xy_of(m)))
               for m, w, pr, k, rl, rp, cnt, hm in scored[:top]]

        b0 = out[0] if out else None
        L = b0["line"] if b0 else 0
        basis = dict(
            line=(str(L) + "线" if 3 <= L <= 5 else "非三四五线"),
            mine=round((me.get("line%d" % L) or 0), 4) if L in (3, 4, 5) else None,
            all=round(((pop.get("line%d" % L) or {}).get("mean") or 0), 4) if L in (3, 4, 5) else None,
            n_here=b0["n_here"] if b0 else 0,
            fade=round(fade, 2),
        )
        profile = dict(
            n_games=me.get("n_games"), n_pos=me.get("n_pos"),
            hit1=me.get("hit1"), hit1_all=(pop.get("hit1") or {}).get("mean"),
            mean_rank=me.get("mean_rank"), mean_rank_all=(pop.get("mean_rank") or {}).get("mean"),
            line3=me.get("line3"), line4=me.get("line4"), line5=me.get("line5"),
            line3_all=(pop.get("line3") or {}).get("mean"),
            line4_all=(pop.get("line4") or {}).get("mean"),
            line5_all=(pop.get("line5") or {}).get("mean"),
            star_first=me.get("star_first"),
            star_first_all=(pop.get("star_first") or {}).get("mean"),
            corner=me.get("corner"),
            z=me.get("z"),
        )
        note = ("统计风格模拟，非棋手本人。候选 = 引擎先验 × 该棋手线位/落点偏好（%d 手后归零，"
                "此刻 fade=%.2f）%s。" % (80, fade,
                "× 全局人类形状偏好（2.6 万留出局面实测首选命中 50.2%→51.1%）" if tw else ""))
        try:
            import pressure as _pz
            freedom = _pz.pressure(moves)
        except Exception as _e:
            import traceback
            traceback.print_exc()
            freedom = None
        return dict(player=name, move_number=t, color="B" if t % 2 == 1 else "W",
                    candidates=out, basis=basis, profile=profile,
                    similar=similar_for(name), freedom=freedom, note=note)

    # ---- 复盘：某局逐手对照 ----
    def games(self, player, limit=30):
        g = load_games()
        out = []
        for gid in g["by"].get(player) or []:
            m = g["meta"].get(gid)
            if not m or gid not in g["mv"]:
                continue
            n = m.get("moves") or 0
            if n < 100 or n > 420:
                continue
            if not date_ok(m.get("date")):
                continue
            out.append(dict(id=gid, date=norm_date(m.get("date")), event=m.get("event"),
                            black=m.get("black"), white=m.get("white"),
                            result=m.get("result"), moves=n, komi=m.get("komi")))
        out.sort(key=lambda r: date_key(r.get("date")), reverse=True)
        # n 是「能点开复盘的局数」（手数 100–420 且日期可识别），n_all 是档案里的全部对局
        return dict(player=player, n=len(out), n_all=len(g["by"].get(player) or []),
                    games=out[:limit])

    def moves_of(self, gid):
        """整盘着手（GTP 着法字符串），给前端的回放/复盘用。"""
        g = load_games()
        raw = g["mv"].get(gid)
        if not raw:
            return dict(error="档案里没有这盘棋的着手")
        if PIPELINE not in sys.path:
            sys.path.insert(0, PIPELINE)
        from sgfutil import split_mv, to_gtp
        m = g["meta"].get(gid) or {}
        mv = [to_gtp(v) for _, v in split_mv(raw)]
        return dict(id=gid, black=m.get("black"), white=m.get("white"),
                    date=norm_date(m.get("date")), event=m.get("event"), result=m.get("result"),
                    komi=komi_of(m.get("komi")), size=m.get("size") or 19,
                    n=len(mv), moves=mv)

    def review(self, b):
        if self.analysis is None:
            return dict(error=NO_ANALYSIS)
        gid = str(b.get("id") or "")
        name = resolve_player(b.get("player"))
        g = load_games()
        m = g["meta"].get(gid)
        if not m:
            return dict(error="找不到这局棋")
        sys.path.insert(0, PIPELINE)
        from sgfutil import split_mv, to_gtp
        moves = [to_gtp(v) for _, v in split_mv(g["mv"].get(gid) or "")]
        if len(moves) < 20:
            return dict(error="这局着法不全")
        size = 19
        komi = komi_of(m.get("komi"))
        try:
            pols = self.analysis.policy_turns(moves, size, komi, 1)
        except Exception as e:
            return dict(error="复盘失败：%s" % e)

        doc = load_doc() or {}
        me = (doc.get("players") or {}).get(name) or {}
        pop = doc.get("population") or {}
        ppts, ptot = pop_points(doc)
        tw = load_tilt()

        B = [[0] * size for _ in range(size)]
        last = None
        rows = []
        for t, mv in enumerate(moves, 1):
            try:
                x, y = xy_of(mv)
            except (ValueError, IndexError):
                continue
            if not (0 <= x < size and 0 <= y < size):
                continue
            pol = pols.get(t - 1) or []
            prior = rank = None
            best = None
            if len(pol) >= 361:
                p = pol[:361]
                i = y * size + x                 # policy 索引 = y*19+x
                prior = p[i]
                if prior >= 0:
                    rank = 1 + sum(1 for q in p if q > prior)
                    best = idx_to_gtp(max(range(361), key=lambda k: p[k]))
            fade = 1.0 if t <= 30 else max(0.0, (80 - t) / 50.0)
            ln = line_of(x, y)
            rl = 1.0
            if ln in (3, 4, 5):
                mine = me.get("line%d" % ln)
                pl = (pop.get("line%d" % ln) or {}).get("mean") or 0.0
                if mine is not None:
                    rl = clamp((mine + 0.006) / (pl + 0.006), 0.6, 1.7)
            pt_idx = str(x * size + y)
            cnt = (me.get("pt") or {}).get(pt_idx, 0)
            tot = max(1, me.get("pt_tot") or 1)
            rp = clamp(((cnt / tot) + 2e-4) / ((ppts.get(pt_idx, 0) / ptot) + 2e-4), 0.55, 1.8)
            hm = 1.0
            if tw:
                hm = math.exp(tilt_dot(B, x, y, last, t, tw, size))
                # 归一化：除以该局面策略前 8 点的人味均值，让 1.0 = 本局面平均
                top8 = sorted(range(361), key=lambda k: -p[k])[:8] if len(pol) >= 361 else []
                vals = [math.exp(tilt_dot(B, k % 19, k // 19, last, t, tw, size))
                        for k in top8 if (k % 19, k // 19) != (x, y)]
                if vals:
                    hm /= (sum(vals) + 0) / len(vals) if sum(vals) else 1.0
            rows.append(dict(t=t, move=mv, color="B" if t % 2 else "W",
                             prior=None if prior is None else round(prior, 4),
                             rank=rank, best=best, line=ln,
                             style=round(rl * rp, 2), human=round(hm, 2),
                             point=cnt, point_all=ppts.get(pt_idx, 0)))
            play_on(B, x, y, 1 if t % 2 else -1, size)
            last = (x, y)

        color = "B" if m.get("black") == name else "W"
        own = [r for r in rows if r["color"] == color and r["rank"]]
        n_own = len(own) or 1
        hit1 = sum(1 for r in own if r["rank"] == 1) / n_own
        hit3 = sum(1 for r in own if r["rank"] <= 3) / n_own
        mr = sum(r["rank"] for r in own) / n_own
        hm = sum(r["human"] for r in own) / n_own
        dev = sorted(own, key=lambda r: -r["rank"])[:3]
        summary = dict(
            n=len(rows), n_own=len(own), color=color, has_profile=bool(me),
            hit1=round(hit1, 4), hit3=round(hit3, 4), mean_rank=round(mr, 2),
            human_mean=round(hm, 3),
            player_hit1=me.get("hit1"), pop_hit1=(pop.get("hit1") or {}).get("mean"),
            player_rank=me.get("mean_rank"), pop_rank=(pop.get("mean_rank") or {}).get("mean"),
            dev=[dict(t=r["t"], move=r["move"], rank=r["rank"], best=r["best"]) for r in dev],
        )
        return dict(id=gid, black=m.get("black"), white=m.get("white"),
                    date=norm_date(m.get("date")), event=m.get("event"), result=m.get("result"),
                    komi=komi_of(m.get("komi")), player=name, summary=summary, moves=rows)

    # ---- 多棋手对比 ----
    def compare(self, b):
        if self.analysis is None:
            return dict(error=NO_ANALYSIS)
        pl = b.get("players") or []
        if isinstance(pl, str):
            pl = [pl]
        if not isinstance(pl, (list, tuple)):
            return dict(error="对比棋手要传数组")
        names = [n for n in pl if n][:3]
        if not names:
            return dict(error="没有指定对比棋手")
        items = []
        for n in names:
            r = self.predict(dict(b, player=n))
            if "error" in r:
                items.append(dict(player=n, error=r["error"]))
            else:
                items.append(dict(player=n,
                                  candidates=r["candidates"][:3],
                                  profile=dict(
                                      n_games=r["profile"].get("n_games"),
                                      star_first=r["profile"].get("star_first"),
                                      line4=r["profile"].get("line4"),
                                      mean_rank=r["profile"].get("mean_rank"),
                                      hit1=r["profile"].get("hit1")),
                                  basis=r["basis"]))
        ok = [x for x in items if "error" not in x]
        return dict(move_number=len(norm_moves(b.get("moves"))) + 1,
                    color="B" if len(norm_moves(b.get("moves"))) % 2 == 0 else "W",
                    items=items,
                    note=((ok[0]["basis"] if ok else None) and
                          "同局面对比：每人的概率都按自己的棋风重排并单独归一，"
                          "不能跨棋手相加；色环标出各自首选。统计风格模拟，非棋手本人。"))


    # ---- 对局复盘：逐手引擎胜率 ----
    def postgame(self, b):
        if self.analysis is None:
            return dict(error=NO_ANALYSIS)
        gid = str(b.get("id") or "")
        if gid:
            g = load_games()
            m = g["meta"].get(gid)
            if not m:
                return dict(error="找不到这局棋")
            sys.path.insert(0, PIPELINE)
            from sgfutil import split_mv, to_gtp
            moves = [to_gtp(v) for _, v in split_mv(g["mv"].get(gid) or "")]
            size = 19
            komi = komi_of(m.get("komi"))
        else:
            moves = norm_moves(b.get("moves"))
            size = int(num(b.get("size", 19), 19, 9, 19, int))
            komi = float(num(b.get("komi", 7.5), 7.5, -100, 100))
        if len(moves) < 6:
            return dict(error="至少 6 手才能复盘")
        if len(moves) > 500:
            return dict(error="手数过多（上限 500 手）")
        visits = int(num(b.get("visits", 30), 30, 4, 120, int))
        t0 = time.time()
        try:
            wr = self.analysis.winrates(moves, size, komi, visits)
        except Exception as e:
            return dict(error="复盘失败：%s" % e)
        if not wr:
            return dict(error="引擎没有返回胜率")
        n = len(moves)
        curve = [dict(ply=k, w=round((wr.get(k) or {}).get("w", 0.5) * 1000) / 10)
                 for k in range(0, n + 1)]
        rows = []
        for i, mv in enumerate(moves):
            a, z = wr.get(i), wr.get(i + 1)
            if not a or not z:
                continue
            black = (i % 2 == 0)
            loss = (a["w"] - z["w"]) if black else (z["w"] - a["w"])
            rows.append(dict(ply=i + 1, color="B" if black else "W", move=mv,
                             w_before=round(a["w"] * 1000) / 10,
                             w_after=round(z["w"] * 1000) / 10,
                             loss=round(max(-60.0, min(60.0, loss * 100)), 1),
                             best=a.get("best"),
                             bestwr=round((a.get("bestwr") or 0.0) * 1000) / 10,
                             lead=round(z.get("lead") or 0.0, 1)))
        bl = sorted([r for r in rows if r["loss"] >= 1.5], key=lambda r: -r["loss"])[:6]
        if bl:
            w0 = bl[0]
            verdict = ("最大一次失分在第 %d 手 %s，掉 %.1f 个点；"
                       "那一手引擎首选 %s。" % (w0["ply"], w0["move"], w0["loss"],
                                              w0["best"] or "—"))
        else:
            verdict = "整盘没有明显失分（每手掉点都不到 1.5）。"
        def avg(c):
            xs = [r["loss"] for r in rows if r["color"] == c]
            return round(sum(xs) / len(xs), 2) if xs else 0.0
        return dict(plies=n, komi=komi, visits=visits,
                    seconds=round(time.time() - t0, 1),
                    curve=curve, moves=rows, blunders=bl, verdict=verdict,
                    avg=dict(B=avg("B"), W=avg("W")),
                    note=("胜率按黑方计（0–100 = 黑方胜率），每手 %d visits；"
                          "这是引擎的胜负判断，和棋风模拟是两件事。" % visits))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--model", default=os.path.join(ENG, "b18c384.bin.gz"))
    ap.add_argument("--gtp-cfg", default=os.path.join(ENG, "default_gtp.cfg"))
    ap.add_argument("--ana-cfg", default=os.path.join(ENG, "analysis_s1.cfg"))
    args = ap.parse_args()

    kt = os.path.join(ENG, "katago.exe")
    miss = [x for x in (kt, args.model, args.gtp_cfg) if not os.path.exists(x)]
    if miss:
        print("! 缺少：" + "、".join(os.path.relpath(x, ROOT) for x in miss), flush=True)
        print("! 以「档案模式」启动：对弈/预测/复盘会返回提示，浏览不受影响。", flush=True)
        Handler.engine = Handler.analysis = None
    else:
        Handler.engine = Engine(args.model, args.gtp_cfg)
        Handler.analysis = Analysis(args.model, args.ana_cfg)
    class Server(ThreadingHTTPServer):
        allow_reuse_address = False      # 端口被占时直接报错，避免两个实例抢请求

    try:
        srv = Server(("127.0.0.1", args.port), Handler)
    except OSError as e:
        sys.exit(f"端口 {args.port} 已被占用（{e}）。先关掉旧实例，或换 --port。")
    _d = load_doc()
    n = len((_d or {}).get("players") or {})
    print(f"M1 本地服务  http://127.0.0.1:{args.port}   棋手 {n} 位", flush=True)

    def warm():
        """首屏预热：棋手库、棋谱索引，以及两个引擎进程。

        引擎首次 genmove 要加载模型、初始化 GPU（实测约 5 秒）。不预热的话
        用户下第一手要干等 5 秒，还以为是卡死了。
        """
        t0 = time.time()
        try:
            build_library()
            load_games()
        except Exception as e:
            print("! 预热失败", e, flush=True)
            return
        print("数据预热完成 %.1fs" % (time.time() - t0), flush=True)
        t1 = time.time()

        def warm_engine():
            if Handler.engine is None:
                return
            try:
                Handler.engine.genmove([], 19, 7.5, 8, "B")
            except Exception as e:
                print("! 对弈引擎预热失败（首手会慢几秒）", e, flush=True)

        def warm_analysis():
            if Handler.analysis is None:
                return
            try:
                Handler.analysis.policy([], 19, 7.5, 1)
            except Exception as e:
                print("! 分析引擎预热失败（首次判断会慢几秒）", e, flush=True)

        # 两个进程各自要加载模型，并行预热把 11 秒压到 6 秒左右
        ts = [threading.Thread(target=f, daemon=True) for f in (warm_engine, warm_analysis)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(60)
        print("引擎预热完成 %.1fs" % (time.time() - t1), flush=True)
    threading.Thread(target=warm, daemon=True).start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
