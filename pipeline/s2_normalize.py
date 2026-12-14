"""S2: normalize + clean. Join parsed.jsonl with data/games.csv.
Emits _work/games_norm.jsonl, _work/dropped.jsonl, _work/s2_report.md
"""
import os, re, csv, json, collections

import os as _os
_BASE = _os.environ.get("SHOUTAN_ROOT") or _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
ROOT = _os.path.join(_BASE, "围棋棋谱档案")
WORK = _os.path.join(_BASE, "_work")

# ---------- komi ----------
UNIT_CHARS = "目子Ŀ盯点"

def parse_komi(raw, ru):
    """Return (points, unit_tag, source_tag).
    Rule: pro komi is always a multiple of 0.5 (in points). Any value that is
    NOT a multiple of 0.5 is a '子' encoding and must be doubled to points.
    x100 scale (>=100) is applied first.
    """
    s = (raw or "").strip()
    for ch in UNIT_CHARS:
        s = s.replace(ch, "")
    s = s.strip()
    if not s:
        return None, None, "missing"
    neg = s.startswith("-")
    s = s.lstrip("+-")
    try:
        v = float(s)
    except ValueError:
        return None, None, "unparsable"
    if v >= 100:
        v /= 100.0
    frac = v * 2.0
    unit = "pt"
    if abs(frac - round(frac)) > 1e-6:      # not a multiple of 0.5
        v *= 2.0
        unit = "zi"
    if neg:
        return None, unit, "negative"       # untrustworthy: drop value
    return round(v, 2), unit, "header"

RANK_RE = re.compile(r"^(\d+)([pkd]|p\?)", re.I)
def rank_kind(r):
    r = (r or "").strip().lower()
    if not r or r in ("?", "?", "-"):
        return "none"
    m = RANK_RE.match(r)
    if not m:
        return "other"
    return m.group(2)[0]          # p / d / k

RES_RE = re.compile(r"^([BW])\+(.+)$")
def parse_result(re_):
    s = (re_ or "").strip()
    m = RES_RE.match(s)
    if not m:
        if s.lower().startswith("draw") or s.upper() == "0":
            return None, "draw", None
        return None, "unknown", None
    who, rest = m.group(1), m.group(2).strip()
    if rest.upper().startswith("R"):
        return who, "resign", None
    if rest.upper().startswith("T"):
        return who, "time", None
    if rest.upper().startswith("F"):
        return who, "forfeit", None
    if rest in ("Void", "Void?"):
        return None, "void", None
    try:
        return who, "score", abs(float(rest))
    except ValueError:
        return who, "other", None

# ---------- load ----------
parsed = {}
with open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8") as f:
    for line in f:
        r = json.loads(line)
        parsed[r["id"]] = r
print("parsed:", len(parsed))

rows = list(csv.DictReader(open(os.path.join(ROOT, "data", "games.csv"), encoding="utf-8-sig", newline="")))
print("csv:", len(rows))
missing = [r["档案编号"] for r in rows if r["档案编号"] not in parsed]
print("csv ids with no sgf:", len(missing), missing[:5])

# ---------- process ----------
out = open(os.path.join(WORK, "games_norm.jsonl"), "w", encoding="utf-8")
dropped = open(os.path.join(WORK, "dropped.jsonl"), "w", encoding="utf-8")

km_map = collections.Counter()      # (raw, unit, out) -> n
km_ru_conflict = collections.Counter()
drop_reason = collections.Counter()
flag_counter = collections.Counter()
rank_pat = collections.Counter()
pc_pat = collections.Counter()
kept = 0
year_hist = collections.Counter()

