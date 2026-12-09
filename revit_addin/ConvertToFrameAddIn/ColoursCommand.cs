using System.Collections.Generic;
using System.Linq;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace ConvertToFrameAddIn
{
    [Transaction(TransactionMode.Manual)]
    public class ColoursCommand : IExternalCommand
    {
        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            Document doc = commandData.Application.ActiveUIDocument.Document;
            View active = doc.ActiveView;

            using (Transaction t = new Transaction(doc, "Convert to Frame: colours on/off"))
            {
                t.Start();
                var ids = ColourFilters(doc);

                // are the colours on in the view you are looking at?
                bool hasThem = active.AreGraphicsOverridesAllowed() && ids.Any(id => active.GetFilters().Contains(id));
                bool onHere = hasThem && ids.Any(id => active.GetFilters().Contains(id) && active.GetIsFilterEnabled(id));
                if (!hasThem)
                {
                    BuildCommand.ApplyStatusColours(doc, new List<string>());   // first time: add the filters
                    ids = ColourFilters(doc);
                }
                bool turnOn = !onHere;

                // switch them in every view that has them
                foreach (View v in new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>())
                {
                    if (v.IsTemplate) continue;
                    try
                    {
                        if (!v.AreGraphicsOverridesAllowed()) continue;
                        var applied = v.GetFilters();
                        foreach (ElementId id in ids)
                            if (applied.Contains(id))
                                v.SetIsFilterEnabled(id, turnOn);
                    }
                    catch { }   // some views (e.g. controlled by a view template) can't be changed - skip them
                }
                t.Commit();
            }
            return Result.Succeeded;
        }

        // our colour filters: every "CTF ..." filter except Rejected (rejected members stay hidden)
        static List<ElementId> ColourFilters(Document doc) =>
            new FilteredElementCollector(doc).OfClass(typeof(ParameterFilterElement))
                .Where(f => f.Name.StartsWith("CTF ") && f.Name != "CTF Rejected")
                .Select(f => f.Id).ToList();
    }
}