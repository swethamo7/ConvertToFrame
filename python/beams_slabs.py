import json
import os
import shutil
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Patch
import common
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union
from shapely.prepared import prep

with open("settings.json") as f:
    S = json.load(f)
MAX_SPAN, WARN_SPAN = S["max_span"], S["warn_span"]
CW, CD = S["column_width"], S["column_depth"]
SLAB_T = S["slab_thickness"]
TOL = S.get("grid_merge_tol", 300)
GRID_MIN_T = S.get("grid_min_thickness", 115)   # thinner walls (light partitions) can sit on the slab
PLINTH = S.get("plinth_beams", True)
GROUND_SLAB = S.get("ground_slab", False)
N = len(S.get("floors") or [None])          # number of floors
H = S["floor_height"]
OUT = "data/output"
OUTLINE_GAP = S.get("outline_gap", 600)   # mm: gaps in a floor's outline up to this are closed (big windows, folding doors)

def load(path):
    with open(path) as f:
        return json.load(f)

def load_opt(path):
    """Like load, but an empty list if the file doesn't exist (older runs)."""
    return load(path) if os.path.exists(path) else []

def level_name(k):
    return "Roof" if k == N else common.floor_name(k)

grids = load(f"{OUT}/grids.json")
gx = sorted((g["x1"], g["name"]) for g in grids if g["x1"] == g["x2"])
gy = sorted((g["y1"], g["name"]) for g in grids if g["y1"] == g["y2"])
xs, xn = [p for p, _ in gx], [n for _, n in gx]
ys, yn = [p for p, _ in gy], [n for _, n in gy]

floors = []
for i in range(N):
    d = f"{OUT}/floor_{i}"
    floors.append({"walls": load(f"{d}/walls_joined.json"),
                   "openings": load(f"{d}/openings.json"),
                    "opening_lines": load_opt(f"{d}/opening_lines.json"),
                   "stairs": load(f"{d}/stairs.json"),
                   "columns": load(f"{d}/columns_final.json")})

# ---------- helpers ----------
def half(c):
    return (CD / 2, CW / 2) if c["rotation"] == 0 else (CW / 2, CD / 2)

def wall_cover(walls, axis, pos, a, b):
    total = 0
    for w in walls:
        if axis == "h" and w["y1"] == w["y2"] and abs(w["y1"] - pos) <= TOL:
            lo, hi = sorted([w["x1"], w["x2"]])
        elif axis == "v" and w["x1"] == w["x2"] and abs(w["x1"] - pos) <= TOL:
            lo, hi = sorted([w["y1"], w["y2"]])
        else:
            continue
        total += max(0, min(hi, b) - max(lo, a))
    return total / (b - a)

def make_inside(blockers):
    """Inside a floor = inside its outline, made from the walls, openings and door/window lines;
    small gaps up to OUTLINE_GAP are closed."""
    lines = [LineString([(w["x1"], w["y1"]), (w["x2"], w["y2"])]) for w in blockers
             if (w["x1"], w["y1"]) != (w["x2"], w["y2"])]
    if not lines:
        return lambda px, py: False
    r = OUTLINE_GAP / 2
    grown = unary_union([l.buffer(r, cap_style=3, join_style=2) for l in lines])   # 1. thicken (square ends bridge gaps)
    parts = getattr(grown, "geoms", [grown])
    filled = unary_union([Polygon(p.exterior) for p in parts])                      # 2. fill the rooms in
    outline = prep(filled.buffer(-r, join_style=2))                                  # 3. shrink back to the walls
    return lambda px, py: outline.contains(Point(px, py))

def has_beam(beams, axis, pos, a, b):
    for bm in beams:
        if axis == "v" and bm["x1"] == bm["x2"] == pos:
            lo, hi = sorted([bm["y1"], bm["y2"]])
        elif axis == "h" and bm["y1"] == bm["y2"] == pos:
            lo, hi = sorted([bm["x1"], bm["x2"]])
        else:
            continue
        if lo <= a + TOL and hi >= b - TOL:
            return True
    return False

