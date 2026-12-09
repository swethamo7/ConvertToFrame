<div align="center">

# Convert to Frame

### From architectural floor plan to a reviewable RC structural frame in Revit.

**DXF in → grids, columns, beams and slabs proposed → built in Revit 2027 → reviewed by the engineer, member by member.**

![Revit 2027](https://img.shields.io/badge/Revit-2027-1f6feb) ![C# / .NET 10](https://img.shields.io/badge/C%23-.NET%2010-512BD4) ![Python](https://img.shields.io/badge/Python-3-3776AB) ![Status](https://img.shields.io/badge/status-v1.0-2ea043)

![Convert to Frame model in Revit](docs/images/model_3d.png)

</div>

---

## The problem

Every structural BIM model of a building starts the same way. Someone opens the architect's floor plans and redraws the structure by hand: grid lines, then a column at every wall corner and junction, then beams between them, then slab panels, floor by floor, checking door and window positions and the staircase as they go.

It is slow and repetitive, and mistakes are easy to make. On a typical residential project, this first pass can take a modeller **hours**, and very little of it needs engineering judgement.

## The solution

**Convert to Frame** does that first pass automatically, and then hands control back to the engineer.

It reads the architect's DXF drawings, works out the walls, openings and stairs on every floor, proposes a complete reinforced-concrete moment frame, and builds it as native Revit elements. Everything it is unsure about is **colour-coded and explained**, so the engineer's time goes into decisions, not drafting.

> The tool proposes. The engineer decides.

---

## How it works

```mermaid
flowchart LR
    A[Architectural DXF<br/>one per floor] --> B[Wall & opening<br/>detection]
    B --> C[Structural grid]
    C --> D[Columns<br/>+ floor-to-floor continuity]
    D --> E[Beams & slabs<br/>per level]
    E --> F[Checks &<br/>proposal]
    F --> G[Native Revit model<br/>levels · grids · columns<br/>beams · slabs]
    G --> H[Engineer review<br/>Approve · Reject · Explain<br/>Re-check · Report]
```

| Stage | What happens |
|---|---|
| **1. Read the drawings** | Wall centrelines from parallel line pairs (lines *or* polylines), wall junctions, doors, windows and staircases. Layers are recognised by name. Units are mm, cm, m, in or ft. |
| **2. Structural grid** | One grid for the whole building, from the load-bearing walls of every floor. Partitions are ignored and near-duplicate lines merged. |
| **3. Columns** | A column at every wall junction on the grid, slid along the wall to clear doors and windows. Columns are added to break long spans, and removed where two end up too close (corners and outer-edge columns are kept). |
| **4. Continuity** | Columns are checked floor by floor. They are carried down under overhangs, added under upper columns that stand on walls, continued up at floor edges, and kept out of parking areas. |
| **5. Beams & slabs** | Beams under walls and across open floor, secondary beams under upper-floor walls, and plinth and tie beams. Slab panels per level are cut around staircases and classified one-way or two-way. Terraces and overhangs are detected. |
| **6. Revit** | Levels, grids, sized column and beam types, and floor types are created automatically. Every member is tagged so the review tools can track it. |

![Plan preview](docs/images/plan_preview.png)

---

## Every size is editable

Default sizes for columns, beams, slabs, plinth beams and the ground slab are set in one window. The **Edit sizes** plan view then lets the engineer change any **individual** member, on one floor or on all floors at once. Nothing is fixed. Changed sizes will be shown in purple.

![Edit sizes](docs/images/edit_sizes.png)

---

## Built for review, not just generation

Automation that can't be checked is a liability. Convert to Frame is designed around the engineer's review.

| | |
|---|---|
| 🔴 **Red** | A real problem: a column touching an opening or cutting into a stair, a slab with nothing below it, a corner with no support |
| 🟡 **Yellow** | Engineer to check: long spans, large slab panels, moved or added columns, secondary beams, terraces |
| 🟣 **Purple** | Approved earlier, but something has changed since |
| 🟢 **Green** | Approved by the engineer |

- **Explain:** select any member and see exactly why it was flagged. For example: *"moved 492 mm along wall to clear window"*.
- **Re-check:** after the engineer edits the model, it finds new problems: moved columns, clashes with openings or stairs, and beams that lost their support.
- **Approve / Reject:** decisions survive re-runs. Rebuilding never overwrites the engineer's approved or rejected members.
- **On/Off Shade:** status colours on or off across every view.
- **Report:** column, beam and slab schedules, plus a modelling summary with concrete volumes and all open issues.
- **Explain** shows the reasons behind any selected member:

![Explain window](docs/images/explain.png)

---

## How to use it


**1. Preparing the floor plan**: All drawn at the **same position** (the same origin), so the floors line up.

**Walls** are two parallel lines (or polylines), 60–300 mm apart, drawn horizontal or vertical.

**Layers are recognised by name.** You don't need exact names. Prefixes and suffixes like `A-WALL` or `WALL_EXT` work too.

| Put this on a layer named... | Examples | 
|---|---|
| **Walls** | `WALL`,`walls`, `BRICK`, `MASONRY`, `BLOCKWORK`, `PARTITION`, `WAL`… | 
| **Doors** | `DOOR`, `DR`, `DRS`, `D1`, `D2`, `doors`… | 
| **Windows** | `WINDOW`, `wdw`, `GLAZING`, `VENT`, `WIN`, `WDW`, `W1`, `W2`… | 
| **Stairs** | `STAIR`, `STEPS`, `STRS`, `stairs`… | 
| **Centerline** | `centre`, `center`, `CL`, `cl`… | 
| **Keep clear** (optional) | `PARKING`, `GARAGE`, `CARPORT`, `NOCOL`, `KEEPCLEAR`… | 


**Ignored automatically:** dimensions, centre lines, text, hatching, grids and `DEFPOINTS`.

**Units:** read from the drawing, or pick mm, cm, m, in or ft for each floor in the Convert window.

If something isn't picked up, open **Full log** after Run analysis. The first lines show which layer was read as what.

**2. Open the Convert to Frame tab in Revit.** Everything is in one place: build the model, review it, and get the report.

![Convert to Frame ribbon](docs/images/ribbon.png)

**3. Click Convert, pick one DXF per floor, and set the sizes.** Click **Run analysis** to see the proposal as plan pictures, then **Build in Revit**.

![Convert window](docs/images/window.png)

**4. Review the model.** Approve, reject or ask why, member by member.

---

## Tech stack

| Layer | Technology |
|---|---|
| Geometry engine | **Python** · ezdxf · Shapely · matplotlib · Pillow |
| Revit add-in | **C# / .NET 10** · Revit 2027 API · Windows Forms |
| Data exchange | JSON proposal file (Python decides, C# builds) |
| Distribution | One-click installer (`install.bat`), its own Revit ribbon tab with custom icons |
| Development | Engineering logic by me, coded with Claude |

---

## Get it

### Option 1: Download and install (for Revit users)
1. Go to **[Releases](../../releases)** and download **`ConvertToFrame_v1.zip`**.
2. Unzip it, **close Revit**, and double-click **`install.bat`**.
3. Open Revit 2027 → **Convert to Frame** tab → **Convert**. The sample drawings are already selected, so click **Run analysis → Build in Revit**.

You need **Revit 2027** and **Python 3** (tick *"Add python.exe to PATH"* when installing Python). Load any structural members (Insert → Load Autodesk Family) if Revit asks. To remove it, run `uninstall.bat` in the install folder.

### Option 2: Run it from the source code (for developers)
You also need **Visual Studio 2022 or newer** with the **.NET desktop development** workload (.NET 10), and **Git**.

1. Download the code: `git clone https://github.com/swethamo7/ConvertToFrame.git C:\ConvertToFrame`, or **Code → Download ZIP** and unzip it to `C:\ConvertToFrame`.
2. Set up Python. In a terminal, inside `C:\ConvertToFrame`:
   ```
   py -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. Open `revit_addin\ConvertToFrameAddIn\ConvertToFrameAddIn.slnx` in Visual Studio → **Build → Build Solution**. If Revit isn't installed in the default folder, fix the two Revit paths in the `.csproj` file.
4. Tell Revit about the add-in: create `%AppData%\Autodesk\Revit\Addins\2027\ConvertToFrame-Dev.addin` pointing to `C:\ConvertToFrame\revit_addin\ConvertToFrameAddIn\bin\Debug\net10.0-windows\ConvertToFrameAddIn.dll`, with the class `ConvertToFrameAddIn.App`. Use `installer\install.bat` as an example of the file's contents.
5. Open Revit 2027 → **Convert to Frame** tab.

Don't use Option 1 and Option 2 on the same computer at the same time. They use the same add-in ID.

---

## Edit the code

| Folder | What's in it | After a change |
|---|---|---|
| `python/` | The engineering logic: walls, grids, columns (`place_columns.py`), continuity (`columns_continuity.py`), beams and slabs (`beams_slabs.py`), proposal and flags (`make_proposal.py`) | Just click **Run analysis** again. No rebuild needed |
| `settings.json` | Default sizes, max span, tolerances, layer names | Run analysis again |
| `revit_addin/` | The Revit add-in (C#): building the model, review tools, window, ribbon | **Close Revit** → Build in Visual Studio → reopen Revit |
| `installer/`, `make_package.bat` | The installer | Build in **Release** → run `make_package.bat` → new zip in `dist/` |

**Typical change:** edit a rule in `python/` → **Run analysis** → check the preview pictures and the **Full log** → **Build in Revit**.

---

## Feedback and contributing

Feedback is the reason this project is public.

- **Found a problem, or something that doesn't match how you'd frame a building?** Open an **[Issue](../../issues)**. Please attach the DXF if you can, and a screenshot.
- **Want to improve it yourself?** Fork the repository → make your change on a new branch → open a **pull request** with a short note on what and why.

---

## License

[MIT](LICENSE)

## Limits known

- **No structural analysis or design.** Sizes are placeholders set by the engineer. Spans and slab ratios are only *checked*, never designed.
- Walls must be horizontal or vertical. Angled and curved walls are on the roadmap.
- Rectangular concrete columns and beams only. No footings.
- Works from DXF. DWG files need converting first.
- Only buildings upto 10 storeys can be built as of now. 
- Best for smaller residential buildings. 

---

## About

Hi, I'm **Swetha Mo**, a final-year Civil Engineering student at VIT Vellore.

**Convert to Frame** started with a simple question: why does every structural model begin with someone redrawing the architect's plan by hand? So I built a tool that reads the floor plans, proposes the columns, beams and slabs the way an engineer would frame them, and builds the model in Revit for the engineer to review.

I'm just getting started in BIM automation, and I know there's a lot left to learn. If you try it and something doesn't match how you'd frame a building, please tell me. **Open an [Issue](../../issues) or message me.**

**Contact:** 
[LinkedIn](https://www.linkedin.com/in/swetha-mohandas-226b2a342) · swethamohandasap@gmail.com