for row in rows:
    gid = row["档案编号"]
    p = parsed.get(gid)
    if p is None:
        drop_reason["no_sgf"] += 1
        dropped.write(json.dumps({"id": gid, "reason": "no_sgf"}) + "\n")
        continue

    flags = []
    # --- komi ---
    km_csv = (row.get("贴目") or "").strip()
    km_sgf = p["km"]
    komi, km_unit, km_src = parse_komi(km_sgf or km_csv, p["ru"])
    km_map[(km_sgf or km_csv, km_unit, komi)] += 1
    if km_unit == "zi" and p["ru"].lower().startswith("japanese"):
        km_ru_conflict["zi_but_japanese"] += 1
    if km_src in ("negative", "unparsable"):
        flags.append("komi_" + km_src)
    if komi is None:
        flags.append("komi_missing")

    # --- ranks / pro-ness ---
    b_r, w_r = p["br"], p["wr"]
    bk, wk = rank_kind(b_r), rank_kind(w_r)
    rank_pat[f"{bk}/{wk}"] += 1
    if p["pc"]:
        key = "server" if re.search(r"kgs|ogs|igs|tygem|fox|弈城|野狐|wbaduk|cyberoro", p["pc"], re.I) else "pc_other"
        pc_pat[key] += 1

    # --- board size ---
    sz = p["sz"] or "19"
    if sz != "19":
        flags.append("board_" + sz)

    # --- handicap ---
    ha = p["ha"]
    hcap = int(ha) if ha.isdigit() else (p["ab"] if p["ab"] else 0)

    # --- result ---
    who_csv = (row.get("胜方") or "").strip()
    who, method, margin = parse_result(p["re"] or row.get("结果原文"))
    winner = who or ({"黑": "B", "白": "W", "B": "B", "W": "W"}.get(who_csv))

    # --- moves ---
    nm_sgf, nm_csv = p["nm"], int(row.get("手数") or 0)

    try:
        year = int(row.get("年份") or 0)
    except ValueError:
        year = 0
    year_hist[year] += 1

    rec = {
        "id": gid, "date": p["dt"] or row.get("日期", ""), "year": year,
        "black": row.get("黑方", ""), "white": row.get("白方", ""),
        "br": b_r, "wr": w_r, "bk": bk, "wk": wk,
        "black_pro": bk == "p", "white_pro": wk == "p",
        "event": row.get("赛事") or p["ev"],
        "result_raw": p["re"] or row.get("结果原文", ""),
        "winner": winner, "method": method, "margin": margin,
        "moves": nm_sgf, "moves_csv": nm_csv,
        "komi": komi, "komi_raw": km_sgf or km_csv, "komi_unit": km_unit, "komi_src": km_src,
        "rules": p["ru"], "handicap": hcap, "sz": sz,
        "nv": p["nv"], "ap": p["ap"], "pc": p["pc"],
        "flags": flags,
    }
    for fl in flags:
        flag_counter[fl] += 1
    out.write(json.dumps(rec, ensure_ascii=False) + "\n")
    kept += 1

out.close(); dropped.close()
print("kept:", kept, "dropped:", len(missing))

# ---------- report ----------
L = []
A = L.append
A("# S2 归一化报告\n")
A(f"输入：CSV {len(rows)} 局 / 解析成功 {len(parsed)} 个 SGF\n")
A("## 贴目归一化（前 30）\n")
A("| 原始 | 单位判定 | 归一化(目) | 局数 |")
A("|---|---|---|---|")
for (raw, unit, val), n in km_map.most_common(30):
    A(f"| `{raw}` | {unit or '-'} | {val if val is not None else '**丢弃**'} | {n} |")
A("\n## 段位后缀组合（前 15）\n")
A("| br/wr | 局数 | 含义 |")
A("|---|---|---|")
MEAN = {"p/p": "双方职业", "p/none": "一方无段位", "p/other": "么", "p/d": "一方业余段", "p/k": "一方业余级"}
for k, n in rank_pat.most_common(15):
    A(f"| {k} | {n} | {MEAN.get(k,'')} |")
A("\n## 其它标记\n")
A("| 标记 | 局数 |")
A("|---|---|")
for k, n in flag_counter.most_common(20):
    A(f"| {k} | {n} |")
A(f"\n## 贴目/规则冲突\n")
for k, n in km_ru_conflict.items():
    A(f"- {k}: {n}")
A("\n## PC 字段\n")
for k, n in pc_pat.most_common():
    A(f"- {k}: {n}")

open(os.path.join(WORK, "s2_report.md"), "w", encoding="utf-8").write("\n".join(L))
print("\n".join(L[:40]))