# ---------- beams for one level ----------
def make_beams(columns, walls, inside, warnings, bw, bd, ties=False, stairs=None):
    beams = []

    def add(axis, pos, name):
        if axis == "v":
            on = sorted([c for c in columns if abs(c["x"] - pos) <= half(c)[0]], key=lambda c: c["y"])
            pts = [(pos, c["y"]) for c in on]
        else:
            on = sorted([c for c in columns if abs(c["y"] - pos) <= half(c)[1]], key=lambda c: c["x"])
            pts = [(c["x"], pos) for c in on]
        for idx in range(len(on) - 1):
            c1, c2 = on[idx], on[idx + 1]
            p1, p2 = pts[idx], pts[idx + 1]
            a, b = (p1[1], p2[1]) if axis == "v" else (p1[0], p2[0])
            gap = b - a
            if gap <= 0:
                continue
            free = "free-standing" in (c1.get("status"), c2.get("status"))
            if ties and free and gap <= 1.5 * MAX_SPAN:     # ties carry no wall, so they may be longer
                kind = "tie beam"
            elif wall_cover(walls, axis, pos, a, b) >= 0.5:
                kind = "under wall"
            elif gap <= MAX_SPAN:
                kind = "open floor"
            else:
                warnings.append(f"Grid {name}: NO beam {c1['id']} to {c2['id']} ({gap} mm of open floor, longer than max span)")
                continue
            crosses = None
            for st in stairs or []:
                x1s, x2s, y1s, y2s = st["xmin"] + 100, st["xmax"] - 100, st["ymin"] + 100, st["ymax"] - 100
                if axis == "v" and x1s < pos < x2s and min(b, y2s) - max(a, y1s) > 0:
                    crosses = st
                if axis == "h" and y1s < pos < y2s and min(b, x2s) - max(a, x1s) > 0:
                    crosses = st
            if crosses:
                warnings.append(f"Grid {name}: NO beam {c1['id']} to {c2['id']} (it would cross stair {crosses['name']})")
                continue
            mx, my = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
            if kind == "open floor" and not inside(mx, my):
                continue   # would run outside the building
            if gap > WARN_SPAN:
                warnings.append(f"Beam {c1['id']}-{c2['id']} on grid {name}: {gap} mm, check beam depth")
            beams.append({"grid": name, "from": c1["id"], "to": c2["id"],
                          "x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1],
                          "length": gap, "kind": kind,
                          "width": bw, "depth": bd})

    for pos, name in gx:
        add("v", pos, name)
    for pos, name in gy:
        add("h", pos, name)
    for i, b in enumerate(beams):
        b["id"] = f"B{i + 1}"
    return beams

# ---------- extra beams ----------
def snap(v, positions, names):
    """Use the grid line if v is close to one (so slabs split there too)."""
    for p, n in zip(positions, names):
        if abs(p - v) <= TOL:
            return p, n
    return round(v), None

def crosses_stair(horiz, pos, s, e, stairs):
    for st in stairs or []:
        if horiz and st["ymin"] + 100 < pos < st["ymax"] - 100 and min(e, st["xmax"] - 100) - max(s, st["xmin"] + 100) > 0:
            return st
        if not horiz and st["xmin"] + 100 < pos < st["xmax"] - 100 and min(e, st["ymax"] - 100) - max(s, st["ymin"] + 100) > 0:
            return st
    return None

