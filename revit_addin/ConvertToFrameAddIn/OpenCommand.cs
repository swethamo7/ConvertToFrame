using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace ConvertToFrameAddIn
{
    [Transaction(TransactionMode.Manual)]
    public class OpenCommand : IExternalCommand
    {
        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
        {
            // make Revit the owner, so the window stays in front of it
            var owner = new System.Windows.Forms.NativeWindow();
            owner.AssignHandle(commandData.Application.MainWindowHandle);
            try
            {
                using (var win = new MainWindow())
                {
                    if (win.ShowDialog(owner) != System.Windows.Forms.DialogResult.OK)
                        return Result.Cancelled;
                }
            }
            finally
            {
                owner.ReleaseHandle();
            }

            // the user clicked "Build in Revit": reuse the existing build command
            return new BuildCommand().Execute(commandData, ref message, elements);
        }
    }
}