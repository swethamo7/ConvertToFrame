import common
import json
from ezdxf import bbox
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

GAP = 300        # mm: stair lines closer than this belong to the same staircase
MIN_SIZE = 600   # mm: smaller groups are stray lines, not a staircase

doc = common.load_dxf()
msp = doc.modelspace()

def save(data):
    with open("data/output/stairs.json", "w") as f:
        json.dump(data, f, indent=2)

# 1. one box around each line on the stair layer
stair_parts = [e for e in msp if common.layer_kind(e.dxf.layer) == "stair"]
boxes = []
for e in stair_parts:
    b = bbox.extents([e])
    if b.has_data:
        boxes.append([b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y])
print("Stair pieces found:", len(boxes))

# 2. join boxes that touch or are close -> one box per staircase
def close(a, b):
    return a[0] - GAP <= b[2] and b[0] - GAP <= a[2] and a[1] - GAP <= b[3] and b[1] - GAP <= a[3]

joined = True
while joined:
    joined = False
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if close(boxes[i], boxes[j]):
                a, b = boxes[i], boxes[j]
                boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                del boxes[j]
                joined = True
                break
        if joined:
            break

# 3. keep real staircases, name them ST1, ST2, ... (left to right, bottom to top)
zones = []
for b in sorted(boxes, key=lambda b: (b[0], b[1])):
    sx, sy = b[2] - b[0], b[3] - b[1]
    if max(sx, sy) < MIN_SIZE:
        print(f"  ignored small group of stair lines ({round(sx)} x {round(sy)} mm)")
        continue
    zones.append({"name": f"ST{len(zones) + 1}",
                  "xmin": round(b[0]), "ymin": round(b[1]), "xmax": round(b[2]), "ymax": round(b[3]),
                  "size_x": round(sx), "size_y": round(sy)})

save({"none": not zones, "zones": zones})
if not zones:
    print("No stairs on this floor")
    raise SystemExit(0)
for z in zones:
    print(f"Stair {z['name']}: {z['size_x']} x {z['size_y']} mm at ({z['xmin']}, {z['ymin']})")

# 4. any wall junctions inside a staircase?
with open("data/output/nodes.json") as f:
    nodes = json.load(f)
with open("data/output/walls_joined.json") as f:
    walls = json.load(f)
for z in zones:
    inside = [n for n in nodes if z["xmin"] <= n["x"] <= z["xmax"] and z["ymin"] <= n["y"] <= z["ymax"]]
    print(f"Junctions inside {z['name']}:", inside if inside else "none")

# 5. picture
fig, ax = plt.subplots(figsize=(10, 10))
for w in walls:
    ax.plot([w["x1"], w["x2"]], [w["y1"], w["y2"]], color="black", linewidth=2)
for z in zones:
    ax.add_patch(Rectangle((z["xmin"], z["ymin"]), z["size_x"], z["size_y"], color="green", alpha=0.3))
    ax.text((z["xmin"] + z["xmax"]) / 2, (z["ymin"] + z["ymax"]) / 2, z["name"], ha="center", va="center")
ax.scatter([n["x"] for n in nodes], [n["y"] for n in nodes], color="grey", s=20, zorder=3)
ax.set_aspect("equal")
ax.set_title(f"Stairs: {len(zones)}")
plt.savefig("data/output/stairs_check.png", dpi=150)
plt.close()