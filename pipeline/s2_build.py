"""S2: authoritative player index + roster v1 + cleaned dataset + report.

Key correction vs v0.2 doc: roster must be built from 棋手/*.md (authoritative
game links), not from games.csv name matching (mixed CJK/romanized keys lost
~22k games and let 2 amateur accounts into the roster).
"""
import os, re, json, csv, collections

import os as _os
_BASE = _os.environ.get("SHOUTAN_ROOT") or _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
ARCH = _os.path.join(_BASE, "围棋棋谱档案")
WORK = _os.path.join(_BASE, "_work")
PDIR = os.path.join(ARCH, "棋手")
OUT_ROSTER = _os.path.join(_BASE, "棋手库_v1.csv")

SRV = re.compile(r"kgs|ogs|igs|tygem|fox|wbaduk|cyberoro|kiseido|kgs\.", re.I)
STD_SCHOOL = {"中国棋院", "韩国棋院", "日本棋院", "台湾棋院", "关西棋院",
              "日本（古谱）", "琉球（古谱）", "菲律宾", "乌克兰", "罗马尼亚"}
UNMAPPED = "未收录（待核验）"

# ---------------- komi ----------------
NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")

def parse_komi(raw, ru):
    s = (raw or "").strip()
    if not s:
        return None, None, "missing"
    m = NUM_RE.search(s)
    if not m:
        return None, None, "unparsable"
    neg = m.group(0).startswith("-")
    v = abs(float(m.group(0)))
    if v >= 100:
        v /= 100.0
    unit = "pt"
    if abs(v * 2 - round(v * 2)) > 1e-6:   # not a multiple of 0.5 => 子 encoding
        v *= 2.0
        unit = "zi"
    if neg:
        return None, unit, "negative"
    return round(v, 2), unit, "header"

def parse_result(s):
    s = (s or "").strip()
    m = re.match(r"^([BW])\+(.+)$", s)
    if not m:
        return None, "unknown", None
    who, rest = m.group(1), m.group(2).strip()
    r = rest.upper()
    if r.startswith("R"):
        return who, "resign", None
    if r.startswith("T"):
        return who, "time", None
    if r.startswith("F"):
        return who, "forfeit", None
    if r in ("VOID", "VOID?"):
        return None, "void", None
    if r.startswith("C"):            # special 三劫循环 etc.
        return who, "other", None
    try:
        return who, "score", abs(float(rest))
    except ValueError:
        return who, "other", None

# ---------------- load ----------------
parsed = {}
for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
    r = json.loads(line)
    parsed[r["id"]] = r
rows = {r["档案编号"]: r for r in csv.DictReader(
    open(os.path.join(ARCH, "data", "games.csv"), encoding="utf-8-sig", newline=""))}

def field(t, name):
    m = re.search(r"\| " + re.escape(name) + r" \| (.+?) \|", t)
    return m.group(1).strip() if m else ""

players = {}
for f in os.listdir(PDIR):
    if not f.endswith(".md"):
        continue
    t = open(os.path.join(PDIR, f), encoding="utf-8").read()
    slug = f[:-3]
    players[slug] = {
        "slug": slug,
        "name_cn": field(t, "中文名"),
        "name_ro": field(t, "罗马字母名（原始数据）"),
        "school": field(t, "所属棋院/地区"),
        "games": set(re.findall(r"\.\./对局/([0-9a-z]+)\.md", t)),
    }

for p in players.values():
    n = len(p["games"])
    s = sum(1 for g in p["games"] if g in parsed and parsed[g]["pc"] and SRV.search(parsed[g]["pc"]))
    p["srv"] = s / n if n else 0.0
    p["n"] = n
    p["n2020"] = sum(1 for g in p["games"] if g in rows and (rows[g].get("年份") or "").isdigit()
                     and int(rows[g]["年份"]) >= 2020)

# ---------------- roster ----------------
MIN_GAMES = 150
# 人工确认的棋院归属（2026-12-11 按顾问意见落定：台湾 10 人 -> 台湾棋院，韩国 3 人 -> 韩国棋院）
SCHOOL_OVERRIDE = {
    "林立祥": "台湾棋院", "林君谚": "台湾棋院", "陈祈睿": "台湾棋院", "赖均辅": "台湾棋院",
    "林士勋": "台湾棋院", "许皓鋐": "台湾棋院", "简靖庭": "台湾棋院", "刘耀文": "台湾棋院",
    "李维": "台湾棋院", "林宇翔": "台湾棋院",
    "Kim Junghyun": "韩国棋院", "Park Jinsol": "韩国棋院", "Hong Minpyo": "韩国棋院",
}
# 剔除：疑为业余强手，非职业棋手
DROP_NAMES = {"Soren Jaffe", "Jerry Jaffe"}

