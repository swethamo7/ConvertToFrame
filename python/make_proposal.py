import json
import matplotlib.pyplot as plt
import common
from shapely.geometry import box, Polygon
from shapely.geometry.polygon import orient

with open("settings.json") as f:
    S = json.load(f)
OV = S.get("overrides", {})
OUT = "data/output"

def load(name):
    with open(f"{OUT}/{name}") as f:
        return json.load(f)

grids = load("grids.json")
by_floor = load("columns_by_floor.json")["floors"]      # columns, floor by floor
level_data = load("levels.json")["levels"]               # beams and slabs, level by level

N = len(by_floor)
H = S["floor_height"]
WARN = S["warn_span"]

# ---------- 1. levels ----------
levels = [{"name": "Roof" if i == N else common.floor_name(i), "elevation": i * H} for i in range(N + 1)]


# ---------- 2. check override rules for typos ----------
known = {"columns": {c["id"] for f in by_floor for c in f["columns"]},
         "beams": {b["id"] for l in level_data for b in l["beams"]},
         "slabs": {s["id"] for l in level_data for s in l["slabs"]}}
level_names = {l["name"] for l in levels}   
for kind, rules in OV.items():
    for rule in rules:
        for i in rule.get("ids", []):
            if i not in known.get(kind, set()):
                print(f"WARNING: override for unknown {kind} id '{i}'")
        for ln in rule.get("levels", []):
            if ln not in level_names:
                print(f"WARNING: unknown level '{ln}' in {kind} overrides")

def apply_overrides(kind, plan_id, level_name, item):
    changed = False
    for rule in OV.get(kind, []):
        if "ids" in rule and plan_id not in rule["ids"]:
            continue
        if "levels" in rule and level_name not in rule["levels"]:
            continue
        for key in ("width", "depth", "thickness"):
            if key in rule:
                item[key] = rule[key]
                changed = True
    item["overridden"] = changed

# red = a real problem in the model; anything else is yellow = "engineer to check"
SERIOUS = ("touches an opening", "cuts into stair", "nothing below", "increase thickness", "stair opening reaches", "needs support")
def review_only(flags):
    """True if every flag is an 'engineer to check' item (yellow), none is a real problem (red)."""
    return bool(flags) and not any(any(word in f for word in SERIOUS) for f in flags)

# ---------- 3. columns: each floor's own columns ----------
stairs_of = [load(f"floor_{i}/stairs.json") for i in range(N)]

def stair_overlap(c, st):
    hx, hy = (c["depth"] / 2, c["width"] / 2) if c["rotation"] == 0 else (c["width"] / 2, c["depth"] / 2)
    ox = min(c["x"] + hx, st["xmax"]) - max(c["x"] - hx, st["xmin"])
    oy = min(c["y"] + hy, st["ymax"]) - max(c["y"] - hy, st["ymin"])
    return round(min(ox, oy)) if ox > 0 and oy > 0 else 0

out_cols = []
for i, fl in enumerate(by_floor):
    for c in fl["columns"]:
        d = {"id": f"{c['id']}_S{i + 1}", "plan_id": c["id"], "grid": c["grid"],
             "x": c["x"], "y": c["y"], "rotation": c["rotation"],
             "width": c["width"], "depth": c["depth"],
             "base_level": levels[i]["name"], "top_level": levels[i + 1]["name"],
             "status": "Proposed"}
        apply_overrides("columns", c["id"], levels[i]["name"], d)
        flags = []
        if c["status"] in ("moved", "added", "clash", "free-standing"):
            flags.append(c["note"])
        for st in ([] if stairs_of[i].get("none") else stairs_of[i]["zones"]):
            ov = stair_overlap(d, st)
            if ov > 0:
                flags.append(f"cuts into stair {st['name']} by {ov} mm")
        d["flags"] = flags
        d["review"] = review_only(flags)
        out_cols.append(d)
  

# ---------- slab shape: the panel minus its stair openings ----------
def ring_points(ring):
    return [[round(x), round(y)] for x, y in list(ring.coords)[:-1]]

def slab_pieces(s):
    """Cut the stair openings out of the slab panel -> list of (outline, holes)."""
    shape = box(s["xmin"], s["ymin"], s["xmax"], s["ymax"])
    for o in s.get("stair_openings", []):
        shape = shape.difference(box(o["xmin"], o["ymin"], o["xmax"], o["ymax"]))
    parts = [g for g in getattr(shape, "geoms", [shape]) if isinstance(g, Polygon)]
    out = []
    for p in parts:
        if p.is_empty or p.area < 100000:            # ignore slivers smaller than 0.1 m2
            continue
        p = orient(p, sign=1.0)                      # outline anticlockwise, holes clockwise
        holes = [ring_points(h)[::-1] for h in p.interiors]   # holes anticlockwise, as before (Revit flips them)
        out.append((ring_points(p.exterior), holes))
    return out

