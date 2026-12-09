import common
import ezdxf
import matplotlib.pyplot as plt

doc = common.load_dxf()
msp = doc.modelspace()

category = common.layer_kind

colours = {"wall": "black", "door": "red", "window": "blue", "stair": "green"}

fig, ax = plt.subplots(figsize=(10, 10))

for e in msp:
    cat = category(e.dxf.layer)
    if cat is None:
        continue
    c = colours[cat]
    t = e.dxftype()
    if t == "LINE":
        ax.plot([e.dxf.start.x, e.dxf.end.x], [e.dxf.start.y, e.dxf.end.y], color=c, linewidth=1)
    elif t == "LWPOLYLINE":
        pts = list(e.get_points("xy"))
        if e.closed:
            pts.append(pts[0])
        xs, ys = zip(*pts)
        ax.plot(xs, ys, color=c, linewidth=1)
    elif t == "ARC":
        pts = list(e.flattening(5))
        ax.plot([p.x for p in pts], [p.y for p in pts], color=c, linewidth=1)

ax.set_aspect("equal")
ax.set_title("What Python sees")
plt.savefig("data/output/plan_check.png", dpi=150)
plt.show()