import json
import math
import matplotlib.pyplot as plt
import os
import glob
import common
from matplotlib.patches import Rectangle, Patch

# ---------- settings ----------
with open("settings.json") as f:
    S = json.load(f)
MAX_SPAN = S["max_span"]
WARN_SPAN = S["warn_span"]
CW, CD = S["column_width"], S["column_depth"]
CLEAR = S["opening_clearance"]
TOL = S.get("grid_merge_tol", 300)   # mm: how far a wall may be from its grid line
MIN_GAP = S.get("min_column_gap", 1000)   # mm: a moved column closer than this to another column is removed

# this floor's own walls, openings and stairs; the grid is shared by all floors
FOLDER = f"data/output/floor_{common.FLOOR}"
if not os.path.isdir(FOLDER):
    FOLDER = "data/output"
print(f"--- {common.floor_name(common.FLOOR)} ---")

def load(name, folder=None):
    with open(f"{folder or FOLDER}/{name}") as f:
        return json.load(f)

walls = load("walls_joined.json")
openings = load("openings.json")
stairs = load("stairs.json")
stair_zones = [] if stairs.get("none") else stairs["zones"]
keep_clear = load("keep_clear.json") if os.path.exists(f"{FOLDER}/keep_clear.json") else []

def in_clear(x, y):
    """Inside a keep-clear area (100 mm margin, so columns on its edges are still allowed)."""
    return any(z["xmin"] + 100 < x < z["xmax"] - 100 and z["ymin"] + 100 < y < z["ymax"] - 100 for z in keep_clear)
grids = load("grids.json", "data/output")

gx = {g["name"]: g["x1"] for g in grids if g["x1"] == g["x2"]}   # vertical grids
gy = {g["name"]: g["y1"] for g in grids if g["y1"] == g["y2"]}   # horizontal grids

# ---------- helpers ----------
def on_h_wall(x, y):
    return any(abs(w["y1"] - y) <= TOL and min(w["x1"], w["x2"]) - 1 <= x <= max(w["x1"], w["x2"]) + 1
               for w in walls if w["y1"] == w["y2"])

def on_v_wall(x, y):
    return any(abs(w["x1"] - x) <= TOL and min(w["y1"], w["y2"]) - 1 <= y <= max(w["y1"], w["y2"]) + 1
               for w in walls if w["x1"] == w["x2"])

def openings_on(axis, pos):
    out = []
    for o in openings:
        if axis == "h" and o["y1"] == o["y2"] and abs(o["y1"] - pos) <= TOL:
            out.append((min(o["x1"], o["x2"]), max(o["x1"], o["x2"]), o["type"]))
        if axis == "v" and o["x1"] == o["x2"] and abs(o["x1"] - pos) <= TOL:
            out.append((min(o["y1"], o["y2"]), max(o["y1"], o["y2"]), o["type"]))
    return out

def clash(p, half, ranges):
    for a, b, t in ranges:
        if p + half + CLEAR > a and p - half - CLEAR < b:
            return (a, b, t)
    return None

def slide(p, half, ranges, ok):
    a, b, t = clash(p, half, ranges)
    options = sorted([a - half - CLEAR, b + half + CLEAR], key=lambda q: abs(q - p))
    for q in options:
        if ok(q) and clash(q, half, ranges) is None:
            return q, t
    return None, t

def wall_cover(axis, pos, p1, p2):
    total = 0
    for w in walls:
        if axis == "h" and w["y1"] == w["y2"] and abs(w["y1"] - pos) <= TOL:
            a, b = min(w["x1"], w["x2"]), max(w["x1"], w["x2"])
        elif axis == "v" and w["x1"] == w["x2"] and abs(w["x1"] - pos) <= TOL:
            a, b = min(w["y1"], w["y2"]), max(w["y1"], w["y2"])
        else:
            continue
        total += max(0, min(b, p2) - max(a, p1))
    return total / (p2 - p1)

# ---------- 1. columns at grid intersections ----------
columns, rejected, warnings = [], [], []

