Convert to Frame - floor plan to structural frame, for Revit 2027
==================================================================

What it does
  Reads DXF floor plans (one per floor), suggests RC columns, beams and slabs,
  and builds them in Revit for the engineer to review (Approve / Reject / Explain).

You need
  - Autodesk Revit 2027
  - Python 3 (https://www.python.org/downloads/ - tick "Add python.exe to PATH")
  - An internet connection during installation (to download the Python packages)

Install
  1. Unzip this folder anywhere.
  2. Close Revit.
  3. Double-click install.bat and follow the messages.
  4. Open Revit 2027 -> "Convert to Frame" tab.

First try
  Convert -> Run analysis (the sample drawings are already selected) -> Build in Revit.
  Load M_Concrete-Rectangular-Column and M_Concrete-Rectangular Beam first if Revit asks.

Your own drawings
  - Save as DXF, one drawing per floor, all drawn at the same coordinates.
  - Layer names are recognised automatically (WALL, DOOR / D1, WINDOW / WDW, STAIR ...).
  - Choose the units (mm, cm, m, in, ft) next to each drawing.

Uninstall
  Double-click uninstall.bat inside the install folder.

Limits
  Placeholder sizes only - no load calculation or member design. Walls must be
  horizontal/vertical, drawn as pairs of parallel lines. Rectangular members only.