# AI 程序（对局可保留，用于建模棋手本人的着法，但需打 vs_ai 标记）
AI_SET = {"alphago", "alphago1", "alphago zero", "alphagomaster", "fineart", "fine art",
          "zen", "zen19", "deepzengo", "deepezen", "crazystone", "crazy stone",
          "many faces of go", "the many faces of go", "leela zero", "leelazero", "leela",
          "katago", "golaxy", "星阵", "mogo", "mogotw", "aya", "ayamc", "haruka", "pachi",
          "elf", "elf opengo", "elfopengo", "minigo", "darkforest", "dark forest",
          "dolbaram", "dol baram", "wisestone", "onestone", "maya", "titanpupil"}


def is_ai(name):
    n = (name or "").strip().lower()
    if n in AI_SET:
        return True
    return any(k in n for k in ("alphago", "fineart", "katago", "deepzengo", "crazystone",
                                "星阵", "golaxy", "leela zero", "elf opengo"))

pro_keys = set()
for k, p in players.items():
    if p["n"] < MIN_GAMES:
        continue
    if p["name_ro"] in DROP_NAMES:
        continue
    mapped = p["name_cn"] not in ("", UNMAPPED)
    if mapped or p["srv"] <= 0.15:
        if p["srv"] <= 0.15:
            pro_keys.add(k)

roster = []
for k in pro_keys:
    p = players[k]
    group = "现役" if p["n2020"] >= 30 else "传奇"
    school = SCHOOL_OVERRIDE.get(p["name_cn"]) or SCHOOL_OVERRIDE.get(p["name_ro"]) or p["school"]
    roster.append(dict(slug=p["slug"], name_cn=p["name_cn"], name_ro=p["name_ro"],
                       school=school, group=group, games=p["n"], n2020=p["n2020"],
                       srv=round(p["srv"], 3), verified=school in STD_SCHOOL))
roster.sort(key=lambda x: -x["games"])

print(f"players>= {MIN_GAMES}: {sum(1 for p in players.values() if p['n']>=MIN_GAMES)}")
print(f"roster v1: {len(roster)}  (现役 {sum(1 for r in roster if r['group']=='现役')}, "
      f"传奇 {sum(1 for r in roster if r['group']=='传奇')})")
print(f"  棋院已核验: {sum(1 for r in roster if r['verified'])}  "
      f"未核验: {sum(1 for r in roster if not r['verified'])}")

ros_keys = {r["slug"] for r in roster}
ros_of_game = collections.defaultdict(list)
all_of_game = collections.defaultdict(list)
for k, p in players.items():
    for g in p["games"]:
        all_of_game[g].append(k)
        if k in ros_keys:
            ros_of_game[g].append(k)
both = sum(1 for g, ks in ros_of_game.items() if len(ks) >= 2)
# players that look like server accounts / unresolved entities
nonpro = {k for k, p in players.items() if p["n"] >= 20 and p["srv"] > 0.15}
print(f"判定为非职业账号的棋手条目: {len(nonpro)}  (如 {sorted(nonpro)[:4]})")
print(f"涉及名单棋手的对局: {len(ros_of_game)}  其中双方都在名单内: {both}")

# ---------------- clean games ----------------
keep_ros = set(ros_of_game)                    # >=1 roster player
klass = collections.Counter()
km_map = collections.Counter()
out = open(os.path.join(WORK, "games_norm.jsonl"), "w", encoding="utf-8")
drop = open(os.path.join(WORK, "dropped.jsonl"), "w", encoding="utf-8")