def add_secondary_beams(beams, upper_walls, stairs, warnings, bw, bd, loose=None):
    """Walls of the floor above with no beam under them get a beam that rests on the beams either side."""
    extra = []
    for w in upper_walls:
        if w["thickness"] < GRID_MIN_T:
            continue
        horiz = w["y1"] == w["y2"]
        a, b = sorted([w["x1"], w["x2"]]) if horiz else sorted([w["y1"], w["y2"]])
        if b - a < 1000:
            continue                                            # short wall stubs: skip
        pos, name = snap(w["y1"], ys, yn) if horiz else snap(w["x1"], xs, xn)
        where = name or f"{'y' if horiz else 'x'} = {round(pos)}"

        # is there already a beam under most of this wall?
        covered = 0
        for bm in beams + extra:
            if horiz and bm["y1"] == bm["y2"] and abs(bm["y1"] - pos) <= TOL:
                lo, hi = sorted([bm["x1"], bm["x2"]])
            elif not horiz and bm["x1"] == bm["x2"] and abs(bm["x1"] - pos) <= TOL:
                lo, hi = sorted([bm["y1"], bm["y2"]])
            else:
                continue
            covered += max(0, min(hi, b) - max(lo, a))
        if covered >= 0.5 * (b - a):
            continue

        # the beams crossing this line - the new beam rests on them
        cross = []
        for bm in beams:
            if horiz and bm["x1"] == bm["x2"]:
                lo, hi = sorted([bm["y1"], bm["y2"]])
                if lo - TOL <= pos <= hi + TOL:
                    cross.append(bm["x1"])
            elif not horiz and bm["y1"] == bm["y2"]:
                lo, hi = sorted([bm["x1"], bm["x2"]])
                if lo - TOL <= pos <= hi + TOL:
                    cross.append(bm["y1"])
        starts = [c for c in cross if c <= a + TOL]
        ends = [c for c in cross if c >= b - TOL]
        if not starts or not ends:
            warnings.append(f"Wall above on {where}: no beam under it and no beams to rest one on - engineer to check")
            if loose is not None:
                loose.append(((a + b) / 2, pos) if horiz else (pos, (a + b) / 2))
            continue
        s, e = max(starts), min(ends)
        st = crosses_stair(horiz, pos, s, e, stairs)
        if st:
            warnings.append(f"Wall above on {where}: a beam under it would cross stair {st['name']} - engineer to check")
            if loose is not None:
                loose.append(((a + b) / 2, pos) if horiz else (pos, (a + b) / 2))
            continue
        p1, p2 = ((s, pos), (e, pos)) if horiz else ((pos, s), (pos, e))
        length = round(e - s)
        extra.append({"grid": where, "from": "beam", "to": "beam",
                      "x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1],
                      "length": length, "kind": "secondary", "width": bw, "depth": bd})
        warnings.append(f"Secondary beam on {where}: {length} mm, carries a wall above - check by calculation")
    return extra

def tie_loose_columns(columns, beams, warnings, bw, bd):
    """Plinth level: a free-standing column with no beam at all gets a tie beam to the nearest beam or column."""
    def touches(c, bm):
        return any(abs(px - c["x"]) <= 300 and abs(py - c["y"]) <= 300
                   for px, py in ((bm["x1"], bm["y1"]), (bm["x2"], bm["y2"])))
    extra = []
    for c in columns:
        if c.get("status") != "free-standing" or any(touches(c, bm) for bm in beams + extra):
            continue
        best = None                                          # (length, x, y) of the other end
        for bm in beams:
            if bm["x1"] == bm["x2"]:
                lo, hi = sorted([bm["y1"], bm["y2"]])
                if lo <= c["y"] <= hi:
                    cand = (abs(bm["x1"] - c["x"]), bm["x1"], c["y"])
                else:
                    continue
            else:
                lo, hi = sorted([bm["x1"], bm["x2"]])
                if lo <= c["x"] <= hi:
                    cand = (abs(bm["y1"] - c["y"]), c["x"], bm["y1"])
                else:
                    continue
            if cand[0] > 0 and (best is None or cand < best):
                best = cand
        for d in columns:
            if d is not c and (d["x"] == c["x"] or d["y"] == c["y"]):
                L = abs(d["x"] - c["x"]) + abs(d["y"] - c["y"])
                if best is None or L < best[0]:
                    best = (L, d["x"], d["y"])
        if best is None:
            warnings.append(f"Column {c['id']}: free-standing with nothing to tie it to - engineer to check")
            continue
        L, x2, y2 = best
        extra.append({"grid": c["grid"], "from": c["id"], "to": "beam",
                      "x1": c["x"], "y1": c["y"], "x2": x2, "y2": y2,
                      "length": round(L), "kind": "tie beam", "width": bw, "depth": bd})
        warnings.append(f"Tie beam added for free-standing column {c['id']}: {round(L)} mm")
    return extra

