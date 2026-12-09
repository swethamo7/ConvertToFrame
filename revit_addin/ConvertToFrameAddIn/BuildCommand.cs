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
    [Transaction(TransactionMode.Manual)]
    public class BuildCommand : IExternalCommand
    {
        public static string ProposalPath => Path.Combine(MainWindow.Root, "data", "output", "proposal.json");
        public const string Tag = "CTF:";                 // marks everything this add-in creates
        const double ColumnExtraRotationDeg = 90;         // set to 0 if columns come out turned the wrong way

        // Revit works in feet internally; our JSON is in mm
        public static double Mm(double mm) => UnitUtils.ConvertToInternalUnits(mm, UnitTypeId.Millimeters);

        public static Proposal LoadProposal()
        {
            var options = new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };
            return JsonSerializer.Deserialize<Proposal>(File.ReadAllText(ProposalPath), options);
        }

        public static string Comments(Element e) =>
            e.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)?.AsString() ?? "";

        public static string MarkOf(Element e) =>
            e.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? "";

        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            Document doc = commandData.Application.ActiveUIDocument.Document;

            if (!File.Exists(ProposalPath))
            {
                TaskDialog.Show("Convert to Frame", "Could not find:\n" + ProposalPath +
                                "\n\nRun  python python\\run_all.py  first.");
                return Result.Failed;
            }
            Proposal p = LoadProposal();
            if (File.Exists(RecheckCommand.RecheckPath)) File.Delete(RecheckCommand.RecheckPath);

            FamilySymbol colBase = FindRectType(doc, BuiltInCategory.OST_StructuralColumns);
            FamilySymbol beamBase = FindRectType(doc, BuiltInCategory.OST_StructuralFraming);
            if (colBase == null || beamBase == null)
            {
                string missing = "";
                if (colBase == null) missing += "\n- a concrete rectangular COLUMN family (M_Concrete-Rectangular-Column)";
                if (beamBase == null) missing += "\n- a concrete rectangular BEAM family (M_Concrete-Rectangular Beam)";
                TaskDialog.Show("Convert to Frame", "Please load these first (Insert > Load Autodesk Family):" + missing);
                return Result.Failed;
            }

            var report = new List<string>();
            using (Transaction t = new Transaction(doc, "Convert to Frame: build structure"))
            {
                t.Start();
                HashSet<string> keep = DeleteOld(doc, report);
                Dictionary<string, Level> levels = MakeLevels(doc, p, report);
                MakeGrids(doc, p, report);
                doc.Regenerate();
                MakeColumns(doc, p, levels, colBase, keep, report);
                MakeBeams(doc, p, levels, beamBase, keep, report);
                MakeSlabs(doc, p, levels, keep, report);
                ApplyStatusColours(doc, report);
                t.Commit();
            }

            TaskDialog.Show("Convert to Frame", string.Join("\n", report));
            return Result.Succeeded;
        }

        // ---------- CLEAN UP PREVIOUS RUN (only Proposed members) ----------
        static HashSet<string> DeleteOld(Document doc, List<string> report)
        {
            var mine = new FilteredElementCollector(doc).WhereElementIsNotElementType()
                       .Where(e => Comments(e).StartsWith(Tag)).ToList();
            var toDelete = mine.Where(e => Comments(e).StartsWith(Tag + "Proposed")).Select(e => e.Id).ToList();
            var keep = mine.Where(e => !Comments(e).StartsWith(Tag + "Proposed")).Select(MarkOf).ToHashSet();
            if (toDelete.Count > 0)
                doc.Delete(toDelete);
            report.Add($"Removed {toDelete.Count} proposed members, kept {keep.Count} approved/rejected"); 
            return keep;
        }

        // ---------- LEVELS ----------
        static Dictionary<string, Level> MakeLevels(Document doc, Proposal p, List<string> report)
        {
            var existing = new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>()
                           .OrderBy(l => l.Elevation).ToList();
            var result = new Dictionary<string, Level>();
            var used = new HashSet<ElementId>();
            int created = 0;

            var viewTypes = new FilteredElementCollector(doc).OfClass(typeof(ViewFamilyType)).Cast<ViewFamilyType>().ToList();
            ViewFamilyType planType = viewTypes.FirstOrDefault(v => v.ViewFamily == ViewFamily.StructuralPlan)
                                   ?? viewTypes.FirstOrDefault(v => v.ViewFamily == ViewFamily.FloorPlan);

            foreach (LevelData ld in p.Levels)
            {
                double elev = Mm(ld.Elevation);
                Level lvl = existing.FirstOrDefault(l => !used.Contains(l.Id) && l.Name == ld.Name)
                         ?? existing.FirstOrDefault(l => !used.Contains(l.Id) && Math.Abs(l.Elevation - elev) < Mm(1));
                if (lvl != null)
                {
                    used.Add(lvl.Id);
                    result[ld.Name] = lvl;
                }
            }

            foreach (LevelData ld in p.Levels)
            {
                if (result.ContainsKey(ld.Name))
                    continue;
                Level lvl = existing.FirstOrDefault(l => !used.Contains(l.Id));
                if (lvl == null)
                {
                    Level template = existing.Count > 0 ? existing.Last() : null;
                    if (template != null)
                    {
                        double dz = Mm(ld.Elevation) - template.Elevation;
                        ElementId newId = ElementTransformUtils.CopyElement(doc, template.Id, new XYZ(0, 0, dz)).First();
                        lvl = (Level)doc.GetElement(newId);
                    }
                    else
                    {
                        lvl = Level.Create(doc, Mm(ld.Elevation));
                    }
                    if (planType != null)
                        ViewPlan.Create(doc, planType.Id, lvl.Id);
                    created++;
                }
                used.Add(lvl.Id);
                result[ld.Name] = lvl;
            }

            var plans = new FilteredElementCollector(doc).OfClass(typeof(ViewPlan)).Cast<ViewPlan>()
                        .Where(v => !v.IsTemplate).ToList();
            foreach (LevelData ld in p.Levels)
            {
                Level lvl = result[ld.Name];
                double elev = Mm(ld.Elevation);
                if (Math.Abs(lvl.Elevation - elev) > Mm(1))
                    lvl.Elevation = elev;

                string oldName = lvl.Name;
                if (oldName != ld.Name)
                {
                    lvl.Name = ld.Name;
                    foreach (ViewPlan v in plans.Where(v => v.GenLevel != null && v.GenLevel.Id == lvl.Id && v.Name.Contains(oldName)))
                    {
                        try { v.Name = v.Name.Replace(oldName, ld.Name); } catch { }
                    }
                }
            }

            report.Add($"Levels: {created} created, {p.Levels.Count - created} reused");
            return result;
        }

        // ---------- GRIDS ----------
        static void MakeGrids(Document doc, Proposal p, List<string> report)
        {
            var existingNames = new FilteredElementCollector(doc).OfClass(typeof(Grid)).Cast<Grid>()
                                .Select(g => g.Name).ToHashSet();
            int created = 0, skipped = 0;
            foreach (GridData g in p.Grids)
            {
                if (existingNames.Contains(g.Name))
                {
                    skipped++;
                    continue;
                }
                Line line = Line.CreateBound(new XYZ(Mm(g.X1), Mm(g.Y1), 0), new XYZ(Mm(g.X2), Mm(g.Y2), 0));
                Grid grid = Grid.Create(doc, line);
                grid.Name = g.Name;
                existingNames.Add(g.Name);
                created++;
            }
            report.Add($"Grids: {created} created, {skipped} already there");
        }

        // ---------- FAMILY TYPES ----------
        static FamilySymbol FindRectType(Document doc, BuiltInCategory cat)
        {
            var syms = new FilteredElementCollector(doc).OfClass(typeof(FamilySymbol)).OfCategory(cat)
                .Cast<FamilySymbol>()
                .Where(s => s.LookupParameter("b") != null && s.LookupParameter("h") != null).ToList();
            return syms.FirstOrDefault(s => s.FamilyName.Contains("Concrete")) ?? syms.FirstOrDefault();
        }

        static FamilySymbol GetSizedType(Document doc, FamilySymbol baseSym, double b, double h)
        {
            string name = $"{b:0} x {h:0}mm";
            FamilySymbol sym = new FilteredElementCollector(doc).OfClass(typeof(FamilySymbol)).Cast<FamilySymbol>()
                .FirstOrDefault(s => s.Family.Id == baseSym.Family.Id && s.Name == name)
                ?? (FamilySymbol)baseSym.Duplicate(name);
            sym.get_Parameter(BuiltInParameter.ALL_MODEL_TYPE_MARK)?.Set(name);
            sym.LookupParameter("b").Set(Mm(b));
            sym.LookupParameter("h").Set(Mm(h));
            if (!sym.IsActive)
                sym.Activate();
            return sym;
        }

        static void TagElement(Element e, string id, string status, List<string> flags, bool review = false)
        {
            string mark = flags == null || flags.Count == 0 ? "" : (review ? ":REVIEW" : ":FLAG");
            string text = Tag + status + mark;
            e.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)?.Set(text);
            e.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.Set(id);
        }

        // ---------- COLUMNS ----------
        static void MakeColumns(Document doc, Proposal p, Dictionary<string, Level> levels, FamilySymbol baseSym,
                                HashSet<string> keep, List<string> report)
        {
            int n = 0, kept = 0;
            foreach (ColumnData c in p.Columns)
            {
                if (keep.Contains(c.Id))
                {
                    kept++;
                    continue;
                }
                FamilySymbol sym = GetSizedType(doc, baseSym, c.Width, c.Depth);
                Level baseLvl = levels[c.BaseLevel];
                Level topLvl = levels[c.TopLevel];

                XYZ pt = new XYZ(Mm(c.X), Mm(c.Y), baseLvl.ProjectElevation);
                FamilyInstance fi = doc.Create.NewFamilyInstance(pt, sym, baseLvl, StructuralType.Column);
                fi.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_PARAM).Set(topLvl.Id);
                fi.get_Parameter(BuiltInParameter.FAMILY_BASE_LEVEL_OFFSET_PARAM).Set(0.0);
                fi.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_OFFSET_PARAM).Set(0.0);

                double angle = (c.Rotation + ColumnExtraRotationDeg) * Math.PI / 180.0;
                if (Math.Abs(angle) > 1e-9)
                    ElementTransformUtils.RotateElement(doc, fi.Id, Line.CreateBound(pt, pt + XYZ.BasisZ), angle);

                TagElement(fi, c.Id, c.Status, c.Flags, c.Review);
                n++;
            }
            report.Add($"Columns: {n} placed, {kept} kept from review");
        }

        // ---------- SLABS ----------
        static FloorType GetFloorType(Document doc, double thicknessMm)
        {
            string name = $"CTF Slab {thicknessMm:0}mm";
            var types = new FilteredElementCollector(doc).OfClass(typeof(FloorType)).Cast<FloorType>()
                        .Where(t => !t.IsFoundationSlab && t.GetCompoundStructure() != null).ToList();

            FloorType ft = types.FirstOrDefault(t => t.Name == name);
            if (ft == null)
            {
                FloorType baseType = types.FirstOrDefault(t => t.GetCompoundStructure().LayerCount == 1 && t.Name.Contains("Concrete"))
                                  ?? types.FirstOrDefault(t => t.GetCompoundStructure().LayerCount == 1)
                                  ?? types.First();
                ft = (FloorType)baseType.Duplicate(name);
            }
            ft.get_Parameter(BuiltInParameter.ALL_MODEL_TYPE_MARK)?.Set(name);

            ElementId concrete = new FilteredElementCollector(doc).OfClass(typeof(Material)).Cast<Material>()
                                 .FirstOrDefault(m => m.Name.Contains("Concrete"))?.Id ?? ElementId.InvalidElementId;

            CompoundStructure cs = ft.GetCompoundStructure();
            if (cs.LayerCount > 1)
            {
                cs.SetNumberOfShellLayers(ShellLayerType.Exterior, 0);
                cs.SetNumberOfShellLayers(ShellLayerType.Interior, 0);
                var layer = new CompoundStructureLayer(Mm(thicknessMm), MaterialFunctionAssignment.Structure, concrete);
                cs.SetLayers(new List<CompoundStructureLayer> { layer });
            }
            else
            {
                cs.SetLayerWidth(0, Mm(thicknessMm));
                cs.SetLayerFunction(0, MaterialFunctionAssignment.Structure);
                if (concrete != ElementId.InvalidElementId)
                    cs.SetMaterialId(0, concrete);
            }
            cs.StructuralMaterialIndex = 0;
            ft.SetCompoundStructure(cs);
            return ft;
        }

        static CurveLoop MakeLoop(List<List<double>> pts, double z)
        {
            var loop = new CurveLoop();
            for (int i = 0; i < pts.Count; i++)
            {
                var a = pts[i];
                var b = pts[(i + 1) % pts.Count];
                loop.Append(Line.CreateBound(new XYZ(Mm(a[0]), Mm(a[1]), z), new XYZ(Mm(b[0]), Mm(b[1]), z)));
            }
            return loop;
        }

        static void MakeSlabs(Document doc, Proposal p, Dictionary<string, Level> levels,
                              HashSet<string> keep, List<string> report)
        {
            int n = 0, holes = 0, kept = 0;
            foreach (SlabData s in p.Slabs)
            {
                if (keep.Contains(s.Id))
                {
                    kept++;
                    continue;
                }
                try
                {
                    Level lvl = levels[s.Level];
                    double z = lvl.ProjectElevation;

                    var loops = new List<CurveLoop> { MakeLoop(s.Boundary, z) };
                    var openings = s.Openings ?? new List<List<List<double>>>();
                    foreach (var o in openings)
                    {
                        var reversed = new List<List<double>>(o);
                        reversed.Reverse();
                        loops.Add(MakeLoop(reversed, z));
                    }

                    FloorType ft = GetFloorType(doc, s.Thickness);
                    Floor fl = Floor.Create(doc, loops, ft.Id, lvl.Id, true, null, 0.0);
                    TagElement(fl, s.Id, s.Status, s.Flags, s.Review);
                    n++;
                    if (openings.Count > 0)
                        holes++;
                }
                catch (Exception ex)
                {
                    report.Add($"Slab {s.Id} FAILED: {ex.Message}");
                }
            }
            report.Add($"Slabs: {n} placed ({holes} with stair opening), {kept} kept from review");
        }

        // ---------- BEAMS ----------
        static void MakeBeams(Document doc, Proposal p, Dictionary<string, Level> levels, FamilySymbol baseSym,
                              HashSet<string> keep, List<string> report)
        {
            int n = 0, kept = 0;
            foreach (BeamData b in p.Beams)
            {
                if (keep.Contains(b.Id))
                {
                    kept++;
                    continue;
                }
                FamilySymbol sym = GetSizedType(doc, baseSym, b.Width, b.Depth);
                Level lvl = levels[b.Level];
                double z = lvl.ProjectElevation;

                Line line = Line.CreateBound(new XYZ(Mm(b.X1), Mm(b.Y1), z), new XYZ(Mm(b.X2), Mm(b.Y2), z));
                FamilyInstance fi = doc.Create.NewFamilyInstance(line, sym, lvl, StructuralType.Beam);
                TagElement(fi, b.Id, b.Status, b.Flags, b.Review);
                n++;
            }
            report.Add($"Beams: {n} placed, {kept} kept from review");
        }

        // ---------- STATUS COLOURS (view filters on Comments) ----------
        public static void ApplyStatusColours(Document doc, List<string> report)
        {
            var cats = new List<ElementId>
            {
                new ElementId(BuiltInCategory.OST_StructuralColumns),
                new ElementId(BuiltInCategory.OST_StructuralFraming),
                new ElementId(BuiltInCategory.OST_Floors)
            };
            ElementId commentsId = new ElementId(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS);
            FillPatternElement solid = new FilteredElementCollector(doc).OfClass(typeof(FillPatternElement))
                .Cast<FillPatternElement>().FirstOrDefault(f => f.GetFillPattern().IsSolidFill);

            // first in the list = highest priority
            // colour only what needs attention; the last number is see-through % (0-100)
            var rules = new List<(string Name, string Text, Color Colour, bool Visible, int Transparency)>
            {
                ("CTF Check",    "CTF:Check",    new Color(190, 150, 230), true, 30),
                ("CTF Rejected", "CTF:Rejected", null,                     false, 0),
                ("CTF Approved", "CTF:Approved", new Color(150, 210, 150), true, 40),
                ("CTF Flagged",  ":FLAG",        new Color(240, 150, 130), true, 25),
                ("CTF Proposed", "CTF:Proposed", null,                     true, 0),
                ("CTF Review",   ":REVIEW",      new Color(250, 220, 110), true, 30),
            };

            var existing = new FilteredElementCollector(doc).OfClass(typeof(ParameterFilterElement))
                           .Cast<ParameterFilterElement>().ToList();
            var filters = new List<(ParameterFilterElement Filter, Color Colour, bool Visible, int Transparency)>();
            foreach (var r in rules)
            {
                FilterRule rule = ParameterFilterRuleFactory.CreateContainsRule(commentsId, r.Text);
                ParameterFilterElement pfe = existing.FirstOrDefault(x => x.Name == r.Name);
                if (pfe == null)
                    pfe = ParameterFilterElement.Create(doc, r.Name, cats, new ElementParameterFilter(rule));
                else
                    pfe.SetElementFilter(new ElementParameterFilter(rule));   // keep the rule up to date
                filters.Add((pfe, r.Colour, r.Visible, r.Transparency));
            }

            var views = new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>()
                .Where(v => !v.IsTemplate && (v is View3D || v is ViewPlan ||
                            v.ViewType == ViewType.Elevation || v.ViewType == ViewType.Section)).ToList();
            int done = 0;
            foreach (View v in views)
            {
                try
                {
                    foreach (var f in filters)
                    {
                        if (!v.GetFilters().Contains(f.Filter.Id))
                            v.AddFilter(f.Filter.Id);
                        var ogs = new OverrideGraphicSettings();   // empty = normal look
                        if (f.Colour != null)
                        {
                            ogs.SetProjectionLineColor(f.Colour);
                            if (solid != null)
                            {
                                ogs.SetSurfaceForegroundPatternId(solid.Id);
                                ogs.SetSurfaceForegroundPatternColor(f.Colour);
                                ogs.SetCutForegroundPatternId(solid.Id);
                                ogs.SetCutForegroundPatternColor(f.Colour);
                            }
                            ogs.SetSurfaceTransparency(f.Transparency);
                        }
                        v.SetFilterOverrides(f.Filter.Id, ogs);
                        v.SetFilterVisibility(f.Filter.Id, f.Visible);
                    }
                    done++;
                }
                catch { }   // views controlled by a view template are skipped
            }
            report.Add($"Status colours applied to {done} views");
        }
    }
}