for gid, pr in parsed.items():
    row = rows.get(gid, {})
    flags = []
    komi, kunit, ksrc = parse_komi(pr["km"] or row.get("贴目", ""), pr["ru"])
    km_map[(pr["km"] or row.get("贴目", ""), kunit, komi)] += 1
    sz = pr["sz"] or "19"

    def _drop(reason):
        drop.write(json.dumps({"id": gid, "reason": reason,
                               "black": row.get("黑方"), "white": row.get("白方"),
                               "date": pr["dt"], "event": row.get("赛事") or pr["ev"],
                               "moves": pr["nm"], "komi_raw": pr["km"] or row.get("贴目", "")},
                              ensure_ascii=False) + "\n")

    if sz != "19":
        klass["drop_board"] += 1; _drop("board_" + sz); continue
    if pr["nm"] < 20:
        klass["drop_nomove"] += 1; _drop("nomove"); continue
    nm_csv = int(row.get("手数") or 0) if (row.get("手数") or "").isdigit() else 0
    if nm_csv >= 40 and pr["nm"] < nm_csv * 0.5:
        klass["drop_truncated"] += 1; _drop("truncated"); continue
    if any(k in nonpro for k in all_of_game.get(gid, [])):
        klass["drop_nonpro"] += 1; _drop("nonpro"); continue
    if pr["pc"] and SRV.search(pr["pc"]) and len(ros_of_game.get(gid, [])) < 2:
        klass["drop_server"] += 1; _drop("server:" + pr["pc"][:40]); continue
    if komi is None:
        flags.append("komi_" + ksrc)
    if len(ros_of_game.get(gid, [])) < 2:
        flags.append("single_party")
    ha = int(pr["ha"]) if pr["ha"].isdigit() else 0
    if ha >= 2 or pr["ab"] >= 2:
        flags.append("handicap")
    who, method, margin = parse_result(pr["re"])
    if margin is not None and margin > 60:
        flags.append("big_margin")
    bl_name, wh_name = row.get("黑方") or pr["pb"], row.get("白方") or pr["pw"]
    if is_ai(bl_name) or is_ai(wh_name):
        flags.append("vs_ai")
    rec = dict(id=gid, year=int(row["年份"]) if (row.get("年份") or "").isdigit() else 0,
               date=pr["dt"], black=row.get("黑方", pr["pb"]), white=row.get("白方", pr["pw"]),
               black_slug=None, white_slug=None, event=row.get("赛事") or pr["ev"],
               result=pr["re"], winner=who, method=method, margin=margin,
               moves=pr["nm"], komi=komi, komi_raw=pr["km"] or row.get("贴目", ""),
               komi_unit=kunit, komi_src=ksrc, rules=pr["ru"], handicap=ha,
               nv=pr["nv"], flags=flags,
               players=ros_of_game.get(gid, []))
    out.write(json.dumps(rec, ensure_ascii=False) + "\n")
    klass["kept"] += 1
out.close(); drop.close()

print("\n=== 清洗结果 ===")
for k, v in klass.most_common():
    print(f"  {k}: {v}")

# ---------------- write roster csv ----------------
with open(OUT_ROSTER, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(roster[0].keys()))
    w.writeheader()
    for r in roster:
        w.writerow(r)

L = ["# S2 归一化与清洗报告\n",
     f"- 棋手页: {len(players)}  对局: {len(parsed)}  CSV: {len(rows)}",
     f"- 名单 v1: **{len(roster)}** 位（现役 {sum(1 for r in roster if r['group']=='现役')} / "
     f"传奇 {sum(1 for r in roster if r['group']=='传奇')}）",
     f"- 涉及名单棋手对局 {len(ros_of_game)}，双方均在名单 {both}",
     "\n## 清洗瀑布\n", "| 结果 | 局数 |", "|---|---|"]
L += [f"| {k} | {v} |" for k, v in klass.most_common()]
L += ["\n## 贴目归一化 top 20\n", "| 原始 | 单位 | 目 | 局数 |", "|---|---|---|---|"]
for (raw, unit, val), n in km_map.most_common(20):
    L.append(f"| `{raw}` | {unit or '-'} | {val if val is not None else '丢弃'} | {n} |")
L += ["\n## 名单构成本源\n", "| 棋院 | 人数 |", "|---|---|"]
for k, v in collections.Counter(r["school"] for r in roster).most_common():
    L.append(f"| {k} | {v} |")
L += ["\n## 未核验棋院（需顾问确认）\n"]
for r in roster:
    if not r["verified"]:
        L.append(f"- {r['name_cn']} / {r['name_ro']} — {r['games']} 局, 服务器占比 {r['srv']*100:.0f}%")
open(os.path.join(WORK, "s2_report.md"), "w", encoding="utf-8").write("\n".join(L))
print("\nreport -> _work/s2_report.md ; roster ->", OUT_ROSTER)
