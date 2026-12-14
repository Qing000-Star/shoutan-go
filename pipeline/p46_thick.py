#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E13：补两条被量窄的轴 —— 厚味（thickness）与攻击性（attack）。

E11 结论：四线率解释不了「厚」（大竹四线反而 −0.6σ），缠斗度解释不了「攻」
（所有人 28% 上下）。这两件事得直接量棋形，而不是数落点。

每手落子前（本方视角）：
  solid   「厚子」占比 = 块≥6 且 气≥6 的棋子 / 总子
  w1r     己方「只剩 1 气」的块 占己方块数 的比例（薄/危险）
  w2r     己方「只剩 2 气」的块 占比
每手落子后：
  atari   让对方某块只剩 1 气（叫吃）的手数占比 %
  attack  让对方某块从「气≥3」掉到「气≤2」（紧气攻）的占比 %
  press   这一手贴住对方「气≤4」的块（贴身）占比 %

用并查集增量维护棋块与气，纯重放。每人最多抽 25 局（等距取样）。
产物 _work/thick_axes.json
"""
import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
import sgfutil  # noqa: E402

N = 19
SZ = N * N
NEI = [[] for _ in range(SZ)]
for y in range(N):
    for x in range(N):
        i = y * N + x
        if x > 0: NEI[i].append(i - 1)
        if x < N - 1: NEI[i].append(i + 1)
        if y > 0: NEI[i].append(i - N)
        if y < N - 1: NEI[i].append(i + N)

MAX_GAMES = 25
MIN_PLIES = 800
MIN_GAMES = 6


class Geo:
    """并查集式棋块维护。"""

    __slots__ = ("gid", "sons", "libs", "color", "nxt", "empty", "dead")

    def __init__(self):
        self.gid = [-1] * SZ
        self.sons = {}
        self.libs = {}
        self.color = {}
        self.nxt = 0
        self.empty = set(range(SZ))
        self.dead = []          # 最近一手被提的子（E14 用来定位「提在哪」）

    def _new(self, p, col):
        g = self.nxt
        self.nxt += 1
        self.gid[p] = g
        self.sons[g] = {p}
        self.libs[g] = {q for q in NEI[p] if self.gid[q] < 0}
        self.color[g] = col
        return g

    def _merge(self, a, b):
        if a == b:
            return a
        if len(self.sons[a]) < len(self.sons[b]):
            a, b = b, a
        for p in self.sons[b]:
            self.gid[p] = a
        self.sons[a] |= self.sons[b]
        self.libs[a] = (self.libs[a] | self.libs[b]) - self.sons[a]
        del self.sons[b], self.libs[b], self.color[b]
        return a

    def play(self, p, col):
        """落子并提子；返回 (captured, atari, press, attack)。"""
        opp = 3 - col
        before = {}
        for q in NEI[p]:
            gq = self.gid[q]
            if gq >= 0 and self.color.get(gq) == opp:
                before[gq] = len(self.libs[gq])

        self.empty.discard(p)
        for q in NEI[p]:                      # 落子点从邻块的气里去掉
            gq = self.gid[q]
            if gq >= 0:
                self.libs[gq].discard(p)
        g = self._new(p, col)
        for q in NEI[p]:
            gq = self.gid[q]
            if gq >= 0 and self.color.get(gq) == col:
                g = self._merge(g, gq)

        cap = 0
        self.dead = []
        for q in NEI[p]:
            gq = self.gid[q]
            if gq >= 0 and self.color.get(gq) == opp and not self.libs.get(gq):
                dead = self.sons.pop(gq)
                self.dead.extend(dead)
                self.libs.pop(gq, None)
                self.color.pop(gq, None)
                cap += len(dead)
                for s in dead:            # 先把整块清空，再补气
                    self.gid[s] = -1
                    self.empty.add(s)
                for s in dead:
                    for r in NEI[s]:
                        gr = self.gid[r]
                        if gr >= 0:
                            self.libs[gr].add(s)

        atari = press = attack = 0
        for q in NEI[p]:
            gq = self.gid[q]
            if gq >= 0 and self.color[gq] == opp:
                nl = len(self.libs[gq])
                if nl == 1:
                    atari = 1
                if nl <= 4:
                    press = 1
                b = before.get(gq)
                if b is not None and b >= 3 and nl <= 2:
                    attack = 1
        return cap, atari, press, attack

    def stats(self, col):
        """(总子, 厚子, 1气块, 2气块, 本方块数)。"""
        stones = solid = w1 = w2 = grp = 0
        for g, s in self.sons.items():
            if self.color.get(g) != col:
                continue
            n = len(s)
            grp += 1
            stones += n
            libs = len(self.libs.get(g, ()))
            if libs >= 6 and n >= 6:
                solid += n
            if libs == 1:
                w1 += 1
            elif libs == 2:
                w2 += 1
        return stones, solid, w1, w2, grp


def coords(raw):
    out = []
    for c, pq in sgfutil.split_mv(raw):
        if len(pq) != 2:
            continue
        x, y = ord(pq[0]) - 97, ord(pq[1]) - 97
        if 0 <= x < N and 0 <= y < N:
            out.append((1 if c == "B" else 2, y * N + x))
    return out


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
    print("候选对局", len(games), flush=True)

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

    F = ("n", "solid", "w1r", "w2r", "atari", "press", "attack", "games", "plies")
    rows = []
    acc = defaultdict(lambda: {k: 0 for k in F})
    done = 0
    for gid in sorted(pick):
        raw = mv.get(gid)
        if not raw:
            continue
        seq = coords(raw)
        if len(seq) < 60:
            continue
        geo = Geo()
        st = {1: {k: 0 for k in F}, 2: {k: 0 for k in F}}
        bad = False
        for col, p in seq:
            if p not in geo.empty:
                bad = True
                break
            stones, solid, w1, w2, grp = geo.stats(col)
            if stones and grp:
                st[col]["solid"] += solid / stones
                st[col]["w1r"] += w1 / grp
                st[col]["w2r"] += w2 / grp
            st[col]["n"] += 1
            cap, atari, press, attack = geo.play(p, col)
            st[col]["atari"] += atari
            st[col]["press"] += press
            st[col]["attack"] += attack
        if bad:
            continue
        row = {"id": gid, "date": games[gid].get("date") or ""}
        for col, nm in ((1, games[gid].get("black")), (2, games[gid].get("white"))):
            if not nm or st[col]["n"] < 40:
                continue
            n = st[col]["n"]
            row["b" if col == 1 else "w"] = {
                "solid": round(st[col]["solid"] / n, 4),
                "w1r": round(st[col]["w1r"] / n, 4),
                "attack": round(100.0 * st[col]["attack"] / n, 2),
                "atari": round(100.0 * st[col]["atari"] / n, 2),
                "press": round(100.0 * st[col]["press"] / n, 2),
            }
            a = acc[nm]
            a["n"] += st[col]["n"]
            for k in ("solid", "w1r", "w2r", "atari", "press", "attack"):
                a[k] += st[col][k]
            a["games"] += 1
        rows.append(row)
        done += 1
        if done % 2000 == 0:
            print("已处理", done, flush=True)

    out = {}
    for nm, a in acc.items():
        n = a["n"]
        if n < MIN_PLIES or a["games"] < MIN_GAMES:
            continue
        out[nm] = {
            "games": a["games"], "plies": n,
            "solid": round(a["solid"] / n, 4),
            "w1r": round(a["w1r"] / n, 4),
            "w2r": round(a["w2r"] / n, 4),
            "atari": round(100.0 * a["atari"] / n, 2),
            "press": round(100.0 * a["press"] / n, 2),
            "attack": round(100.0 * a["attack"] / n, 2),
        }
    json.dump(out, open(os.path.join(WORK, "thick_axes.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=0)
    with open(os.path.join(WORK, "thick_games.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("棋手", len(out), "局数", done)
    for nm in ("Otake Hideo", "Kato Masao", "Cho Chikun", "Takemiya Masaki",
               "Kobayashi Koichi", "Sakata Eio", "Iyama Yuta", "Shin Jinseo", "Ke Jie"):
        print(nm, out.get(nm))


if __name__ == "__main__":
    main()
