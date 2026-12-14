"""S4: finalise the training set = legal games only, and report the spec."""
import os, json, collections

import os as _os
_BASE = _os.environ.get("SHOUTAN_ROOT") or _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
WORK = _os.path.join(_BASE, "_work")
ROOT = _BASE

bad = json.load(open(os.path.join(WORK, "bad_ids.json"), encoding="utf-8"))
badset = {b[0] for b in bad}

rows = []
for line in open(os.path.join(WORK, "games_norm.jsonl"), encoding="utf-8"):
    g = json.loads(line)
    if g["id"] in badset:
        continue
    rows.append(g)

dec = collections.Counter()
for g in rows:
    y = g["year"] or 0
    dec[(y // 10) * 10] += 1

komi_missing = sum(1 for g in rows if g.get("komi") is None)
moves_bad = sum(1 for g in rows if not (120 <= (g.get("moves") or 0) <= 400))
usable = [g for g in rows if (g.get("year") or 0) >= 2010
          and 120 <= (g.get("moves") or 0) <= 400]
usable_komi = [g for g in usable if g.get("komi") is not None]

with open(os.path.join(WORK, "games_clean.jsonl"), "w", encoding="utf-8") as f:
    for g in rows:
        f.write(json.dumps(g, ensure_ascii=False) + "\n")

print(f"clean games: {len(rows)}")
print(f"komi missing: {komi_missing} ({komi_missing/len(rows)*100:.1f}%)")
print(f"moves outside 120-400: {moves_bad} ({moves_bad/len(rows)*100:.1f}%)")
print(f"usable 2010+ &120-400: {len(usable)}  with komi: {len(usable_komi)}")
print("by decade:")
for k in sorted(dec):
    print(f"  {k}s: {dec[k]}")
json.dump({"len.clean": len(rows), "komi_missing": komi_missing,
           "moves_bad": moves_bad, "usable": len(usable), "usable_komi": len(usable_komi),
           "by_decade": {str(k): v for k, v in sorted(dec.items())}},
          open(os.path.join(WORK, "s4_spec.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
