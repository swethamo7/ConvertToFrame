import json
import math
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import common
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union
from shapely.prepared import prep
import os

SAME_SPOT = 50       # mm: columns this close on two floors count as the same column
CLEAR_OF_WALL = 300  # mm: a free-standing column must be at least this far from the lower floor's walls
SNAP = 300           # mm: an upper column this close to the one below is moved on top of it
ON_WALL = 150        # mm: an upper column this close to a lower wall gets a column added in that wall

with open("settings.json") as f:
    S = json.load(f)
n = len(S.get("floors") or [None])
OUTLINE_GAP = S.get("outline_gap", 600)   # mm: small gaps in a floor's outline are closed
CW, CD = S["column_width"], S["column_depth"]

def load(path):
    with open(path) as f:
        return json.load(f)

grids = load("data/output/grids.json")
cols = [load(f"data/output/floor_{i}/columns.json") for i in range(n)]
walls = [load(f"data/output/floor_{i}/walls_joined.json") for i in range(n)]
openings = [load(f"data/output/floor_{i}/openings.json") for i in range(n)]
opening_lines = [load(f"data/output/floor_{i}/opening_lines.json") if os.path.exists(f"data/output/floor_{i}/opening_lines.json") else []
                 for i in range(n)]
keep_clear = [load(f"data/output/floor_{i}/keep_clear.json") if os.path.exists(f"data/output/floor_{i}/keep_clear.json") else []
              for i in range(n)]

def in_clear(i, c):
    """Is column c inside a keep-clear area of floor i?"""
    return any(z["xmin"] + 100 < c["x"] < z["xmax"] - 100 and z["ymin"] + 100 < c["y"] < z["ymax"] - 100
               for z in keep_clear[i])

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

def dist_to_walls(px, py, wall_list):
    best = float("inf")
    for w in wall_list:
        dx, dy = w["x2"] - w["x1"], w["y2"] - w["y1"]
        L2 = dx * dx + dy * dy
        t = 0 if L2 == 0 else max(0, min(1, ((px - w["x1"]) * dx + (py - w["y1"]) * dy) / L2))
        cx, cy = w["x1"] + t * dx, w["y1"] + t * dy
        best = min(best, math.hypot(px - cx, py - cy))
    return best

def same(a, b):
    return a["grid"] == b["grid"] and abs(a["x"] - b["x"]) <= SAME_SPOT and abs(a["y"] - b["y"]) <= SAME_SPOT

inside_of = [make_inside(walls[i] + openings[i] + opening_lines[i]) for i in range(n)]
XS = sorted(g["x1"] for g in grids if g["x1"] == g["x2"])     # vertical grid lines
YS = sorted(g["y1"] for g in grids if g["y1"] == g["y2"])     # horizontal grid lines

def edge_of_floor(j, x, y):
    """Is grid point (x, y) on the edge of floor j's area - seen the same way as the slabs:
    a grid cell belongs to the floor if its middle is inside the floor's outline."""
    if x not in XS or y not in YS:
        return False                                      # not on a grid point (a moved column)
    i, k = XS.index(x), YS.index(y)
    cells = []
    for a in (i - 1, i):
        for b in (k - 1, k):
            if 0 <= a < len(XS) - 1 and 0 <= b < len(YS) - 1:
                cells.append(inside_of[j]((XS[a] + XS[a + 1]) / 2, (YS[b] + YS[b + 1]) / 2))
            else:
                cells.append(False)                       # outside the grid altogether
    return any(cells) and not all(cells)                  # some cells covered, some not = edge or corner

# ---------- 1. top-down: carry columns under overhangs down to the ground ----------
free = [0] * n
under = [0] * n      # columns added on a lower floor's wall, under a column above
up = [0] * n         # columns continued up from the floor below, at the edge of a floor
for j in range(n - 1, 0, -1):
    for c in cols[j]:
        if any(((d["x"] - c["x"]) ** 2 + (d["y"] - c["y"]) ** 2) ** 0.5 <= SNAP for d in cols[j - 1]):
            continue                                    # a column below is close enough (lined up later)
        if in_clear(j - 1, c):
            continue                                    # keep the parking area clear
        d_wall = dist_to_walls(c["x"], c["y"], walls[j - 1])
        d_open = dist_to_walls(c["x"], c["y"], openings[j - 1])
        outside_below = not inside_of[j - 1](c["x"], c["y"])
        if d_wall <= ON_WALL and d_open >= CLEAR_OF_WALL:
            new = dict(c)
            new["status"] = "added"
            new["note"] = "added under the column above (it stands on this wall)"
            cols[j - 1].append(new)
            under[j - 1] += 1
        elif outside_below and min(d_wall, d_open) >= CLEAR_OF_WALL:
            new = dict(c)
            new["status"] = "free-standing"
            new["note"] = "free-standing column under an overhang (outside the floor below)"
            cols[j - 1].append(new)
            free[j - 1] += 1

