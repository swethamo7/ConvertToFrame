import common
import math
import json
import os
from collections import Counter
import ezdxf
from ezdxf import bbox
import matplotlib.pyplot as plt

ANGLE_TOL = math.radians(2)   # lines within 2 degrees count as straight
MIN_T, MAX_T = 60, 300        # allowed wall thickness in mm
MIN_OVERLAP = 100             # shortest wall piece in mm

doc = common.load_dxf()
common.layer_report(doc)
msp = doc.modelspace()

def wall_segments():
    """Every straight piece on the wall layer: LINEs, and the straight parts of polylines."""
    for e in msp:
        if common.layer_kind(e.dxf.layer) != "wall":
            continue
        if e.dxftype() == "LINE":
            yield e.dxf.start, e.dxf.end
        elif e.dxftype() in ("LWPOLYLINE", "POLYLINE"):
            for seg in e.virtual_entities():          # split the polyline into its pieces
                if seg.dxftype() == "LINE":
                    yield seg.dxf.start, seg.dxf.end

# 1. Sort wall lines into horizontal and vertical
horiz, vert = [], []
for start, end in wall_segments():
    x1, y1 = start.x, start.y
    x2, y2 = end.x, end.y
    ang = math.atan2(abs(y2 - y1), abs(x2 - x1))
    if ang <= ANGLE_TOL:
        horiz.append((min(x1, x2), max(x1, x2), (y1 + y2) / 2))
    elif abs(ang - math.pi / 2) <= ANGLE_TOL:
        vert.append((min(y1, y2), max(y1, y2), (x1 + x2) / 2))
    else:
        print("Skipped slanted line:", (round(x1), round(y1)), (round(x2), round(y2)))

# 2. Pair up parallel lines that form a wall
def pair_up(lines):
    walls = []
    for i in range(len(lines)):
        a1, a2, pa = lines[i]
        for j in range(i + 1, len(lines)):
            b1, b2, pb = lines[j]
            t = abs(pa - pb)
            if not (MIN_T <= t <= MAX_T):
                continue
            s, e = max(a1, b1), min(a2, b2)
            if e - s < MIN_OVERLAP:
                continue
            walls.append((s, e, (pa + pb) / 2, t))
    return walls

# 3. Build the centrelines
centrelines = []
for s, e, y, t in pair_up(horiz):
    centrelines.append({"x1": round(s), "y1": round(y), "x2": round(e), "y2": round(y), "thickness": round(t)})
for s, e, x, t in pair_up(vert):
    centrelines.append({"x1": round(x), "y1": round(s), "x2": round(x), "y2": round(e), "thickness": round(t)})

# 4. Report and save
print("Wall centrelines found:", len(centrelines))
print("Thicknesses (mm: count):", dict(Counter(c["thickness"] for c in centrelines)))

# 5. sanity checks - plain-English messages for the window
name = common.floor_name(common.FLOOR)
if not any(common.layer_kind(e.dxf.layer) == "wall" for e in msp):
    common.problem(f"No wall layer recognised on the {name}. Put the word WALL in the wall layer's name "
                   f"(e.g. A-WALL or Walls), or add it under \"layers\" in settings.json.")
if not centrelines:
    common.problem(f"Wall lines were found on the {name}, but no walls could be made from them. Walls must be drawn "
                   f"as pairs of parallel lines {MIN_T}-{MAX_T} mm apart - check the units (now: {common.USED_UNITS}).")
if len(centrelines) < 4:
    common.problem(f"Only {len(centrelines)} wall(s) found on the {name}. "
                   f"Check the wall layer and the units (now: {common.USED_UNITS}).")

xs = [c[k] for c in centrelines for k in ("x1", "x2")]
ys = [c[k] for c in centrelines for k in ("y1", "y2")]
size = max(max(xs) - min(xs), max(ys) - min(ys))
if size > 300000 or size < 3000:
    common.problem(f"The {name} comes out {size / 1000:,.1f} m across, which looks wrong. "
                   f"Are the units right? (now: {common.USED_UNITS}) - change them next to the drawing.")

if common.FLOOR > 0 and os.path.exists("data/output/floor_0/walls.json"):
    with open("data/output/floor_0/walls.json") as f:
        ground = json.load(f)
    gx = [c[k] for c in ground for k in ("x1", "x2")]
    gy = [c[k] for c in ground for k in ("y1", "y2")]
    gap_x = max(0, max(min(xs), min(gx)) - min(max(xs), max(gx)))
    gap_y = max(0, max(min(ys), min(gy)) - min(max(ys), max(gy)))
    if gap_x > 0 or gap_y > 0:
        common.problem(f"The {name} does not overlap the Ground Floor (it is {max(gap_x, gap_y) / 1000:.1f} m away). "
                       f"All floors must be drawn at the same coordinates - move it in AutoCAD.")

with open("data/output/walls.json", "w") as f:
    json.dump(centrelines, f, indent=2)

# every line drawn on the door / window layers (recognised as an opening or not).
# Used for the floor outline: a big window or folding door still "closes" the wall,
# while a terrace or balcony (nothing drawn across it) stays open.
def pieces(e):
    t = e.dxftype()
    if t == "LINE":
        yield e.dxf.start, e.dxf.end
    elif t == "ARC":
        yield e.start_point, e.end_point
    elif t in ("LWPOLYLINE", "POLYLINE", "INSERT"):
        try:
            for sub in e.virtual_entities():          # polylines -> pieces, blocks -> their contents
                yield from pieces(sub)
        except Exception:
            pass

opening_lines = []
for e in msp:
    if common.layer_kind(e.dxf.layer) in ("door", "window"):
        for a, b in pieces(e):
            opening_lines.append({"x1": round(a.x), "y1": round(a.y), "x2": round(b.x), "y2": round(b.y)})
with open("data/output/opening_lines.json", "w") as f:
    json.dump(opening_lines, f)
print("Door/window lines saved:", len(opening_lines))

# keep-clear areas (parking, driveways): rectangles on a PARKING / GARAGE / CARPORT / NOCOL layer
keep_clear = []
for e in msp:
    if common.layer_kind(e.dxf.layer) == "keepclear":
        b = bbox.extents([e])
        if b.has_data and b.extmax.x - b.extmin.x > 500 and b.extmax.y - b.extmin.y > 500:
            keep_clear.append({"xmin": round(b.extmin.x), "ymin": round(b.extmin.y),
                               "xmax": round(b.extmax.x), "ymax": round(b.extmax.y)})
with open("data/output/keep_clear.json", "w") as f:
    json.dump(keep_clear, f)
print("Keep-clear areas:", len(keep_clear))

fig, ax = plt.subplots(figsize=(10, 10))
for x1, x2, y in horiz:
    ax.plot([x1, x2], [y, y], color="lightgrey")
for y1, y2, x in vert:
    ax.plot([x, x], [y1, y2], color="lightgrey")
for c in centrelines:
    ax.plot([c["x1"], c["x2"]], [c["y1"], c["y2"]], color="red", linewidth=2)
    ax.text((c["x1"] + c["x2"]) / 2, (c["y1"] + c["y2"]) / 2, c["thickness"], fontsize=6)
ax.set_aspect("equal")
ax.set_title("Wall centrelines (red) with thickness")
plt.savefig("data/output/walls_check.png", dpi=150)
plt.close()