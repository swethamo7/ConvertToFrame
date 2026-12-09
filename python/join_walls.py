import json
from collections import Counter
import matplotlib.pyplot as plt

SNAP_TOL = 50      # mm: lines closer than this are the same line
MERGE_GAP = 300    # mm: pieces of one wall closer than this are joined
EXT = 200          # mm: how far a wall may be stretched to meet another
STANDARD_T = [100, 115, 150, 200, 230, 300]    # standard wall thicknesses

with open("data/output/walls.json") as f:
    walls = json.load(f)

# Split into horizontal (H) and vertical (V)
H, V = [], []
for w in walls:
    if w["y1"] == w["y2"]:
        H.append({"pos": w["y1"], "a": min(w["x1"], w["x2"]), "b": max(w["x1"], w["x2"]), "t": w["thickness"]})
    else:
        V.append({"pos": w["x1"], "a": min(w["y1"], w["y2"]), "b": max(w["y1"], w["y2"]), "t": w["thickness"]})

# 1. Snap nearly-equal positions to one value
def snap(segs):
    values = sorted(set(s["pos"] for s in segs))
    groups, cur = [], [values[0]]
    for v in values[1:]:
        if v - cur[-1] <= SNAP_TOL:
            cur.append(v)
        else:
            groups.append(cur)
            cur = [v]
    groups.append(cur)
    mapping = {}
    for g in groups:
        avg = round(sum(g) / len(g))
        for v in g:
            mapping[v] = avg
    for s in segs:
        s["pos"] = mapping[s["pos"]]

snap(H)
snap(V)

# 2. Merge pieces lying on the same line
def merge(segs):
    out = []
    for s in sorted(segs, key=lambda s: (s["pos"], s["a"])):
        last = out[-1] if out else None
        if last and last["pos"] == s["pos"] and s["a"] - last["b"] <= MERGE_GAP:
            last["b"] = max(last["b"], s["b"])
            last["t"] = max(last["t"], s["t"])
        else:
            out.append(dict(s))
    return out

H = merge(H)
V = merge(V)

# 3. Standardise thickness
for s in H + V:
    s["t"] = min(STANDARD_T, key=lambda st: abs(st - s["t"]))

# 4. Find junctions and stretch walls to meet
nodes = []
for h in H:
    for v in V:
        px, py = v["pos"], h["pos"]
        if h["a"] - EXT <= px <= h["b"] + EXT and v["a"] - EXT <= py <= v["b"] + EXT:
            h_end = abs(px - h["a"]) <= EXT or abs(px - h["b"]) <= EXT
            v_end = abs(py - v["a"]) <= EXT or abs(py - v["b"]) <= EXT
            if h_end and v_end:
                typ = "L"
            elif h_end or v_end:
                typ = "T"
            else:
                typ = "X"
            nodes.append({"x": px, "y": py, "type": typ})
            if abs(px - h["a"]) <= EXT:
                h["a"] = px
            elif abs(px - h["b"]) <= EXT:
                h["b"] = px
            if abs(py - v["a"]) <= EXT:
                v["a"] = py
            elif abs(py - v["b"]) <= EXT:
                v["b"] = py

# Free wall ends (not at any junction)
def is_node(x, y):
    return any(n["x"] == x and n["y"] == y for n in nodes)

for h in H:
    for x in (h["a"], h["b"]):
        if not is_node(x, h["pos"]):
            nodes.append({"x": x, "y": h["pos"], "type": "end"})
for v in V:
    for y in (v["a"], v["b"]):
        if not is_node(v["pos"], y):
            nodes.append({"x": v["pos"], "y": y, "type": "end"})

# Save
joined = []
for h in H:
    joined.append({"x1": h["a"], "y1": h["pos"], "x2": h["b"], "y2": h["pos"], "thickness": h["t"]})
for v in V:
    joined.append({"x1": v["pos"], "y1": v["a"], "x2": v["pos"], "y2": v["b"], "thickness": v["t"]})

with open("data/output/walls_joined.json", "w") as f:
    json.dump(joined, f, indent=2)
with open("data/output/nodes.json", "w") as f:
    json.dump(nodes, f, indent=2)

print("Walls after joining:", len(joined))
print("Thicknesses:", dict(Counter(w["thickness"] for w in joined)))
print("Junctions:", dict(Counter(n["type"] for n in nodes)))

# Picture
style = {"L": ("red", "s"), "T": ("orange", "^"), "X": ("purple", "D"), "end": ("green", "o")}
fig, ax = plt.subplots(figsize=(10, 10))
for w in joined:
    ax.plot([w["x1"], w["x2"]], [w["y1"], w["y2"]], color="black", linewidth=2)
for typ, (c, m) in style.items():
    pts = [n for n in nodes if n["type"] == typ]
    if pts:
        ax.scatter([n["x"] for n in pts], [n["y"] for n in pts], color=c, marker=m, s=60, label=typ, zorder=3)
ax.legend()
ax.set_aspect("equal")
ax.set_title("Joined walls and junctions")
plt.savefig("data/output/junctions_check.png", dpi=150)
plt.close()