# ---------- slabs for one level ----------
def make_slabs(beams, inside, stairs, inside_above, on_grade, warnings, thickness, inside_below=None):
    cells = [(i, j) for i in range(len(xs) - 1) for j in range(len(ys) - 1)
             if inside((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2)]
    parent = {c: c for c in cells}

    def find(c):
        while parent[c] != c:
            c = parent[c]
        return c

    def union(a, b):
        parent[find(a)] = find(b)

    for i, j in cells:
        if (i + 1, j) in parent and not has_beam(beams, "v", xs[i + 1], ys[j], ys[j + 1]):
            union((i, j), (i + 1, j))
        if (i, j + 1) in parent and not has_beam(beams, "h", ys[j + 1], xs[i], xs[i + 1]):
            union((i, j), (i, j + 1))

    groups = {}
    for c in cells:
        groups.setdefault(find(c), []).append(c)

    slabs, k = [], 0
    for g in groups.values():
        i0, i1 = min(c[0] for c in g), max(c[0] for c in g) + 1
        j0, j1 = min(c[1] for c in g), max(c[1] for c in g) + 1
        rectangular = len(g) == (i1 - i0) * (j1 - j0)
        pieces = [(i0, i1, j0, j1)] if rectangular else [(i, i + 1, j, j + 1) for i, j in g]

        for a0, a1, b0, b1 in pieces:
            k += 1
            p = {"id": f"S{k}", "name": f"{xn[a0]}-{xn[a1]} / {yn[b0]}-{yn[b1]}",
                 "xmin": xs[a0], "xmax": xs[a1], "ymin": ys[b0], "ymax": ys[b1],
                 "thickness": thickness, "rectangular": True}
            sx, sy = p["xmax"] - p["xmin"], p["ymax"] - p["ymin"]
            short, long_ = min(sx, sy), max(sx, sy)
            p["short_span"], p["long_span"] = short, long_
            p["type"] = "two-way" if long_ / short <= 2 else "one-way"

            for st in stairs or []:
                ox1, ox2 = max(p["xmin"], st["xmin"]), min(p["xmax"], st["xmax"])
                oy1, oy2 = max(p["ymin"], st["ymin"]), min(p["ymax"], st["ymax"])
                if ox1 < ox2 and oy1 < oy2:
                    p.setdefault("stair_openings", []).append({"xmin": ox1, "ymin": oy1, "xmax": ox2, "ymax": oy2})

            if on_grade:
                p["on_grade"] = True          # rests on the ground: no span checks
            else:
                if not rectangular:
                    warnings.append(f"Slab {p['id']} ({p['name']}) is part of an L-shaped area with no beam between, engineer to check")
                if short > 3500:
                    warnings.append(f"Slab {p['id']} ({p['name']}): short span {short} mm > 3500, check slab thickness by calculation")
                elif short / thickness > 32:
                    warnings.append(f"Slab {p['id']} ({p['name']}): span/thickness = {short / thickness:.1f} > 32, increase thickness")
                cx, cy = (p["xmin"] + p["xmax"]) / 2, (p["ymin"] + p["ymax"]) / 2
                if inside_above is not None and not inside_above(cx, cy):
                    p["terrace"] = True
                    warnings.append(f"Slab {p['id']} ({p['name']}) is an open terrace (no floor above) - check waterproofing and parapet")
                if inside_below is not None and not inside_below(cx, cy):
                    p["overhang"] = True
                    warnings.append(f"Slab {p['id']} ({p['name']}) is an overhang (nothing below it) - check the supports")
            slabs.append(p)
    return slabs


# ---------- slab edges on the outside of the floor with no beam ----------
def check_slab_edges(slabs, beams, warnings):
    def covered(horiz, pos, a, b):
        total = 0
        for bm in beams:
            if horiz and bm["y1"] == bm["y2"] and abs(bm["y1"] - pos) <= TOL:
                lo, hi = sorted([bm["x1"], bm["x2"]])
            elif not horiz and bm["x1"] == bm["x2"] and abs(bm["x1"] - pos) <= TOL:
                lo, hi = sorted([bm["y1"], bm["y2"]])
            else:
                continue
            total += max(0, min(hi, b) - max(lo, a))
        return total >= 0.5 * (b - a)

    def other_slab_at(px, py, me):
        return any(q is not me and q["xmin"] - 1 <= px <= q["xmax"] + 1 and q["ymin"] - 1 <= py <= q["ymax"] + 1
                   for q in slabs)

    for p in slabs:
        cx, cy = (p["xmin"] + p["xmax"]) / 2, (p["ymin"] + p["ymax"]) / 2
        edges = {                       # name: (horizontal?, line position, from, to, a point just outside)
            "bottom": (True,  p["ymin"], p["xmin"], p["xmax"], (cx, p["ymin"] - 200)),
            "top":    (True,  p["ymax"], p["xmin"], p["xmax"], (cx, p["ymax"] + 200)),
            "left":   (False, p["xmin"], p["ymin"], p["ymax"], (p["xmin"] - 200, cy)),
            "right":  (False, p["xmax"], p["ymin"], p["ymax"], (p["xmax"] + 200, cy)),
        }
        open_edges = [name for name, (h, pos, a, b, out) in edges.items()
                      if not other_slab_at(out[0], out[1], p) and not covered(h, pos, a, b)]
        if not open_edges:
            continue
        p["open_edges"] = open_edges
        corner = any(e in open_edges for e in ("left", "right")) and any(e in open_edges for e in ("bottom", "top"))
        if corner and min(p["xmax"] - p["xmin"], p["ymax"] - p["ymin"]) > 1200:
            p["open_corner"] = True
            warnings.append(f"Slab {p['id']} ({p['name']}): corner with no beam or column under its outer edges - needs support")
        else:
            warnings.append(f"Slab {p['id']} ({p['name']}): outer edge with no beam under it ({', '.join(open_edges)}) - check support")

# ---------- picture for one level ----------
def draw(k, walls, columns, beams, slabs, path):
    fig, ax = plt.subplots(figsize=(10, 10))
    for p in slabs:
        colour = ("lightblue" if p.get("terrace") else "lightgrey" if p.get("on_grade")
            else "peachpuff" if p.get("overhang") else "khaki")
        ax.add_patch(Rectangle((p["xmin"], p["ymin"]), p["xmax"] - p["xmin"], p["ymax"] - p["ymin"],
                               color=colour, alpha=0.4))
        ax.text((p["xmin"] + p["xmax"]) / 2, (p["ymin"] + p["ymax"]) / 2,
                f"{p['id']}\n{p['xmax'] - p['xmin']} x {p['ymax'] - p['ymin']}", ha="center", va="center", fontsize=7)
        for o in p.get("stair_openings", []):
            ax.add_patch(Rectangle((o["xmin"], o["ymin"]), o["xmax"] - o["xmin"], o["ymax"] - o["ymin"],
                                   fill=False, hatch="xx", color="green"))
    for g in grids:
        ax.plot([g["x1"], g["x2"]], [g["y1"], g["y2"]], color="grey", linestyle="--", linewidth=0.8)
    for w in walls:
        ax.plot([w["x1"], w["x2"]], [w["y1"], w["y2"]], color="lightgrey", linewidth=4)
    for b in beams:
        ax.plot([b["x1"], b["x2"]], [b["y1"], b["y2"]],
                color={"under wall": "navy", "secondary": "purple"}.get(b["kind"], "darkorange"), linewidth=2)
    for c in columns:
        hx, hy = half(c)
        ax.add_patch(Rectangle((c["x"] - hx, c["y"] - hy), 2 * hx, 2 * hy, color="black", zorder=4))
    ax.legend(handles=[Patch(color="navy", label="beam under wall"),
                       Patch(color="darkorange", label="beam across open floor"),
                       Patch(color="purple", label="secondary beam (rests on beams)"),                       
                       Patch(color="khaki", label="slab panel"),
                       Patch(color="lightblue", label="terrace slab"),
                        Patch(color="peachpuff", label="overhang slab"),
                       Patch(fill=False, hatch="xx", label="stair opening")],
              loc="upper left", bbox_to_anchor=(1.01, 1))
    ax.set_aspect("equal")
    ax.set_title(f"{level_name(k)}: beams and slabs")
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)

