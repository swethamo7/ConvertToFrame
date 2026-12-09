using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using Autodesk.Revit.UI;

namespace ConvertToFrameAddIn
{
    public class OpeningData
    {
        public string Type { get; set; }
        public string Layer { get; set; }
        public double X1 { get; set; }
        public double Y1 { get; set; }
        public double X2 { get; set; }
        public double Y2 { get; set; }
        public double WallThickness { get; set; }
    }

    public class StairData
    {
        public string Name { get; set; }
        public double Xmin { get; set; }
        public double Ymin { get; set; }
        public double Xmax { get; set; }
        public double Ymax { get; set; }
    }

    public class StairFile
    {
        public bool None { get; set; }
        public List<StairData> Zones { get; set; }
    }

    public class SettingsData
    {
        public double MaxSpan { get; set; }
        public double WarnSpan { get; set; }
        public double OpeningClearance { get; set; }
    }

    [Transaction(TransactionMode.Manual)]
    public class RecheckCommand : IExternalCommand
    {
        static string OutDir => Path.Combine(MainWindow.Root, "data", "output") + "\\";
        static string SettingsPath => Path.Combine(MainWindow.Root, "settings.json");
        public static string RecheckPath => OutDir + "recheck.json";

        static double ToMm(double feet) => UnitUtils.ConvertFromInternalUnits(feet, UnitTypeId.Millimeters);

        static T Read<T>(string path)
        {
            var o = new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };
            return JsonSerializer.Deserialize<T>(File.ReadAllText(path), o);
        }

        class Box
        {
            public double X1, Y1, X2, Y2;
            public string Name;
            public bool Overlaps(Box o) => X1 < o.X2 - 1 && o.X1 < X2 - 1 && Y1 < o.Y2 - 1 && o.Y1 < Y2 - 1;
            public bool Contains(double x, double y, double tol) =>
                x >= X1 - tol && x <= X2 + tol && y >= Y1 - tol && y <= Y2 + tol;
        }

        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            Document doc = commandData.Application.ActiveUIDocument.Document;

          
            var settings = Read<SettingsData>(SettingsPath);
            Proposal p = BuildCommand.LoadProposal();

            // flags Python already raised (the engineer has seen these)
            var known = new Dictionary<string, List<string>>();
            foreach (var c in p.Columns) known[c.Id] = c.Flags ?? new List<string>();
            foreach (var b in p.Beams) known[b.Id] = b.Flags ?? new List<string>();
            foreach (var s in p.Slabs) known[s.Id] = s.Flags ?? new List<string>();
            var reviewOnly = new HashSet<string>(
                p.Columns.Where(c => c.Review).Select(c => c.Id)
                .Concat(p.Beams.Where(b => b.Review).Select(b => b.Id))
                .Concat(p.Slabs.Where(s => s.Review).Select(s => s.Id)));

            // each floor's own door/window zones and stair zone
            var floorIndex = new Dictionary<string, int>();
            var floorLevels = p.Levels.Where(l => l.Name != "Foundation").ToList();
            for (int i = 0; i < floorLevels.Count; i++)
                floorIndex[floorLevels[i].Name] = i;

            var zonesByFloor = new Dictionary<int, List<Box>>();
            var stairByFloor = new Dictionary<int, List<Box>>();
            for (int i = 0; i < floorLevels.Count - 1; i++)
            {
                string folder = Directory.Exists(OutDir + $"floor_{i}") ? OutDir + $"floor_{i}\\" : OutDir;
                var openings = Read<List<OpeningData>>(folder + "openings.json");
                var stairs = Read<StairFile>(folder + "stairs.json");

                var zones = new List<Box>();
                foreach (var o in openings)
                {
                    double half = o.WallThickness / 2, c = settings.OpeningClearance;
                    if (Math.Abs(o.Y1 - o.Y2) < 1)
                        zones.Add(new Box
                        {
                            X1 = Math.Min(o.X1, o.X2) - c,
                            X2 = Math.Max(o.X1, o.X2) + c,
                            Y1 = o.Y1 - half,
                            Y2 = o.Y1 + half,
                            Name = o.Type
                        });
                    else
                        zones.Add(new Box
                        {
                            X1 = o.X1 - half,
                            X2 = o.X1 + half,
                            Y1 = Math.Min(o.Y1, o.Y2) - c,
                            Y2 = Math.Max(o.Y1, o.Y2) + c,
                            Name = o.Type
                        });
                }
                zonesByFloor[i] = zones;
                stairByFloor[i] = (stairs.None || stairs.Zones == null)
                    ? new List<Box>()
                    : stairs.Zones.Select(s => new Box { X1 = s.Xmin, Y1 = s.Ymin, X2 = s.Xmax, Y2 = s.Ymax, Name = s.Name }).ToList();
            }