for yn, y in gy.items():
    for xn, x in gx.items():
        name = f"{yn}{xn}"
        on_h, on_v = on_h_wall(x, y), on_v_wall(x, y)
        if not (on_h or on_v):
            rejected.append((name, x, y, "open floor, no wall"))
            continue
        if any(s["xmin"] <= x <= s["xmax"] and s["ymin"] <= y <= s["ymax"] for s in stair_zones):
            rejected.append((name, x, y, "inside stair zone"))
            continue
        if in_clear(x, y):
            rejected.append((name, x, y, "inside a keep-clear area (parking)"))
            continue

        rot = 0 if on_h else 90
        hx, hy = (CD / 2, CW / 2) if rot == 0 else (CW / 2, CD / 2)
        col = {"grid": name, "x": x, "y": y, "rotation": rot, "status": "on grid", "note": ""}

        h_hit = clash(x, hx, openings_on("h", y)) if on_h else None
        v_hit = clash(y, hy, openings_on("v", x)) if on_v else None

        if h_hit or v_hit:
            if on_h and on_v:
                col["status"] = "clash"
                col["note"] = "junction column touches an opening"
            elif on_h:
                q, t = slide(x, hx, openings_on("h", y), lambda q: on_h_wall(q, y))
                if q is None:
                    rejected.append((name, x, y, f"clashes with {t}, no room to move"))
                    continue
                col["x"] = round(q)
                col["status"] = "moved"
                col["note"] = f"moved {round(q - x)} mm along wall to clear {t}"
            else:
                q, t = slide(y, hy, openings_on("v", x), lambda q: on_v_wall(x, q))
                if q is None:
                    rejected.append((name, x, y, f"clashes with {t}, no room to move"))
                    continue
                col["y"] = round(q)
                col["status"] = "moved"
                col["note"] = f"moved {round(q - y)} mm along wall to clear {t}"
        columns.append(col)

# ---------- 1b. remove moved columns that ended up too close to another column ----------
def shift(c):
    yn = c["grid"].rstrip("0123456789")   # letter part of the grid name, e.g. "E"
    xn = c["grid"][len(yn):]              # number part, e.g. "8"
    return abs(c["x"] - gx[xn]) + abs(c["y"] - gy[yn])   # how far it slid from its grid point

fixed = [c for c in columns if c["status"] != "moved"]
keep = list(fixed)
for c in sorted(columns, key=shift):
    if c["status"] != "moved":
        continue   # only columns that slid are checked
    near = [d for d in keep if math.hypot(d["x"] - c["x"], d["y"] - c["y"]) < MIN_GAP]
    if near:
        gap = round(math.hypot(near[0]["x"] - c["x"], near[0]["y"] - c["y"]))
        rejected.append((c["grid"], c["x"], c["y"],
                         f"slid to clear an opening but ended {gap} mm from {near[0]['grid']} - removed"))
        continue
    keep.append(c)
columns = sorted(keep, key=lambda c: (c["y"], c["x"]))

# ---------- 1c. columns on grid lines that are too close together ----------
# walls of every floor, so the same column is kept on every floor
ALL_WALLS = []
for p in glob.glob("data/output/floor_*/walls_joined.json"):
    with open(p) as f:
        ALL_WALLS += json.load(f)
ALL_WALLS = ALL_WALLS or walls
XS, YS = sorted(gx.values()), sorted(gy.values())

def wall_length_on(axis, pos):
    """Total wall length (all floors) along one grid line."""
    total = 0
    for w in ALL_WALLS:
        if axis == "v" and w["x1"] == w["x2"] and abs(w["x1"] - pos) <= TOL:
            total += abs(w["y2"] - w["y1"])
        elif axis == "h" and w["y1"] == w["y2"] and abs(w["y1"] - pos) <= TOL:
            total += abs(w["x2"] - w["x1"])
    return total

def walls_meet(x, y):
    """True if walls (any floor) run through this point in both directions - a corner or junction."""
    h = any(w["y1"] == w["y2"] and abs(w["y1"] - y) <= TOL and min(w["x1"], w["x2"]) - 1 <= x <= max(w["x1"], w["x2"]) + 1
            for w in ALL_WALLS)
    v = any(w["x1"] == w["x2"] and abs(w["x1"] - x) <= TOL and min(w["y1"], w["y2"]) - 1 <= y <= max(w["y1"], w["y2"]) + 1
            for w in ALL_WALLS)
    return h and v

def importance(c, along):
    """Which of two close columns to keep: outer edge first, then corners/junctions, then the longer crossing wall."""
    edge = c["x"] in (XS[0], XS[-1]) or c["y"] in (YS[0], YS[-1])
    crossing = wall_length_on("v", c["x"]) if along == "x" else wall_length_on("h", c["y"])
    return (edge, walls_meet(c["x"], c["y"]), crossing)

removed = set()
for key, along in (("y", "x"), ("x", "y")):          # same horizontal line, then same vertical line
    lines = {}
    for c in columns:
        lines.setdefault(c[key], []).append(c)
    for line in lines.values():
        line.sort(key=lambda c: c[along])
        for a, b in zip(line, line[1:]):
            if id(a) in removed or id(b) in removed:
                continue
            gap = b[along] - a[along]
            if 0 < gap < MIN_GAP:
                lose, kept = (a, b) if importance(a, along) < importance(b, along) else (b, a)
                removed.add(id(lose))
                rejected.append((lose["grid"], lose["x"], lose["y"],
                                 f"only {round(gap)} mm from {kept['grid']} - removed (grid lines too close)"))
columns = [c for c in columns if id(c) not in removed]

