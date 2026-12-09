using System;
using System.IO;
using System.Reflection;
using System.Windows.Media.Imaging;
using Autodesk.Revit.UI;

namespace ConvertToFrameAddIn
{
    public class App : IExternalApplication
    {
        public Result OnStartup(UIControlledApplication app)
        {
            string tab = "Convert to Frame";
            app.CreateRibbonTab(tab);
            string dll = Assembly.GetExecutingAssembly().Location;

            RibbonPanel model = app.CreateRibbonPanel(tab, "Model");
            model.AddItem(Button("ctfOpen", "Convert", "convert", dll, typeof(OpenCommand),
                "Load the floor plans, set sizes, run the analysis and build the structure."));
            model.AddItem(Button("ctfRecheck", "Re-check", "recheck", dll, typeof(RecheckCommand),
                "Check members you moved or edited against openings, stairs and spans."));

            RibbonPanel review = app.CreateRibbonPanel(tab, "Review");
            review.AddItem(Button("ctfApprove", "Approve", "approve", dll, typeof(ApproveCommand),
                "Mark the selected members as approved."));
            review.AddItem(Button("ctfReject", "Reject", "reject", dll, typeof(RejectCommand),
                "Mark the selected members as rejected (they are hidden)."));
            review.AddItem(Button("ctfExplain", "Explain", "explain", dll, typeof(ExplainCommand),
                "Show why the selected members were flagged."));
            review.AddItem(Button("ctfColours", "On/Off\nShade", "colours", dll, typeof(ColoursCommand),
                "Turn the status shading on or off in all views (rejected members stay hidden)."));

            RibbonPanel output = app.CreateRibbonPanel(tab, "Output");
            output.AddItem(Button("ctfReport", "Report", "report", dll, typeof(ReportCommand),
                "Create the column, beam and slab schedules and the summary text file."));

            return Result.Succeeded;
        }

        public Result OnShutdown(UIControlledApplication app)
        {
            return Result.Succeeded;
        }

        // one big button: label, icon, the command it runs, and a tooltip
        static PushButtonData Button(string name, string text, string icon, string dll, Type command, string tip)
        {
            return new PushButtonData(name, text, dll, command.FullName)
            {
                ToolTip = tip,
                LargeImage = Icon(icon, 32),
                Image = Icon(icon, 16)
            };
        }

        // load <project folder>\icons\<name>_<size>.png (no picture if the file is missing)
        static BitmapImage Icon(string name, int size)
        {
            string path = Path.Combine(MainWindow.Root, "icons", $"{name}_{size}.png");
            return File.Exists(path) ? new BitmapImage(new Uri(path)) : null;
        }
    }
}