            // everything ConvertToFrame made, except rejected members
            var mine = new FilteredElementCollector(doc).WhereElementIsNotElementType()
                .Where(e => BuildCommand.Comments(e).StartsWith(BuildCommand.Tag)
                         && !BuildCommand.Comments(e).StartsWith(BuildCommand.Tag + "Rejected")).ToList();
            var cols = mine.OfType<FamilyInstance>().Where(f => f.StructuralType == StructuralType.Column).ToList();
            var beams = mine.OfType<FamilyInstance>().Where(f => f.StructuralType == StructuralType.Beam).ToList();

            var serious = new Dictionary<string, List<string>>();
            var advisory = new Dictionary<string, List<string>>();
            void Add(Dictionary<string, List<string>> d, string mark, string text)
            {
                if (!d.ContainsKey(mark)) d[mark] = new List<string>();
                d[mark].Add(text);
            }

            // ---- columns: where are they now? ----
            var colBoxes = new List<(Box B, double Zbot, double Ztop)>();
            var planned = p.Columns.ToDictionary(c => c.Id, c => (c.X, c.Y));   // where Python put each column
            foreach (FamilyInstance fi in cols)
            {
                string mark = BuildCommand.MarkOf(fi);
                var lp = (LocationPoint)fi.Location;
                double b = ToMm(fi.Symbol.LookupParameter("b")?.AsDouble() ?? 0);
                double h = ToMm(fi.Symbol.LookupParameter("h")?.AsDouble() ?? 0);
                double cos = Math.Abs(Math.Cos(lp.Rotation)), sin = Math.Abs(Math.Sin(lp.Rotation));
                double hx = cos * b / 2 + sin * h / 2, hy = sin * b / 2 + cos * h / 2;
                double cx = ToMm(lp.Point.X), cy = ToMm(lp.Point.Y);
                var box = new Box { X1 = cx - hx, X2 = cx + hx, Y1 = cy - hy, Y2 = cy + hy };

                Level bl = doc.GetElement(fi.get_Parameter(BuiltInParameter.FAMILY_BASE_LEVEL_PARAM).AsElementId()) as Level;
                Level tl = doc.GetElement(fi.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_PARAM).AsElementId()) as Level;
                double zb = ToMm(bl.ProjectElevation + fi.get_Parameter(BuiltInParameter.FAMILY_BASE_LEVEL_OFFSET_PARAM).AsDouble());
                double zt = ToMm(tl.ProjectElevation + fi.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_OFFSET_PARAM).AsDouble());
                colBoxes.Add((box, zb, zt));

                // has it been moved since it was placed?
                if (planned.TryGetValue(mark, out var pos))
                {
                    double moved = Math.Sqrt((cx - pos.X) * (cx - pos.X) + (cy - pos.Y) * (cy - pos.Y));
                    if (moved > 50)
                        Add(serious, mark, $"moved {moved:0} mm from its planned position - check the beams and slabs around it");
                }

                // check against the floor this column stands on
                int fl = floorIndex.TryGetValue(bl.Name, out int floorNo) ? Math.Min(floorNo, zonesByFloor.Count - 1) : 0;
                foreach (Box z in zonesByFloor[fl].Where(z => box.Overlaps(z)))
                    Add(serious, mark, $"clashes with a {z.Name} opening");
                foreach (Box s in stairByFloor[fl].Where(s => box.Overlaps(s)))
                    Add(serious, mark, $"cuts into stair {s.Name}");
            }

            // ---- beams: span, and a column under both ends ----
            var beamLines = beams.Select(b => (Id: b.Id, Line: ((LocationCurve)b.Location).Curve)).ToList();
            foreach (FamilyInstance fi in beams)
            {
                string mark = BuildCommand.MarkOf(fi);
                Curve curve = ((LocationCurve)fi.Location).Curve;
                double len = ToMm(curve.Length);
                if (len > settings.MaxSpan)
                    Add(serious, mark, $"span {len:0} mm is longer than max span {settings.MaxSpan:0} mm");
                else if (len > settings.WarnSpan)
                    Add(advisory, mark, $"span {len:0} mm, check beam depth");

                foreach (XYZ end in new[] { curve.GetEndPoint(0), curve.GetEndPoint(1) })
                {
                    double ex = ToMm(end.X), ey = ToMm(end.Y), ez = ToMm(end.Z);
                    bool supported = colBoxes.Any(c => c.B.Contains(ex, ey, 10) && ez >= c.Zbot - 10 && ez <= c.Ztop + 10);
                    if (!supported)   // resting on another beam (a secondary beam) also counts
                        supported = beamLines.Any(bl => bl.Id != fi.Id && bl.Line.Distance(end) < BuildCommand.Mm(15));
                    if (!supported)
                        Add(serious, mark, $"end at ({ex:0}, {ey:0}) has no column under it");
                }
            }

            // ---- update status ----
            int flagged = 0, toCheck = 0;
            var lines = new List<string>();
            using (Transaction t = new Transaction(doc, "Convert to Frame: re-check"))
            {
                t.Start();
                foreach (Element e in mine)
                {
                    string mark = BuildCommand.MarkOf(e);
                    string status = BuildCommand.Comments(e);
                    serious.TryGetValue(mark, out var sv);
                    advisory.TryGetValue(mark, out var av);
                    known.TryGetValue(mark, out var kn);
                    sv ??= new List<string>();
                    av ??= new List<string>();
                    kn ??= new List<string>();

                    // "fresh" = a serious problem Python did not already warn about
                    var fresh = sv.Where(x =>
                        !(x.Contains("stair") && kn.Any(k => k.Contains("stair"))) &&
                        !(x.Contains("opening") && kn.Any(k => k.Contains("opening") || k.Contains("clear")))).ToList();

                    string newStatus = status;
                    if (status.StartsWith(BuildCommand.Tag + "Proposed"))
                    {
                        bool red = sv.Count > 0 || (kn.Count > 0 && !reviewOnly.Contains(mark));
                        bool yellow = !red && (av.Count > 0 || kn.Count > 0);
                        newStatus = BuildCommand.Tag + "Proposed" + (red ? ":FLAG" : yellow ? ":REVIEW" : "");
                    }
                    else if (fresh.Count > 0)
                        newStatus = BuildCommand.Tag + "Check";      // approved, but now has a new problem

                    if (newStatus != status)
                        e.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS).Set(newStatus);
                    if (newStatus.EndsWith(":FLAG")) flagged++;
                    if (newStatus == BuildCommand.Tag + "Check") toCheck++;
                    foreach (string x in fresh)
                        lines.Add($"{mark}: {x}");
                }
                BuildCommand.ApplyStatusColours(doc, new List<string>());
                t.Commit();
            }

            // save the findings for the Explain button
            var all = new Dictionary<string, List<string>>();
            foreach (var kv in serious.Concat(advisory))
            {
                if (!all.ContainsKey(kv.Key)) all[kv.Key] = new List<string>();
                all[kv.Key].AddRange(kv.Value);
            }
            File.WriteAllText(RecheckPath, JsonSerializer.Serialize(all, new JsonSerializerOptions { WriteIndented = true }));

            string head = $"Checked {cols.Count} columns and {beams.Count} beams.\n" +
                          $"Proposed members flagged: {flagged}\n" +
                          $"Approved members that need another look (purple): {toCheck}\n";
            string body = lines.Count == 0
                ? "\nNo new problems found."
                : "\nNew problems:\n" + string.Join("\n", lines.Take(20)) +
                  (lines.Count > 20 ? $"\n...and {lines.Count - 20} more" : "");
            TaskDialog.Show("Convert to Frame Re-check", head + body);
            return Result.Succeeded;
        }
    }
}