# ---------- every level ----------
levels_out = []
first = 0 if (PLINTH or GROUND_SLAB) else 1
for k in range(first, N + 1):
    warnings = []
    if k == 0:                                     # plinth level
        f0 = floors[0]
        walls, columns = f0["walls"], f0["columns"]
        inside = make_inside(f0["walls"] + f0["openings"] + f0["opening_lines"])
        inside_above, stairs = None, None
        inside_below = None
    else:
        below = floors[k - 1]                      # the floor this level is the ceiling of
        above = floors[k] if k < N else None       # the floor standing on this level
        walls = below["walls"] + (above["walls"] if above else [])
        columns = below["columns"]
        inside_below = make_inside(below["walls"] + below["openings"] + below["opening_lines"])
        inside_above = make_inside(above["walls"] + above["openings"] + above["opening_lines"]) if above else None
        # the slab carries the floor above too, including any part sticking out (overhang)
        inside = (lambda px, py: inside_below(px, py) or inside_above(px, py)) if above else inside_below
        stairs = [] if below["stairs"].get("none") else below["stairs"]["zones"]

    if k == 0:   # plinth level has its own sizes
        bw = S.get("plinth_beam_width", S["beam_width"])
        bd = S.get("plinth_beam_depth", S["beam_depth"])
        t = S.get("ground_slab_thickness", SLAB_T)
    else:
        bw, bd, t = S["beam_width"], S["beam_depth"], SLAB_T
    beams = make_beams(columns, walls, inside, warnings, bw, bd, k == 0, stairs) if (k > 0 or PLINTH) else []
    loose = []
    if k > 0 and above:
        beams += add_secondary_beams(beams, above["walls"], stairs, warnings, bw, bd, loose)
    if k == 0:
        beams += tie_loose_columns(columns, beams, warnings, bw, bd)
    for i, bm in enumerate(beams):
        bm["id"] = f"B{i + 1}"           # number them again, including the new ones
    slabs = make_slabs(beams, inside, stairs, inside_above, k == 0, warnings, t, inside_below) if (k > 0 or GROUND_SLAB) else []
    if k > 0:
        check_slab_edges(slabs, beams, warnings)
    for mx, my in loose:                           # walls above with no beam: mark the slab they stand on
        for p in slabs:
            if p["xmin"] - TOL <= mx <= p["xmax"] + TOL and p["ymin"] - TOL <= my <= p["ymax"] + TOL:
                p["wall_above"] = True

    folder = f"{OUT}/level_{k}"
    os.makedirs(folder, exist_ok=True)
    with open(f"{folder}/beams.json", "w") as f:
        json.dump(beams, f, indent=2)
    with open(f"{folder}/slabs.json", "w") as f:
        json.dump(slabs, f, indent=2)
    draw(k, walls, columns, beams, slabs, f"{folder}/beams_slabs_check.png")
    levels_out.append({"index": k, "name": level_name(k), "elevation": k * H, "beams": beams, "slabs": slabs})

    holes = sum(1 for p in slabs if p.get("stair_openings"))
    terraces = sum(1 for p in slabs if p.get("terrace"))
    print(f"\n--- {level_name(k)} (level {k}) ---")
    print(f"Beams: {len(beams)}   Slabs: {len(slabs)}  ({holes} with stair opening, {terraces} terrace)")
    for w in warnings:
        print("  " + w)

with open(f"{OUT}/levels.json", "w") as f:
    json.dump({"levels": levels_out}, f, indent=2)

# the first suspended level also goes in the main folder (used by the editor and preview until M4/M5)
lvl1 = next(l for l in levels_out if l["index"] == 1)
with open(f"{OUT}/beams.json", "w") as f:
    json.dump(lvl1["beams"], f, indent=2)
with open(f"{OUT}/slabs.json", "w") as f:
    json.dump(lvl1["slabs"], f, indent=2)
shutil.copy(f"{OUT}/level_1/beams_slabs_check.png", f"{OUT}/beams_slabs_check.png")