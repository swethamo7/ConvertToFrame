import json
import os
import re
from fnmatch import fnmatch
import ezdxf
from ezdxf.math import Matrix44
from ezdxf import bbox

with open("settings.json") as f:
    SETTINGS = json.load(f)

# which floor this run is for (run_all.py sets it): 0 = Ground, 1 = First, ...
FLOOR = int(os.environ.get("FPB_FLOOR", "0"))

# one drawing per floor; older settings with a single input_dxf still work
FLOORS = SETTINGS.get("floors") or [{"dxf": SETTINGS.get("input_dxf", "data/input/test_plan_01.dxf"),
                                     "units": SETTINGS.get("dxf_units", "auto")}]
_this = FLOORS[min(FLOOR, len(FLOORS) - 1)]
DXF = _this["dxf"]
UNITS = _this.get("units", "auto")
PROJECT = FLOORS[0]["dxf"].replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]

USED_UNITS = None   # filled in by load_dxf, used in messages

def problem(message):
    """Stop with a plain-English message that the window shows to the user."""
    print("PROBLEM: " + message, flush=True)
    raise SystemExit(2)

def read_dxf(path, what):
    """Open a drawing, or stop with a clear message if it can't be opened."""
    try:
        return ezdxf.readfile(path)
    except IOError:
        problem(f"Can't find or open the drawing for the {what}: {path}. Choose it again with Browse.")
    except ezdxf.DXFStructureError:
        problem(f"{os.path.basename(path)} is not a valid DXF drawing. In AutoCAD use Save As and pick a DXF file type.")
    except Exception as e:
        problem(f"{os.path.basename(path)} could not be read ({e}). Is it a DXF drawing?")

FLOOR_NAMES = ["Ground Floor", "First Floor", "Second Floor", "Third Floor", "Fourth Floor"]

def floor_name(i):
    return FLOOR_NAMES[i] if i < len(FLOOR_NAMES) else f"Floor {i}"

# ---------- which layers are walls / doors / windows / stairs ----------
# 1. optional manual patterns in settings.json ("layers") always win
LAYERS = SETTINGS.get("layers", {})

# 2. otherwise we recognise common words in the layer name
IGNORE = {"DIM", "DIMS", "DIMENSION", "DIMENSIONS", "CL", "CEN", "CENTER", "CENTRE", "CENTERLINE", "CENTRELINE",
          "TEXT", "TXT", "ANNO", "ANNOT", "NOTE", "NOTES", "TAG", "IDEN", "HATCH", "PATT", "PATTERN",
          "FURN", "FURNITURE", "GRID", "AXIS", "TITLE", "DEFPOINTS", "SYMB", "SYMBOL", "ELEC", "PLUMB", "HIDDEN"}
KEYWORDS = [
    ("keepclear", ("PARK", "GARAG", "CARPORT", "NOCOL", "KEEPCLEAR"), set(),          None),   # (kind, a word may START with, exact short codes, code pattern like D1 / W2)
    ("stair",  ("STAIR", "STEP"),                                    {"STRS"},                      None),
    ("door",   ("DOOR",),                                            {"DR", "DRS", "MD"},           r"D\d+"),
    ("window", ("WINDOW", "WIND", "GLAZ", "VENT"),                   {"WIN", "WDW", "WND", "WNDW"},  r"W\d+"),
    ("wall",   ("WALL", "BRICK", "MASON", "BLOCKWORK", "PARTITION"), {"WAL"},                       None),
]

def words(layer):
    """'A-Wall_Ext' -> ['A', 'WALL', 'EXT'];  'ExtWall' -> ['EXT', 'WALL']"""
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", layer)
    return [w for w in re.split(r"[^A-Za-z0-9]+", name.upper()) if w]

def guess_kind(layer):
    ws = words(layer)
    if any(w in IGNORE or w.startswith("DIM") for w in ws):
        return None                                   # dimensions, centre lines, text, hatching...
    for kind, starts, codes, pattern in KEYWORDS:
        for w in ws:
            if w.startswith(starts) or w in codes or (pattern and re.fullmatch(pattern, w)):
                return kind
    return None

_kinds = {}
def layer_kind(layer):
    if layer not in _kinds:
        name = layer.upper()
        kind = next((k for k, pats in LAYERS.items() if any(fnmatch(name, p.upper()) for p in pats)), None)
        _kinds[layer] = kind or guess_kind(layer)
    return _kinds[layer]

def layer_report(doc):
    """Print which layers were recognised as what (shown in the Full log)."""
    names = sorted({e.dxf.layer for e in doc.modelspace()})
    groups = {"wall": [], "door": [], "window": [], "stair": [], "keepclear": [], None: []}
    for n in names:
        groups[layer_kind(n)].append(n)
    print("Layers recognised:")
    for k in ("wall", "door", "window", "stair", "keepclear"):
        print(f"  {k + 's':8}: {', '.join(groups[k]) or 'none found'}")
    print(f"  ignored : {', '.join(groups[None]) or '-'}")
    if not groups["wall"]:
        print("WARNING: no wall layer recognised. Put the word WALL in the wall layer's name, "
              "or add it under \"layers\" in settings.json.")

# AutoCAD unit codes, and how many mm are in one drawing unit
UNIT_CODES = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
TO_MM = {"mm": 1, "cm": 10, "m": 1000, "in": 25.4, "ft": 304.8}

def ground_shift():
    """How far to move every floor so the Ground Floor is centred on (0, 0). Same for all floors."""
    if not SETTINGS.get("centre_model", True):
        return 0, 0
    g = FLOORS[0]
    doc = read_dxf(g["dxf"], floor_name(0))
    units = g.get("units", "auto")
    if units == "auto":
        units = UNIT_CODES.get(doc.header.get("$INSUNITS", 0), "mm")
    walls = [e for e in doc.modelspace() if layer_kind(e.dxf.layer) == "wall"]
    if not walls:
        return 0, 0        # find_walls will explain the problem
    box = bbox.extents(walls)
    f = TO_MM[units]
    cx, cy = box.center.x * f, box.center.y * f
    return round(cx / 1000) * 1000, round(cy / 1000) * 1000

def load_dxf():
    """Open this floor's drawing and convert everything to millimetres."""
    global USED_UNITS
    doc = read_dxf(DXF, floor_name(FLOOR))
    units = UNITS
    if units == "auto":
        code = doc.header.get("$INSUNITS", 0)
        units = UNIT_CODES.get(code, "mm")
        if code not in UNIT_CODES:
            print(f"WARNING: the drawing does not say its units (code {code}) - assuming mm. "
                  f"If that is wrong, pick the units in the window.")
    factor = TO_MM[units]
    USED_UNITS = units
    sx, sy = ground_shift()
    m = Matrix44.chain(Matrix44.scale(factor, factor, factor),   # 1. convert to mm
                       Matrix44.translate(-sx, -sy, 0))          # 2. move to the centre
    for e in doc.modelspace():
        try:
            e.transform(m)
        except Exception:
            pass   # things we don't use (like dimensions) may not move - that's fine
    print(f"{floor_name(FLOOR)}: {DXF} ({units}, x{factor} to get mm, moved by -{sx}, -{sy})")
    return doc