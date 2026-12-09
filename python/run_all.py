import glob
import json
import os
import re
import shutil
import subprocess
import sys

def problem(message):
    print("PROBLEM: " + message, flush=True)
    sys.exit(1)

# ---------- settings ----------
try:
    with open("settings.json") as f:
        S = json.load(f)
except json.JSONDecodeError as e:
    problem(f"settings.json has a typing mistake on line {e.lineno} (often a missing or extra comma). Fix it and run again.")
n_floors = len(S.get("floors") or [None])

# ---------- start clean: remove folders left over from earlier runs with more floors ----------
for old in glob.glob("data/output/floor_*") + glob.glob("data/output/level_*"):
    kind, num = os.path.basename(old).rsplit("_", 1)
    if not (os.path.isdir(old) and num.isdigit()):
        continue
    too_high = int(num) >= n_floors if kind == "floor" else int(num) > n_floors   # levels: 0 (plinth) .. n (roof)
    if too_high:
        shutil.rmtree(old, ignore_errors=True)
        print(f"Removed old folder {old}")

FLOOR_STEPS = ["find_walls.py", "find_openings.py", "join_walls.py", "find_stairs.py"]
FLOOR_FILES = ["walls.json", "openings.json", "walls_joined.json", "nodes.json", "stairs.json",
               "walls_check.png", "keep_clear.json", "openings_check.png", "opening_lines.json", "junctions_check.png", "stairs_check.png"]

OUT = os.path.join("data", "output")
env_base = dict(os.environ, MPLBACKEND="Agg")   # save pictures, no pop-up windows

def explain_crash(step, err):
    """Turn a Python error into one sentence the user can act on."""
    last = err.strip().splitlines()[-1] if err.strip() else "no details"
    m = re.search(r"'([^']+)'", last)
    file = m.group(1) if m else ""
    if "PermissionError" in last or "Errno 13" in last or "Errno 22" in last:
        return f"A file is open in another program ({file}). Close it (picture viewer, Excel, VS Code...) and run again."
    if "FileNotFoundError" in last:
        return f"{step} could not find {file}. Run analysis again from the start."
    if "JSONDecodeError" in last:
        return f"A data file read by {step} is damaged. Run analysis again from the start."
    if "MemoryError" in last:
        return "The drawing is too big to process. Remove furniture, hatching and blocks you don't need, then try again."
    return f"{step} stopped unexpectedly ({last}). Click 'Full log' for the details."

def run(step, env):
    print(f"\n===== {step} =====", flush=True)
    r = subprocess.run([sys.executable, os.path.join("python", step)], env=env,
                       stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    if r.stderr:
        print(r.stderr, end="", flush=True)          # keep the technical details for the Full log
    if r.returncode == 0:
        return True
    if r.returncode != 2:                            # 2 = the script already printed a PROBLEM line
        print("PROBLEM: " + explain_crash(step, r.stderr), flush=True)
    print(f"\nSTOPPED: there was an error in {step}")
    return False

def floor_env(i):
    return dict(env_base, FPB_FLOOR=str(i))

ok = True

# 1. read every floor's drawing into its own folder
for i in range(n_floors):
    print(f"\n########## FLOOR {i} ##########", flush=True)
    for step in FLOOR_STEPS:
        ok = run(step, floor_env(i))
        if not ok:
            break
    if not ok:
        break
    folder = os.path.join(OUT, f"floor_{i}")
    os.makedirs(folder, exist_ok=True)
    for name in FLOOR_FILES:
        if os.path.exists(os.path.join(OUT, name)):
            shutil.copy(os.path.join(OUT, name), folder)

# 2. ground floor files back in the main folder
if ok:
    for name in FLOOR_FILES:
        src = os.path.join(OUT, "floor_0", name)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(OUT, name))

# 3. one grid for the whole building
if ok:
    ok = run("make_grids.py", env_base)

# 4. columns on each floor, then the continuity check
if ok:
    for i in range(n_floors):
        ok = run("place_columns.py", floor_env(i))
        if not ok:
            break
if ok:
    ok = run("columns_continuity.py", env_base)

# 5. beams, slabs and the proposal
for step in ["beams_slabs.py", "make_proposal.py"]:
    if ok:
        ok = run(step, env_base)

if ok:
    print("\nAll steps finished. Check the pictures in data/output.")