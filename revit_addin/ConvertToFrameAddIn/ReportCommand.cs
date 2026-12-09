using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using Autodesk.Revit.UI;

namespace ConvertToFrameAddIn
{
    [Transaction(TransactionMode.Manual)]
    public class ReportCommand : IExternalCommand
    {
        static string SummaryPath => Path.Combine(MainWindow.Root, "data", "output", "modelling_summary.txt");

        static string C(Element e) => BuildCommand.Comments(e);
        static string T => BuildCommand.Tag;

        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            Document doc = commandData.Application.ActiveUIDocument.Document;
            var made = new List<string>();

            using (Transaction t = new Transaction(doc, "Convert to Frame: schedules"))
            {
                t.Start();
                MakeSchedule(doc, "CTF Column Schedule", BuiltInCategory.OST_StructuralColumns, new[] {
                    BuiltInParameter.ALL_MODEL_MARK, BuiltInParameter.ELEM_TYPE_PARAM,
                    BuiltInParameter.FAMILY_BASE_LEVEL_PARAM, BuiltInParameter.FAMILY_TOP_LEVEL_PARAM,
                    BuiltInParameter.HOST_VOLUME_COMPUTED, BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS }, made);
                MakeSchedule(doc, "CTF Beam Schedule", BuiltInCategory.OST_StructuralFraming, new[] {
                    BuiltInParameter.ALL_MODEL_MARK, BuiltInParameter.ELEM_TYPE_PARAM,
                    BuiltInParameter.INSTANCE_REFERENCE_LEVEL_PARAM, BuiltInParameter.STRUCTURAL_FRAME_CUT_LENGTH,
                    BuiltInParameter.HOST_VOLUME_COMPUTED, BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS }, made);
                MakeSchedule(doc, "CTF Slab Schedule", BuiltInCategory.OST_Floors, new[] {
                    BuiltInParameter.ALL_MODEL_MARK, BuiltInParameter.ELEM_TYPE_PARAM,
                    BuiltInParameter.LEVEL_PARAM, BuiltInParameter.HOST_AREA_COMPUTED,
                    BuiltInParameter.HOST_VOLUME_COMPUTED, BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS }, made);
                t.Commit();
            }

            File.WriteAllText(SummaryPath, BuildSummary(doc));
            TaskDialog.Show("Convert to Frame Report",
                $"Schedules created:\n- {string.Join("\n- ", made)}\n\n" +
                $"Open them from Project Browser > Schedules/Quantities.\n\nSummary saved to:\n{SummaryPath}");
            try { Process.Start(new ProcessStartInfo(SummaryPath) { UseShellExecute = true }); } catch { }
			// put our schedules under "CTF Schedule" in the Project Browser.
			// Revit groups schedules by their View Template, so we give ours an "empty" template:
			// it only acts as a folder label and does not change how the schedules look.
			using (Transaction g = new Transaction(doc, "Convert to Frame: group schedules"))
			{
				g.Start();
				var ours = new FilteredElementCollector(doc).OfClass(typeof(ViewSchedule)).Cast<ViewSchedule>()
						   .Where(v => !v.IsTemplate && v.Name.StartsWith("CTF ")).ToList();
				View tmpl = new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>()
							.FirstOrDefault(v => v.IsTemplate && v.Name == "CTF Schedule");
				if (tmpl == null && ours.Count > 0)
				{
					tmpl = ours[0].CreateViewTemplate();
					tmpl.Name = "CTF Schedule";
				}
				if (tmpl != null)
				{
					tmpl.SetNonControlledTemplateParameterIds(tmpl.GetTemplateParameterIds());   // controls nothing
					foreach (ViewSchedule vs in ours)
						vs.ViewTemplateId = tmpl.Id;
				}
				g.Commit();
			}
            return Result.Succeeded;
        }

        // ---------- SCHEDULES ----------
        static void MakeSchedule(Document doc, string name, BuiltInCategory cat, BuiltInParameter[] fields, List<string> made)
        {
            var old = new FilteredElementCollector(doc).OfClass(typeof(ViewSchedule)).Cast<ViewSchedule>()
                      .FirstOrDefault(v => v.Name == name);
            if (old != null)
            {
                try { doc.Delete(old.Id); }
                catch { name += " " + DateTime.Now.ToString("HHmm"); }   // old one is open, so make a new name
            }

            ViewSchedule vs = ViewSchedule.CreateSchedule(doc, new ElementId(cat));
            vs.Name = name;
            ScheduleDefinition def = vs.Definition;
            var available = def.GetSchedulableFields();
            ScheduleFieldId markId = null, commentsId = null;

            foreach (BuiltInParameter bip in fields)
            {
                SchedulableField sf = available.FirstOrDefault(f => f.ParameterId.Equals(new ElementId(bip)));
                if (sf == null)
                    continue;
                ScheduleField field = def.AddField(sf);
                if (bip == BuiltInParameter.ALL_MODEL_MARK) markId = field.FieldId;
                if (bip == BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS) commentsId = field.FieldId;
                if (bip == BuiltInParameter.HOST_VOLUME_COMPUTED || bip == BuiltInParameter.HOST_AREA_COMPUTED)
                {
                    try { field.DisplayType = ScheduleFieldDisplayType.Totals; } catch { }
                }
            }

            if (commentsId != null)
            {
                def.AddFilter(new ScheduleFilter(commentsId, ScheduleFilterType.BeginsWith, T));
                def.AddFilter(new ScheduleFilter(commentsId, ScheduleFilterType.NotContains, "Rejected"));
            }
            if (markId != null)
                def.AddSortGroupField(new ScheduleSortGroupField(markId));
            def.ShowGrandTotal = true;
            made.Add(name);
        }

