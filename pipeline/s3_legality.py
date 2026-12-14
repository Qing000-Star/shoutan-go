"""S3: full legality replay with a real Go rule engine.

Replays every kept game move by move on 19x19:
  - occupied point          -> illegal
  - suicide (no liberty)    -> illegal
  - simple ko repeat        -> illegal
Reports per-game status and a global summary. This replaces the archive's
200-game spot check.
"""
import os, json, sys, collections, time

import os as _os
_BASE = _os.environ.get("SHOUTAN_ROOT") or _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
WORK = _os.path.join(_BASE, "_work")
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

COORD = {}
for y in range(N):
    for x in range(N):
        COORD[chr(97 + x) + chr(97 + y)] = y * N + x


def group_libs(board, start, color):
    """Flood the group containing start; return (stones, liberties_set)."""
    stack = [start]
    seen = {start}
    libs = set()
    stones = []
    while stack:
        p = stack.pop()
        stones.append(p)
        for q in NEI[p]:
            c = board[q]
            if c == 0:
                libs.add(q)
            elif c == color and q not in seen:
                seen.add(q)
                stack.append(q)
    return stones, libs


def replay(moves):
    """moves: list of (color_char, coord_str). Return (status, detail)."""
    board = [0] * SZ
    prev_ko = -1          # point that is illegal to play (simple ko)
    passes = 0
    ncap = 0
    for idx, (c, coord) in enumerate(moves, 1):
        col = 1 if c == "B" else 2
        if not coord:
            passes += 1
            prev_ko = -1
            continue
        if len(coord) != 2:
            return "bad_coord", (idx, coord)
        p = COORD.get(coord)
        if p is None:
            return "off_board", (idx, coord)
        if board[p] != 0:
            return "occupied", (idx, coord)
        if p == prev_ko:
            return "ko", (idx, coord)
        board[p] = col
        opp = 3 - col
        captured = 0
        prev_ko = -1
        ko_point = -1
        for q in NEI[p]:
            if board[q] == opp:
                stones, libs = group_libs(board, q, opp)
                if not libs:
                    for s in stones:
                        board[s] = 0
                    captured += len(stones)
                    if len(stones) == 1:
                        ko_point = q
        ncap += captured
        if captured == 0:
            stones_own, libs = group_libs(board, p, col)
            if not libs:
                return "suicide", (idx, coord)
        else:
            # simple ko: only if the capturing stone can be recaptured at once,
            # i.e. its own group ends with exactly one liberty.
            _, own_libs = group_libs(board, p, col)
            if captured == 1 and len(own_libs) == 1:
                prev_ko = ko_point
            else:
                prev_ko = -1
    return "ok", (passes, ncap)


def split_mv(s):
    out = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c not in "BW":
            i += 1
            continue
        if i + 2 < n + 1 and i + 2 <= n - 1 and s[i + 1:i + 3].isalpha() \
                and all("a" <= ch <= "t" for ch in s[i + 1:i + 3]):
            out.append((c, s[i + 1:i + 3]))
            i += 3
        else:
            out.append((c, ""))
            i += 1
    return out


def main():
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        mv[r["id"]] = r["mv"]

    stat = collections.Counter()
    bad = []
    bad_ids = []
    t0 = time.time()
    n = 0
    with open(os.path.join(WORK, "games_norm.jsonl"), encoding="utf-8") as f:
        for line in f:
            g = json.loads(line)
            n += 1
            status, detail = replay(split_mv(mv.get(g["id"], "")))
            stat[status] += 1
            if status != "ok":
                bad_ids.append([g["id"], status, detail[0] if detail else 0])
                if len(bad) < 60:
                    bad.append((g["id"], status, detail, g["black"], g["white"], g["date"]))
            if n % 15000 == 0:
                print(f"  {n} games  {time.time()-t0:.0f}s  {dict(stat)}", flush=True)

    print(f"\nreplayed {n} games in {time.time()-t0:.0f}s")
    for k, v in stat.most_common():
        print(f"  {k}: {v}  ({v/n*100:.3f}%)")
    print("\nfirst failures:")
    for b in bad[:30]:
        print("  ", b)
    json.dump({"stat": dict(stat), "total": n, "sample": bad},
              open(os.path.join(WORK, "s3_legality.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    json.dump(bad_ids, open(os.path.join(WORK, "bad_ids.json"), "w", encoding="utf-8"))


if __name__ == "__main__":
    main()
