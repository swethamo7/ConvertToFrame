import common
import json
import ezdxf
from ezdxf import bbox
import matplotlib.pyplot as plt

JOIN_TOL = 20   # mm: door pieces closer than this belong to one door

doc = common.load_dxf()
msp = doc.modelspace()

with open("data/output/walls.json") as f:
    walls = json.load(f)

def kind(layer):
    k = common.layer_kind(layer)
    return k if k in ("door", "window") else None

# 1. Box around every door/window piece
groups = []
for e in msp:
    k = kind(e.dxf.layer)
    if k is None or e.dxftype() not in ("LINE", "ARC", "LWPOLYLINE"):
        continue
    b = bbox.extents([e])
    groups.append({"kind": k, "layer": e.dxf.layer,
                   "box": [b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y]})

# 2. Join touching pieces into one opening
def touching(a, b):
    return (a[0] <= b[2] + JOIN_TOL and b[0] <= a[2] + JOIN_TOL and
            a[1] <= b[3] + JOIN_TOL and b[1] <= a[3] + JOIN_TOL)

changed = True
while changed:
    changed = False
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            a, b = groups[i], groups[j]
            if a["kind"] == b["kind"] and touching(a["box"], b["box"]):
                a["box"] = [min(a["box"][0], b["box"][0]), min(a["box"][1], b["box"][1]),
                            max(a["box"][2], b["box"][2]), max(a["box"][3], b["box"][3])]
                groups.pop(j)
                changed = True
                break
        if changed:
            break

# 3. Find the wall each opening sits in
def host_wall(box):
    xmin, ymin, xmax, ymax = box
    best, best_score = None, None
    for w in walls:
        if w["y1"] == w["y2"]:
            Y = w["y1"]
            a1, a2 = sorted([w["x1"], w["x2"]])
            perp = max(0, ymin - Y, Y - ymax)
            along = max(0, a1 - xmax, xmin - a2)
        else:
            X = w["x1"]
            a1, a2 = sorted([w["y1"], w["y2"]])
            perp = max(0, xmin - X, X - xmax)
            along = max(0, a1 - ymax, ymin - a2)
        score = perp + along
        if best_score is None or score < best_score:
            best, best_score = w, score
    return best, best_score

# 4. Build the opening list
openings = []
for g in groups:
    w, score = host_wall(g["box"])
    xmin, ymin, xmax, ymax = g["box"]
    if w["y1"] == w["y2"]:
        seg = [round(xmin), w["y1"], round(xmax), w["y1"]]
    else:
        seg = [w["x1"], round(ymin), w["x1"], round(ymax)]
    width = max(abs(seg[2] - seg[0]), abs(seg[3] - seg[1]))
    openings.append({"type": g["kind"], "layer": g["layer"],
                     "x1": seg[0], "y1": seg[1], "x2": seg[2], "y2": seg[3],
                     "width": width, "wall_thickness": w["thickness"],
                     "distance_to_wall": round(score)})

# 5. Report and save
doors = [o for o in openings if o["type"] == "door"]
windows = [o for o in openings if o["type"] == "window"]
print("Doors found:", len(doors))
print("Windows found:", len(windows))
for o in openings:
    flag = "  <-- CHECK" if o["distance_to_wall"] > 300 else ""
    print(f'{o["type"]:7} {o["layer"]:18} width {o["width"]:5} mm   wall {o["wall_thickness"]}{flag}')

with open("data/output/openings.json", "w") as f:
    json.dump(openings, f, indent=2)

fig, ax = plt.subplots(figsize=(10, 10))
for w in walls:
    ax.plot([w["x1"], w["x2"]], [w["y1"], w["y2"]], color="lightgrey", linewidth=2)
for o in openings:
    c = "red" if o["type"] == "door" else "blue"
    ax.plot([o["x1"], o["x2"]], [o["y1"], o["y2"]], color=c, linewidth=4)
    ax.text((o["x1"] + o["x2"]) / 2, (o["y1"] + o["y2"]) / 2, o["width"], fontsize=6)
ax.set_aspect("equal")
ax.set_title("Openings on wall centrelines (red = door, blue = window)")
plt.savefig("data/output/openings_check.png", dpi=150)
plt.close()