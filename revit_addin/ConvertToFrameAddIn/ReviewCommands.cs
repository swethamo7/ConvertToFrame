using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace ConvertToFrameAddIn
{
    static class Review
    {
        public static Result SetStatus(ExternalCommandData data, string status, string note)
        {
            UIDocument uidoc = data.Application.ActiveUIDocument;
            Document doc = uidoc.Document;
            var ids = uidoc.Selection.GetElementIds();
            if (ids.Count == 0)
            {
                TaskDialog.Show("Convert to Frame", "Select one or more members first, then click this button.");
                return Result.Cancelled;
            }

            int n = 0;
            using (Transaction t = new Transaction(doc, "Convert to Frame: " + status))
            {
                t.Start();
                foreach (ElementId id in ids)
                {
                    Element e = doc.GetElement(id);
                    if (!BuildCommand.Comments(e).StartsWith(BuildCommand.Tag))
                        continue;   // not made by ConvertToFrame

                    e.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS).Set(BuildCommand.Tag + status);
                    n++;
                }
                t.Commit();
            }
            TaskDialog.Show("Convert to Frame", $"{n} member(s) marked {status}.\n{note}");
            return Result.Succeeded;
        }
    }

    [Transaction(TransactionMode.Manual)]
    public class ApproveCommand : IExternalCommand
    {
        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements) =>
            Review.SetStatus(commandData, "Approved", "Approved members are kept exactly as they are when you rebuild.");
    }

    [Transaction(TransactionMode.Manual)]
    public class RejectCommand : IExternalCommand
    {
        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements) =>
            Review.SetStatus(commandData, "Rejected", "Rejected members are hidden and will not be rebuilt.");
    }

    [Transaction(TransactionMode.ReadOnly)]
    public class ExplainCommand : IExternalCommand
    {
        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            UIDocument uidoc = commandData.Application.ActiveUIDocument;
            Document doc = uidoc.Document;
            var ids = uidoc.Selection.GetElementIds();
            if (ids.Count == 0)
            {
                TaskDialog.Show("Convert to Frame", "Select one or more members first, then click this button.");
                return Result.Cancelled;
            }

            Proposal p = BuildCommand.LoadProposal();
            var flags = new Dictionary<string, List<string>>();
            foreach (var c in p.Columns) flags[c.Id] = c.Flags;
            foreach (var b in p.Beams) flags[b.Id] = b.Flags;
            foreach (var s in p.Slabs) flags[s.Id] = s.Flags;
            if (File.Exists(RecheckCommand.RecheckPath))
            {
                var re = JsonSerializer.Deserialize<Dictionary<string, List<string>>>(File.ReadAllText(RecheckCommand.RecheckPath));
                foreach (var kv in re)
                {
                    var old = flags.ContainsKey(kv.Key) && flags[kv.Key] != null ? flags[kv.Key] : new List<string>();
                    flags[kv.Key] = old.Concat(kv.Value).Distinct().ToList();
                }
            }

            var lines = new List<string>();
            foreach (ElementId id in ids)
            {
                Element e = doc.GetElement(id);
                string status = BuildCommand.Comments(e);
                if (!status.StartsWith(BuildCommand.Tag))
                    continue;
                string mark = BuildCommand.MarkOf(e);
                lines.Add($"{mark}  [{status.Substring(BuildCommand.Tag.Length)}]");
                if (flags.TryGetValue(mark, out var f) && f != null && f.Count > 0)
                    foreach (string x in f)
                        lines.Add("   - " + x);
                else
                    lines.Add("   - no issues");
            }

            TaskDialog.Show("Convert to Frame: member check",
                lines.Count > 0 ? string.Join("\n", lines) : "None of the selected elements were made by Convert To Frame.");
            return Result.Succeeded;
        }
    }
}