# ---------- 4. beams and slabs: each level's own ----------
out_beams, out_slabs = [], []
for lv in level_data:
    k = lv["index"]
    name = levels[k]["name"]

    for b in lv["beams"]:
        d = {"id": f"{b['id']}_L{k}", "plan_id": b["id"], "grid": b["grid"],
             "x1": b["x1"], "y1": b["y1"], "x2": b["x2"], "y2": b["y2"],
             "width": b["width"], "depth": b["depth"],
             "level": name, "status": "Proposed"}
        if k == 0:
            d["plinth"] = True
        apply_overrides("beams", b["id"], name, d)
        flags = []
        if b["length"] > WARN:
            flags.append(f"span {b['length']} mm, check beam depth")
        if b["kind"] == "open floor":
            flags.append("less than half of this beam has wall below")
        if b["kind"] == "secondary":
            flags.append("secondary beam - carries a wall above and rests on other beams, check by calculation")           
        d["flags"] = flags
        d["review"] = review_only(flags)
        out_beams.append(d)

    for s in lv["slabs"]:
        pieces = slab_pieces(s)
        for n_piece, (boundary, openings) in enumerate(pieces):
            suffix = "" if len(pieces) == 1 else "abcdefghij"[n_piece]     # S1a, S1b ... if the stair splits it
            d = {"id": f"{s['id']}{suffix}_L{k}", "plan_id": s["id"], "name": s["name"],
                 "boundary": boundary, "thickness": s["thickness"], "type": s["type"],
                 "level": name, "openings": openings, "status": "Proposed"}
            apply_overrides("slabs", s["id"], name, d)
            flags = []
            if s.get("on_grade"):
                d["on_grade"] = True
            else:
                if s["short_span"] > 3500:
                    flags.append(f"short span {s['short_span']} mm > 3500, check thickness by calculation")
                elif s["short_span"] / d["thickness"] > 32:
                    flags.append("span/thickness > 32, increase thickness")
                if s.get("terrace"):
                    flags.append("open terrace (no floor above) - check waterproofing and parapet")
                if s.get("overhang"):
                    flags.append("overhang (nothing below it) - check the supports")
                if s.get("open_corner"):
                    flags.append("corner with no beam or column under its outer edges - needs support")
                elif s.get("open_edges"):
                    flags.append(f"outer edge with no beam under it ({', '.join(s['open_edges'])}) - check support")
                if s.get("wall_above"):
                    flags.append("a wall above stands on this slab with no beam under it - engineer to check")
                if len(boundary) > 4:
                    flags.append("stair opening reaches the slab edge - the edge at the stair needs a beam or landing")
            d["flags"] = flags
            d["review"] = review_only(flags)
            out_slabs.append(d)

# ---------- 5. save ----------
proposal = {"project": common.PROJECT, "units": "mm", "settings": S,
            "levels": levels, "grids": grids,
            "columns": out_cols, "beams": out_beams, "slabs": out_slabs}
with open(f"{OUT}/proposal.json", "w") as f:
    json.dump(proposal, f, indent=2)

# ---------- 6. report ----------
flagged = lambda items: sum(1 for e in items if e["flags"])
custom = lambda items: sum(1 for e in items if e["overridden"])
print("Levels:", ", ".join(f"{l['name']} ({l['elevation']})" for l in levels))
for l in levels:
    nc = sum(1 for c in out_cols if c["base_level"] == l["name"])
    nb = sum(1 for b in out_beams if b["level"] == l["name"])
    ns = sum(1 for s in out_slabs if s["level"] == l["name"])
    print(f"  {l['name']:14} columns starting here: {nc:3}   beams: {nb:3}   slabs: {ns:3}")
print(f"Columns: {len(out_cols)}  ({flagged(out_cols)} flagged, {custom(out_cols)} custom size)")
print(f"Beams:   {len(out_beams)}  ({flagged(out_beams)} flagged, {custom(out_beams)} custom size)")
print(f"Slabs:   {len(out_slabs)}  ({flagged(out_slabs)} flagged, {custom(out_slabs)} custom size, "
      f"{sum(1 for s in out_slabs if s['openings'])} with stair opening)")
print(f"Saved: {OUT}/proposal.json")

# ---------- 7. 3D preview ----------
elev = {l["name"]: l["elevation"] for l in levels}
fig = plt.figure(figsize=(10, 8))
ax = fig.add_subplot(projection="3d")
for c in out_cols:
    ax.plot([c["x"], c["x"]], [c["y"], c["y"]], [elev[c["base_level"]], elev[c["top_level"]]],
            color="red" if c["flags"] else "black", linewidth=2)
for b in out_beams:
    z = elev[b["level"]]
    ax.plot([b["x1"], b["x2"]], [b["y1"], b["y2"]], [z, z],
            color="red" if b["flags"] else "navy", linewidth=1.5)
xs = [c["x"] for c in out_cols]
ys = [c["y"] for c in out_cols]
ax.set_box_aspect((max(xs) - min(xs), max(ys) - min(ys), N * H))
ax.set_title("3D preview (red = flagged for engineer)")
plt.savefig(f"{OUT}/proposal_3d.png", dpi=150)
plt.close(fig)