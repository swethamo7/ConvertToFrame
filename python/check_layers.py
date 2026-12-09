import common
import ezdxf
from collections import Counter, defaultdict

doc = common.load_dxf()
msp = doc.modelspace()

print("Units:", doc.header.get("$INSUNITS"), "(4 = mm)")

counts = defaultdict(Counter)
for e in msp:
    counts[e.dxf.layer][e.dxftype()] += 1

for layer in sorted(counts):
    print(f"{layer:20} -> {str(common.layer_kind(layer)):7} {dict(counts[layer])}")
print()
print("Slanted wall lines:")
for e in msp.query("LINE"):
    if common.layer_kind(e.dxf.layer) != "wall":
        continue
    s, t = e.dxf.start, e.dxf.end
    if abs(s.x - t.x) > 1 and abs(s.y - t.y) > 1:
        print(f"  from ({s.x:.1f}, {s.y:.1f}) to ({t.x:.1f}, {t.y:.1f})")