# ---------- 1b. carry columns up at the edge of the floor above ----------
for j in range(1, n):
    for d in cols[j - 1]:
        if any(same(c, d) for c in cols[j]):
            continue                                       # already has a column above
        x, y = d["x"], d["y"]
        on_edge = edge_of_floor(j, x, y)                   # same grid cells the slabs use
        if not on_edge or in_clear(j, d):
            continue
        if min(dist_to_walls(x, y, openings[j]), dist_to_walls(x, y, opening_lines[j])) < CLEAR_OF_WALL:
            continue                                       # would stand in a door or window of the floor above
        new = dict(d)
        new["status"] = "added"
        new["note"] = "continued up from the floor below (edge of this floor)"
        cols[j].append(new)
        up[j] += 1

# ---------- 2. bottom-up: keep upper columns only if there is a column below ----------
final, dropped, warnings = [], [[] for _ in range(n)], []
for j in range(n):
    if j == 0:
        final.append(cols[0])
        continue
    kept = []
    for c in cols[j]:
        match = [d for d in final[j - 1] if d["grid"] == c["grid"]]
        near = [d for d in match if math.hypot(d["x"] - c["x"], d["y"] - c["y"]) <= SNAP]
        if any(same(d, c) for d in match):
            kept.append(c)
        elif near:
            d = min(near, key=lambda d: math.hypot(d["x"] - c["x"], d["y"] - c["y"]))
            gap = round(math.hypot(d["x"] - c["x"], d["y"] - c["y"]))
            c["x"], c["y"], c["rotation"] = d["x"], d["y"], d["rotation"]
            c["status"] = "moved"
            c["note"] = f"lined up with the column below (was {gap} mm off) - check the openings on this floor"
            warnings.append(f"{common.floor_name(j)}: moved column at {c['grid']} by {gap} mm to sit on the column below")
            kept.append(c)
        else:   
            if not match and in_clear(j - 1, c):
                why = "above a keep-clear area (parking) - needs a transfer beam"
            elif not match:
                why = "no column below, and the spot below is inside the floor or next to its walls"
            else:
                gap = round(abs(match[0]["x"] - c["x"]) + abs(match[0]["y"] - c["y"]))
                why = f"the column below is {gap} mm away"
            warnings.append(f"{common.floor_name(j)}: dropped column at {c['grid']} ({why})")
            dropped[j].append(c)
    final.append(kept)

# ---------- 3. one ID per column for the whole building ----------
ids = {}
for fl in final:
    for c in fl:
        if c["grid"] not in ids:
            ids[c["grid"]] = f"C{len(ids) + 1}"
        c["id"] = ids[c["grid"]]

# ---------- 4. save ----------
for i, fl in enumerate(final):
    with open(f"data/output/floor_{i}/columns_final.json", "w") as f:
        json.dump(fl, f, indent=2)
with open("data/output/columns_by_floor.json", "w") as f:
    json.dump({"floors": [{"name": common.floor_name(i), "columns": final[i]} for i in range(n)]}, f, indent=2)
with open("data/output/columns.json", "w") as f:
    json.dump(final[0], f, indent=2)

# ---------- 5. report ----------
for i in range(n):
    print(f"{common.floor_name(i)}: {len(final[i])} columns kept ({free[i]} free-standing, {under[i]} added under columns above, "
          f"{up[i]} continued up), {len(dropped[i])} dropped")
print("Warnings:")
for w in warnings:
    print("  " + w)
if not warnings:
    print("  none - every upper column has a column below it")

# ---------- 6. one picture per floor ----------
for i in range(n):
    fig, ax = plt.subplots(figsize=(10, 10))
    for g in grids:
        ax.plot([g["x1"], g["x2"]], [g["y1"], g["y2"]], color="grey", linestyle="--", linewidth=0.8)
    for w in walls[i]:
        ax.plot([w["x1"], w["x2"]], [w["y1"], w["y2"]], color="lightgrey", linewidth=3)
    for c in final[i]:
        w_, h_ = (CD, CW) if c["rotation"] == 0 else (CW, CD)
        colour = "darkorange" if c.get("status") == "free-standing" else "black"
        ax.add_patch(Rectangle((c["x"] - w_ / 2, c["y"] - h_ / 2), w_, h_, color=colour, zorder=4))
        ax.text(c["x"] + 250, c["y"] + 250, c["id"], fontsize=6)
    for c in dropped[i]:
        ax.scatter(c["x"], c["y"], marker="x", color="red", s=90, zorder=5)
    ax.set_aspect("equal")
    ax.set_title(f"{common.floor_name(i)}: {len(final[i])} columns ({free[i]} free-standing, orange), "
                 f"{len(dropped[i])} dropped (red x)")
    plt.savefig(f"data/output/floor_{i}/columns_final.png", dpi=150)
    if i == 0:
        plt.savefig("data/output/columns_check.png", dpi=150)
    plt.close(fig)