# ---------- 2. span check along walled grid lines ----------
added = []
for axis, lines in (("h", gy), ("v", gx)):
    for ln, pos in lines.items():
        key = "y" if axis == "h" else "x"
        along = "x" if axis == "h" else "y"
        on_line = sorted([c for c in columns if c[key] == pos], key=lambda c: c[along])
        for c1, c2 in zip(on_line, on_line[1:]):
            p1, p2 = c1[along], c2[along]
            gap = p2 - p1
            if gap <= 0:
                continue   # two columns at the same spot
            if wall_cover(axis, pos, p1, p2) < 0.5:
                continue   # open floor: handled in the beam step
            if gap > MAX_SPAN:
                n = math.ceil(gap / MAX_SPAN)
                ranges = openings_on(axis, pos)
                ok = (lambda q: on_h_wall(q, pos)) if axis == "h" else (lambda q: on_v_wall(pos, q))
                for k in range(1, n):
                    p = p1 + gap * k / n
                    q = p
                    if clash(p, CD / 2, ranges):
                        q, t = slide(p, CD / 2, ranges, ok)
                    if q is None or not ok(q):
                        warnings.append(f"Grid {ln}: {c1['grid']} to {c2['grid']} = {gap} mm is too long, and there is no room for an extra column")
                        continue
                    x, y = (q, pos) if axis == "h" else (pos, q)
                    if in_clear(x, y):
                        warnings.append(f"Grid {ln}: {c1['grid']} to {c2['grid']} = {gap} mm, no column added (keep-clear area) - needs a deeper beam")
                        continue
                    added.append({"grid": f"{c1['grid']}-{c2['grid']}", "x": round(x), "y": round(y),
                                  "rotation": 0 if axis == "h" else 90, "status": "added",
                                  "note": f"added to break a {gap} mm span"})
            elif gap > WARN_SPAN:
                warnings.append(f"Grid {ln}: {c1['grid']} to {c2['grid']} = {gap} mm, engineer to check beam depth")

columns += added

# ---------- 3. stair overlap check ----------
for c in columns:
    hx, hy = (CD / 2, CW / 2) if c["rotation"] == 0 else (CW / 2, CD / 2)
    for s in stair_zones:
        ox = min(c["x"] + hx, s["xmax"]) - max(c["x"] - hx, s["xmin"])
        oy = min(c["y"] + hy, s["ymax"]) - max(c["y"] - hy, s["ymin"])
        if ox > 0 and oy > 0:
            warnings.append(f"Column at {c['grid']} cuts into stair {s['name']} by {round(min(ox, oy))} mm")
# ---------- 4. save ----------
for i, c in enumerate(columns):
    c["id"] = f"C{i + 1}"
    c["width"], c["depth"] = CW, CD

with open(f"{FOLDER}/columns.json", "w") as f:
    json.dump(columns, f, indent=2)

# ---------- 5. report ----------
count = lambda s: sum(1 for c in columns if c["status"] == s)
print(f"Columns: {len(columns)}  (on grid {count('on grid')}, moved {count('moved')}, "
      f"added {count('added')}, clash {count('clash')})")
for c in columns:
    if c["status"] != "on grid":
        print(f"  {c['id']} at {c['grid']}: {c['status']} - {c['note']}")
print("Skipped grid points:")
for name, x, y, why in rejected:
    print(f"  {name}: {why}")
print("Warnings:")
for w in warnings:
    print("  " + w)
if not warnings:
    print("  none")

# ---------- 6. picture ----------
colours = {"on grid": "black", "moved": "orange", "added": "purple", "clash": "red"}
fig, ax = plt.subplots(figsize=(10, 10))
for g in grids:
    ax.plot([g["x1"], g["x2"]], [g["y1"], g["y2"]], color="grey", linestyle="--", linewidth=0.8)
for w in walls:
    ax.plot([w["x1"], w["x2"]], [w["y1"], w["y2"]], color="lightgrey", linewidth=3)
for o in openings:
    ax.plot([o["x1"], o["x2"]], [o["y1"], o["y2"]], color="red" if o["type"] == "door" else "blue", linewidth=3)
for s in stair_zones:
    ax.add_patch(Rectangle((s["xmin"], s["ymin"]), s["size_x"], s["size_y"], color="green", alpha=0.3))
for c in columns:
    w_, h_ = (CD, CW) if c["rotation"] == 0 else (CW, CD)
    ax.add_patch(Rectangle((c["x"] - w_ / 2, c["y"] - h_ / 2), w_, h_, color=colours[c["status"]], zorder=4))
    ax.text(c["x"] + 250, c["y"] + 250, c["id"], fontsize=6)
for name, x, y, why in rejected:
    ax.scatter(x, y, marker="x", color="grey", s=80, zorder=4)
ax.legend(handles=[Patch(color=c, label=s) for s, c in colours.items()], loc="upper left", bbox_to_anchor=(1.01, 1))
ax.set_aspect("equal")
ax.set_title("Suggested columns")
plt.savefig(f"{FOLDER}/columns_check.png", dpi=150, bbox_inches="tight")
plt.close(fig)