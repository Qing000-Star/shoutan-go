"""S1 v2: full parse of all SGFs -> _work/parsed.jsonl

Fixes over v1:
  * header GET used bytes key against a str-keyed dict -> everything empty
  * real-world SGFs contain unescaped ']' inside C[]/PC[] comments.
    scan_value_tolerant() only accepts a ']' as terminator when what follows is
    a plausible SGF token (another value, an uppercase property+[, ';', '(', ')').
Main line = first-child chain (variations skipped).
"""
import os, re, json, time, collections

import os as _os
_BASE = _os.environ.get("SHOUTAN_ROOT") or _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
ROOT = _os.path.join(_BASE, "围棋棋谱档案")
SGF = os.path.join(ROOT, "sgf")
OUT = _os.path.join(_BASE, "_work")
os.makedirs(OUT, exist_ok=True)

LBR, RBR, SEMI, BSL, LBK, RBK = 0x28, 0x29, 0x3B, 0x5C, 0x5B, 0x5D
TEXT_BOUNDARY = {0x5B, SEMI, LBR, RBR, 0x20, 0x0A, 0x0D, 0x09}


def scan_value(b, i):
    """Tolerant value scan. b[i] == '['. Returns (bytes, next_index)."""
    assert b[i] == LBK
    j = i + 1
    n = len(b)
    out = bytearray()
    while j < n:
        c = b[j]
        if c == BSL and j + 1 < n:
            out.append(b[j + 1]); j += 2; continue
        if c == RBK:
            k = j + 1
            if k >= n:
                return bytes(out), k
            nx = b[k]
            if nx in TEXT_BOUNDARY:
                return bytes(out), k
            if 65 <= nx <= 90:                    # possible next property
                m = k
                while m < n and 65 <= b[m] <= 90:
                    m += 1
                if m < n and b[m] == LBK:
                    return bytes(out), k
            out.append(c); j += 1; continue       # stray ']' inside text
        out.append(c); j += 1
    return bytes(out), j


def parse_node(b, i):
    """b[i] is just past ';'. Returns (props, next_i)."""
    props = {}
    n = len(b)
    while i < n:
        c = b[i]
        if c in (LBR, RBR, SEMI):
            break
        if 65 <= c <= 90:
            j = i
            while j < n and 65 <= b[j] <= 90:
                j += 1
            key = b[i:j]
            vals = []
            i = j
            while i < n and b[i] == LBK:
                v, i = scan_value(b, i)
                vals.append(v)
            if key not in props:
                props[key] = vals
        else:
            i += 1
    return props, i


def skip_branch(b, i):
    depth = 0
    n = len(b)
    while i < n:
        c = b[i]
        if c == LBK:
            _, i = scan_value(b, i); continue
        if c == LBR:
            depth += 1
        elif c == RBR:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return i


def parse_branch(b, i):
    """i at '('. -> (mainline_nodes, sibling_variation_count, next_i)"""
    assert b[i] == LBR
    i += 1
    nodes = []
    n = len(b)
    while i < n and b[i] == SEMI:
        node, i = parse_node(b, i + 1)
        nodes.append(node)
    subs = 0
    first = None
    while i < n and b[i] == LBR:
        subs += 1
        if first is None:
            first, _, i = parse_branch(b, i)
        else:
            i = skip_branch(b, i)
    if i < n and b[i] == RBR:
        i += 1
    return nodes + (first or []), max(0, subs - 1), i


def sniff_decode(raw):
    if not raw:
        return ""
    for enc in ("utf-8", "gb18030", "big5", "shift_jis"):
        try:
            s = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if enc == "utf-8" and re.search(r"[\u00c2\u00c3\u00e2][\u0080-\u00bf]", s):
            try:
                fixed = s.encode("latin-1").decode("utf-8")
                if re.search(r"[\u4e00-\u9fff]", fixed):
                    return fixed
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
        return s
    return raw.decode("latin-1", "replace")


def g(props, k):
    v = props.get(k)
    return v[0] if v else b""


DIAG = collections.Counter()
t0 = time.time()
names = sorted(x for x in os.listdir(SGF) if x.endswith(".sgf"))
fout = open(os.path.join(OUT, "parsed.jsonl"), "w", encoding="utf-8")
errs = []

for idx, name in enumerate(names):
    gid = name[:-4]
    try:
        b = open(os.path.join(SGF, name), "rb").read()
        semi = b.find(b";")
        if semi < 0:
            raise ValueError("no ';'")
        hp, _ = parse_node(b, semi + 1)
        lp = b.find(b"(")
        if lp < 0:
            raise ValueError("no '('")
        nodes, nvars, _ = parse_branch(b, lp)

        moves = []
        for nd in nodes:
            for k in (b"B", b"W"):
                if k in nd and nd[k]:
                    moves.append((k.decode(), nd[k][0].decode("latin1")))
                    break

        rec = {
            "id": gid, "len": len(b),
            "pb": sniff_decode(g(hp, b"PB")), "pw": sniff_decode(g(hp, b"PW")),
            "br": g(hp, b"BR").decode("latin1").strip(),
            "wr": g(hp, b"WR").decode("latin1").strip(),
            "km": g(hp, b"KM").decode("latin1").strip(),
            "ru": g(hp, b"RU").decode("latin1").strip(),
            "ha": g(hp, b"HA").decode("latin1").strip(),
            "sz": g(hp, b"SZ").decode("latin1").strip(),
            "dt": g(hp, b"DT").decode("latin1").strip(),
            "re": g(hp, b"RE").decode("latin1").strip(),
            "ev": sniff_decode(g(hp, b"EV")), "pc": sniff_decode(g(hp, b"PC")),
            "ap": g(hp, b"AP").decode("latin1").strip(),
            "ab": len(hp.get(b"AB", [])), "aw": len(hp.get(b"AW", [])),
            "nt": len(hp.get(b"TR", [])) + len(hp.get(b"TB", [])) + len(hp.get(b"TW", [])),
            "nv": nvars, "nm": len(moves),
            "mv": "".join(c + m for c, m in moves),
        }
        fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
        DIAG["ok"] += 1
        if nvars:
            DIAG["with_variations"] += 1
        if not rec["sz"]:
            DIAG["no_sz"] += 1
        if not moves:
            DIAG["no_moves"] += 1
    except Exception as e:
        DIAG["parse_error"] += 1
        if len(errs) < 40:
            errs.append((gid, repr(e)[:100]))
    if (idx + 1) % 20000 == 0:
        print(f"  {idx+1}/{len(names)} {time.time()-t0:.0f}s", flush=True)

fout.close()
print(f"\ndone {len(names)} in {time.time()-t0:.0f}s")
for k, v in sorted(DIAG.items()):
    print(f"  {k}: {v}")
print("errors:", errs[:15])
