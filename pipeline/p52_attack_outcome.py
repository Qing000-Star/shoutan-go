#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E15：攻击的结局分布 —— 别再压成一个比率。

E14 用「提子收益」把加藤拉回来了，但把 kill / esc / 反杀 压成三个独立比率，
每个都信度不高。这一步改成分类：每次攻击最后落到哪一种结局。

  dead     目标块在窗口内被吃
  counter  攻击方在目标 4 路内被吃掉 ≥3 子（被反击）
  esc      目标块把气补回 ≥5（逃掉/做活）
  open     窗口结束仍未分晓

四个互斥类别，输出分布 p_dead / p_counter / p_esc / p_open，以及净效率
net = p_dead − p_counter。

同时跑 W=16 与 W=30 两个窗口，比较信度——回答「窗口该多长」。
产物 _work/attack_outcome.json / _work/attack_outcome_games.jsonl
"""
import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
import sgfutil  # noqa: E402
from p46_thick import Geo, coords, N, NEI  # noqa: E402

MAX_GAMES = 25
MIN_PLIES = 800
MIN_GAMES = 6
BIG = 5
NEAR = 4          # 「目标附近」的切比雪夫半径
COUNTER_N = 3     # 附近被吃几子算「被反击」
WINDOWS = (16, 30)


def cheb(a, b):
    return max(abs(a % N - b % N), abs(a // N - b // N))


def analyse(seq, W):
    geo = Geo()
    st = {c: dict(plies=0, atk=0, dead=0, counter=0, esc=0, open=0) for c in (1, 2)}
    pending = []

    for i, (col, p) in enumerate(seq):
        keep = []
        for ev in pending:
            if not ev["dead"] and geo.gid[ev["rep"]] < 0:
                ev["dead"] = 1
            if not ev["dead"] and geo.gid[ev["rep"]] >= 0:
                g = geo.gid[ev["rep"]]
                if len(geo.libs.get(g, ())) >= 5:
                    ev["esc"] = 1
            if i >= ev["dl"]:
                s = st[ev["c"]]
                if ev["dead"]:
                    s["dead"] += 1
                elif ev["cnt"] >= COUNTER_N:
                    s["counter"] += 1
                elif ev["esc"]:
                    s["esc"] += 1
                else:
                    s["open"] += 1
            else:
                keep.append(ev)
        pending = keep

        before = {}
        for q in NEI[p]:
            gq = geo.gid[q]
            if gq >= 0 and geo.color.get(gq) == 3 - col:
                before[gq] = len(geo.libs[gq])

        cap, atari, press, attack = geo.play(p, col)
        st[col]["plies"] += 1

        # 被反击：防守方这一手提掉的攻击方子，若在目标附近就记账
        if cap:
            for ev in pending:
                if ev["c"] != col:
                    for stn in geo.dead:
                        if cheb(stn, ev["rep"]) <= NEAR:
                            ev["cnt"] += 1

        for gq, b in before.items():
            if b < 3 or gq not in geo.sons:
                continue
            if len(geo.libs.get(gq, ())) > 2:
                continue
            rep = next(iter(geo.sons[gq]))
            st[col]["atk"] += 1
            pending.append(dict(rep=rep, dl=i + W, c=col, dead=0, esc=0, cnt=0))

    for ev in pending:
        s = st[ev["c"]]
        if ev["dead"]:
            s["dead"] += 1
        elif ev["cnt"] >= COUNTER_N:
            s["counter"] += 1
        elif ev["esc"]:
            s["esc"] += 1
        else:
            s["open"] += 1
    return st


def main():
    games = {}
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        if g.get("moves"):
            games[g["id"]] = g
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        mv[r["id"]] = r["mv"]

    by_player = defaultdict(list)
    for gid in sorted(games):
        for nm in (games[gid].get("black"), games[gid].get("white")):
            if nm:
                by_player[nm].append(gid)
    pick = set()
    for nm, lst in by_player.items():
        if len(lst) < 20:
            continue
        step = max(1, len(lst) // MAX_GAMES)
        pick.update(lst[::step][:MAX_GAMES])
    print("抽样对局", len(pick), flush=True)

    acc = {W: defaultdict(lambda: dict(atk=0, dead=0, counter=0, esc=0, open=0,
                                      plies=0, games=0)) for W in WINDOWS}
    rows = []
    done = 0
    for gid in sorted(pick):
        raw = mv.get(gid)
        if not raw:
            continue
        seq = coords(raw)
        if len(seq) < 60:
            continue
        try:
            sts = {W: analyse(seq, W) for W in WINDOWS}
        except Exception as e:
            print("跳过", gid, type(e).__name__, e, flush=True)
            continue
        row = {"id": gid, "date": games[gid].get("date") or ""}
        for col, key in ((1, "b"), (2, "w")):
            nm = games[gid].get("black" if col == 1 else "white")
            if not nm or sts[WINDOWS[0]][col]["plies"] < 40:
                continue
            row[key] = {str(W): dict(sts[W][col]) for W in WINDOWS}
            for W in WINDOWS:
                a = acc[W][nm]
                for k in ("atk", "dead", "counter", "esc", "open", "plies"):
                    a[k] += sts[W][col][k]
                a["games"] += 1
        rows.append(row)
        done += 1
        if done % 3000 == 0:
            print("已处理", done, flush=True)

    out = {}
    for W in WINDOWS:
        for nm, a in acc[W].items():
            if a["plies"] < MIN_PLIES or a["games"] < MIN_GAMES or a["atk"] < 40:
                continue
            n = a["atk"]
            row = out.setdefault(nm, {"games": a["games"], "plies": a["plies"]})
            row["atk"] = n
            row["w%d" % W] = {
                "p_dead": round(a["dead"] / n, 4),
                "p_counter": round(a["counter"] / n, 4),
                "p_esc": round(a["esc"] / n, 4),
                "p_open": round(a["open"] / n, 4),
                "net": round((a["dead"] - a["counter"]) / n, 4),
            }
    json.dump(out, open(os.path.join(WORK, "attack_outcome.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=0)
    with open(os.path.join(WORK, "attack_outcome_games.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("棋手", len(out), "局数", done)
    for nm in ("Kato Masao", "Takemiya Masaki", "Otake Hideo", "Lee Sedol",
               "Gu Li", "Lee Changho", "Shin Jinseo", "Ke Jie"):
        d = out.get(nm)
        if d:
            a, b = d["w16"], d["w30"]
            print(f"{nm:16s} atk={d['atk']:5d}  W16 dead={a['p_dead']:.3f} esc={a['p_esc']:.3f} "
                  f"cnt={a['p_counter']:.3f} | W30 dead={b['p_dead']:.3f} "
                  f"esc={b['p_esc']:.3f} cnt={b['p_counter']:.3f} net={b['net']:+.3f}")


if __name__ == "__main__":
    main()