        // ---------- SUMMARY ----------
        static string BuildSummary(Document doc)
        {
            Proposal p = BuildCommand.LoadProposal();
            var mine = new FilteredElementCollector(doc).WhereElementIsNotElementType()
                       .Where(e => C(e).StartsWith(T)).ToList();
            var live = mine.Where(e => !C(e).StartsWith(T + "Rejected")).ToList();
            var sb = new StringBuilder();

            sb.AppendLine("Convert to Frame - Modelling Summary");
            sb.AppendLine("================================");
            sb.AppendLine($"Generated:      {DateTime.Now:yyyy-MM-dd HH:mm}");
            sb.AppendLine($"Revit project:  {doc.Title}");
            sb.AppendLine($"Source drawing: {p.Project}");
            sb.AppendLine();

            sb.AppendLine("LEVELS");
            foreach (var l in p.Levels)
                sb.AppendLine($"  {l.Name,-14} {l.Elevation,6:0} mm");
            sb.AppendLine();

            sb.AppendLine("MEMBERS BY STATUS");
            sb.AppendLine($"  {"",-9}{"Proposed",9}{"Flagged",9}{"Approved",10}{"Check",7}{"Rejected",10}{"Concrete m3",13}");
            var groups = new List<(string Label, Func<Element, bool> Test)>
            {
                ("Columns", e => e is FamilyInstance fi && fi.StructuralType == StructuralType.Column),
                ("Beams",   e => e is FamilyInstance fb && fb.StructuralType == StructuralType.Beam),
                ("Slabs",   e => e is Floor)
            };
            double totalM3 = 0;
            foreach (var g in groups)
            {
                var items = mine.Where(g.Test).ToList();
                int prop = items.Count(e => C(e) == T + "Proposed");
                int flag = items.Count(e => C(e).EndsWith(":FLAG"));
                int appr = items.Count(e => C(e).StartsWith(T + "Approved"));
                int chk = items.Count(e => C(e).StartsWith(T + "Check"));
                int rej = items.Count(e => C(e).StartsWith(T + "Rejected"));
                double vol = items.Where(e => !C(e).StartsWith(T + "Rejected"))
                                  .Sum(e => e.get_Parameter(BuiltInParameter.HOST_VOLUME_COMPUTED)?.AsDouble() ?? 0);
                double m3 = UnitUtils.ConvertFromInternalUnits(vol, UnitTypeId.CubicMeters);
                totalM3 += m3;
                sb.AppendLine($"  {g.Label,-9}{prop,9}{flag,9}{appr,10}{chk,7}{rej,10}{m3,13:0.00}");
            }
            sb.AppendLine($"  {"Total concrete volume:",-54}{totalM3,9:0.00}");
            sb.AppendLine();

            sb.AppendLine("SIZES USED");
            foreach (var g in live.GroupBy(e => $"{e.Category?.Name}: {doc.GetElement(e.GetTypeId())?.Name}").OrderBy(g => g.Key))
                sb.AppendLine($"  {g.Key,-40} x {g.Count()}");
            sb.AppendLine();

            // open issues = Python flags + re-check findings, for members not yet approved
            var issues = new Dictionary<string, List<string>>();
            foreach (var c in p.Columns) issues[c.Id] = new List<string>(c.Flags ?? new List<string>());
            foreach (var b in p.Beams) issues[b.Id] = new List<string>(b.Flags ?? new List<string>());
            foreach (var s in p.Slabs) issues[s.Id] = new List<string>(s.Flags ?? new List<string>());
            if (File.Exists(RecheckCommand.RecheckPath))
            {
                var re = JsonSerializer.Deserialize<Dictionary<string, List<string>>>(File.ReadAllText(RecheckCommand.RecheckPath));
                foreach (var kv in re)
                {
                    if (!issues.ContainsKey(kv.Key)) issues[kv.Key] = new List<string>();
                    issues[kv.Key] = issues[kv.Key].Concat(kv.Value).Distinct().ToList();
                }
            }

            sb.AppendLine("OPEN ISSUES (members not yet approved)");
            int count = 0;
            foreach (Element e in live.Where(e => C(e).StartsWith(T + "Proposed") || C(e).StartsWith(T + "Check"))
                                      .OrderBy(e => BuildCommand.MarkOf(e)))
            {
                string mark = BuildCommand.MarkOf(e);
                if (!issues.TryGetValue(mark, out var list) || list.Count == 0)
                    continue;
                sb.AppendLine($"  {mark} [{C(e).Substring(T.Length)}]");
                foreach (string x in list)
                    sb.AppendLine($"     - {x}");
                count++;
            }
            if (count == 0)
                sb.AppendLine("  none");
            sb.AppendLine();

            sb.AppendLine("ASSUMPTIONS AND LIMITS");
            sb.AppendLine("  - Member sizes are engineer inputs (settings.json). No load calculation or IS 456 member design was done.");
            sb.AppendLine("  - Each floor is read from its own drawing; all floors must be drawn at the same coordinates.");
            sb.AppendLine("  - Columns are placed only where grid lines meet walls; intersections in open floor are skipped.");
            sb.AppendLine("  - Beams span between columns along grid lines, under walls, or across open floor up to max_span.");
            sb.AppendLine("  - Slab span/thickness shortcut (IS 456 cl. 24.1) is only applied to short spans up to 3.5 m;");
            sb.AppendLine("    larger panels are flagged for calculation.");
            sb.AppendLine("  - Only rectangular concrete columns and beams are supported.");
            sb.AppendLine("  - Tested on clean, layer-controlled DXF drawings only.");
            return sb.ToString();
        }
    }
}