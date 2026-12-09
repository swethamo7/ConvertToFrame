import json
import string
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

with open("settings.json") as f:
    settings = json.load(f)
MAX_SPAN = settings["max_span"]
WARN_SPAN = settings["warn_span"]
print(f"Using max_span = {MAX_SPAN}, warn_span = {WARN_SPAN}")
MIN_WALL_LEN = 1000   # mm: a line needs this much wall to become a grid
OVERHANG = 1000       # mm: how far grid lines stick out past the building

import glob
floor_files = sorted(glob.glob("data/output/floor_*/walls_joined.json"))
walls = []
for path in floor_files or ["data/output/walls_joined.json"]:
    with open(path) as f:
        walls += json.load(f)
print(f"Grids made from the walls of {len(floor_files) or 1} floor(s)")
with open("data/output/nodes.json") as f:
    nodes = json.load(f)
with open("data/output/stairs.json") as f:
    stairs = json.load(f)

# 1. Total wall length on each line (ignoring thin partition walls)
GRID_MIN_T = settings.get("grid_min_thickness", 115)
GRID_MERGE = settings.get("grid_merge_tol", 300)

xs, ys = {}, {}
for w in walls:
    if w["thickness"] < GRID_MIN_T:
        continue   # partition wall: not a structural line
    length = abs(w["x2"] - w["x1"]) + abs(w["y2"] - w["y1"])
    if w["x1"] == w["x2"]:
        xs[w["x1"]] = xs.get(w["x1"], 0) + length
    else:
        ys[w["y1"]] = ys.get(w["y1"], 0) + length

# merge lines that are very close; keep the one with the most wall
def merge_lines(lengths):
    out = []
    pos = sorted(lengths)
    group = [pos[0]]
    for p in pos[1:] + [None]:
        if p is not None and p - group[-1] <= GRID_MERGE:
            group.append(p)
            continue
        if sum(lengths[q] for q in group) >= MIN_WALL_LEN:
            out.append(max(group, key=lambda q: lengths[q]))
        if p is not None:
            group = [p]
    return out

grid_x = merge_lines(xs)
grid_y = merge_lines(ys)

# 2. Name them: numbers left to right, letters bottom to top (no I or O)
letters = [c for c in string.ascii_uppercase if c not in "IO"]
x_names = [str(i + 1) for i in range(len(grid_x))]
y_names = letters[:len(grid_y)]

xmin, xmax = grid_x[0] - OVERHANG, grid_x[-1] + OVERHANG
ymin, ymax = grid_y[0] - OVERHANG, grid_y[-1] + OVERHANG

grids = []
for name, x in zip(x_names, grid_x):
    grids.append({"name": name, "x1": x, "y1": ymin, "x2": x, "y2": ymax})
for name, y in zip(y_names, grid_y):
    grids.append({"name": name, "x1": xmin, "y1": y, "x2": xmax, "y2": y})

with open("data/output/grids.json", "w") as f:
    json.dump(grids, f, indent=2)

# 3. Report spacing
def report(positions, names):
    for k in range(len(positions) - 1):
        gap = positions[k + 1] - positions[k]
        if gap > MAX_SPAN:
            flag = "   <-- TOO LONG: needs a column"
        elif gap > WARN_SPAN:
            flag = "   <-- long: engineer to check beam depth"
        else:
            flag = ""
        print(f"  {names[k]} to {names[k + 1]}: {gap} mm{flag}")

print("Vertical grids:", dict(zip(x_names, grid_x)))
report(grid_x, x_names)
print("Horizontal grids:", dict(zip(y_names, grid_y)))
report(grid_y, y_names)

# 4. Picture
fig, ax = plt.subplots(figsize=(10, 10))
for g in grids:
    ax.plot([g["x1"], g["x2"]], [g["y1"], g["y2"]], color="grey", linestyle="--", linewidth=1)
for name, x in zip(x_names, grid_x):
    ax.text(x, ymax, name, ha="center", va="center", fontsize=9,
            bbox=dict(boxstyle="circle", fc="white", ec="black"))
for name, y in zip(y_names, grid_y):
    ax.text(xmin, y, name, ha="center", va="center", fontsize=9,
            bbox=dict(boxstyle="circle", fc="white", ec="black"))
for w in walls:
    ax.plot([w["x1"], w["x2"]], [w["y1"], w["y2"]], color="black", linewidth=2)
for s in ([] if stairs.get("none") else stairs["zones"]):
    ax.add_patch(Rectangle((s["xmin"], s["ymin"]), s["size_x"], s["size_y"], color="green", alpha=0.3))
ax.set_aspect("equal")
ax.set_title("Structural grids")
plt.savefig("data/output/grids_check.png", dpi=150)
plt.close()