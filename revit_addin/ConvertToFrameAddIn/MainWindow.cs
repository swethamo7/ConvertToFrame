using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ConvertToFrameAddIn
{
    public class MainWindow : Form
    {
        public static readonly string Root = FindRoot();

        // the project folder: written in root.txt next to the add-in, or the first parent folder with settings.json
        static string FindRoot()
        {
            string dllDir = Path.GetDirectoryName(typeof(MainWindow).Assembly.Location);
            string note = Path.Combine(dllDir, "root.txt");
            if (File.Exists(note))
                return File.ReadAllText(note).Trim();
            for (var d = new DirectoryInfo(dllDir); d != null; d = d.Parent)
                if (File.Exists(Path.Combine(d.FullName, "settings.json")))
                    return d.FullName;
            return @"C:\ConvertToFrame";   // last resort 
        }
        static string SettingsPath => Path.Combine(Root, "settings.json");
        static string OutDir => Path.Combine(Root, "data", "output");
        static string PythonExe => Path.Combine(Root, ".venv", "Scripts", "python.exe");

        static readonly string[] FloorNames = { "Ground Floor", "First Floor", "Second Floor", "Third Floor", "Fourth Floor" };
        static string FloorName(int i) => i < FloorNames.Length ? FloorNames[i] : $"Floor {i}";

        readonly NumericUpDown storeys = Num(1, 10, 1), floorH = Num(2400, 6000, 100), maxSpan = Num(2000, 10000, 100);
        readonly NumericUpDown colB = Num(150, 1000, 25), colH = Num(150, 1000, 25);
        readonly NumericUpDown beamB = Num(150, 600, 5), beamH = Num(200, 1200, 25), slabT = Num(100, 300, 5);
        readonly NumericUpDown pbB = Num(150, 600, 5), pbH = Num(200, 1200, 25), gsT = Num(75, 300, 5);
        readonly CheckBox sameForAll = new CheckBox { Text = "Use the Ground Floor plan for all floors", AutoSize = true };
        readonly Panel floorsPanel = new Panel { AutoScroll = true, BorderStyle = BorderStyle.FixedSingle };
        readonly List<(TextBox Path, ComboBox Units)> rows = new List<(TextBox, ComboBox)>();
        readonly List<(string Dxf, string Units)> floorData = new List<(string, string)>();

        readonly Button runButton = new Button { Text = "Run analysis" };
        readonly Button sizesButton = new Button { Text = "Edit sizes...", Enabled = false };
        readonly Button buildButton = new Button { Text = "Build in Revit", Enabled = false };
        readonly CheckBox plinthBox = new CheckBox { Text = "Plinth beams", AutoSize = true };
        readonly CheckBox groundSlabBox = new CheckBox { Text = "Ground slab (on grade)", AutoSize = true };
        readonly ComboBox previewBox = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList };
        string leftPic = "columns_check.png", rightPic = "beams_slabs_check.png";
        readonly Label status = new Label();
        readonly PictureBox pic1 = Pic(), pic2 = Pic();
        readonly TextBox log = new TextBox { Multiline = true, ScrollBars = ScrollBars.Vertical, ReadOnly = true };
        readonly Button logButton = new Button { Text = "Full log", Enabled = false };
        static string LogPath => Path.Combine(OutDir, "run_log.txt");

        static NumericUpDown Num(int min, int max, int step) =>
            new NumericUpDown { Minimum = min, Maximum = max, Increment = step };
        static PictureBox Pic() =>
            new PictureBox { SizeMode = PictureBoxSizeMode.Zoom, BorderStyle = BorderStyle.FixedSingle, Cursor = Cursors.Hand };

        public MainWindow()
        {
            Text = "Convert to Frame - floor plan to structural model";
            Font = new Font("Segoe UI", 9);
            Size = new Size(1150, 900);
            StartPosition = FormStartPosition.CenterScreen;
            log.Font = new Font("Consolas", 8);

            int y = 12;
            AddLabel("1. Building", 15, y, true);
            y += 25;
            plinthBox.Location = new Point(740, y + 3);
            groundSlabBox.Location = new Point(860, y + 3);
            Controls.AddRange(new Control[] { plinthBox, groundSlabBox });
            y = Row(y, ("Storeys", storeys), ("Floor height (mm)", floorH), ("Max beam span (mm)", maxSpan));

            AddLabel("2. Floor plans (one DXF per floor, all drawn at the same coordinates)", 15, y, true);
            y += 25;
            sameForAll.Location = new Point(15, y);
            Controls.Add(sameForAll);
            y += 25;
            floorsPanel.SetBounds(15, y, 1100, 120);
            Controls.Add(floorsPanel);
            y += 130;

            AddLabel("3. Default sizes (mm)", 15, y, true);
            y += 25;
            y = Row(y, ("Column b", colB), ("Column h", colH), ("Beam b", beamB), ("Beam h", beamH), ("Slab thickness", slabT));
            y = Row(y, ("Plinth beam b", pbB), ("Plinth beam h", pbH), ("Ground slab thickness", gsT));

            runButton.SetBounds(15, y, 140, 32);
            runButton.Click += async (s, e) => await RunAnalysis();
            sizesButton.SetBounds(165, y, 140, 32);
            sizesButton.Click += async (s, e) => await EditSizes();
            buildButton.SetBounds(315, y, 140, 32);
            buildButton.Click += (s, e) => { DialogResult = DialogResult.OK; Close(); };
            status.SetBounds(470, y + 7, 380, 25);
            status.AutoEllipsis = true;
            AddLabel("Preview:", 860, y + 7);
            previewBox.SetBounds(920, y + 3, 195, 25);
            previewBox.SelectedIndexChanged += (s, e) => ShowPreview();
            Controls.Add(previewBox);
            Controls.AddRange(new Control[] { runButton, sizesButton, buildButton, status });
            y += 45;

            pic1.SetBounds(15, y, 545, 345);
            pic2.SetBounds(570, y, 545, 345);
            log.SetBounds(15, y + 355, 980, 95);
            logButton.SetBounds(1005, y + 355, 110, 32);
            logButton.Click += (s, e) => { if (File.Exists(LogPath)) Process.Start("notepad.exe", LogPath); };
            Controls.AddRange(new Control[] { pic1, pic2, log, logButton });
            pic1.Click += (s, e) => OpenPicture(leftPic);
            pic2.Click += (s, e) => OpenPicture(rightPic);

            LoadSettings();
            BuildFloorRows();
            storeys.ValueChanged += (s, e) => BuildFloorRows();
            sameForAll.CheckedChanged += (s, e) => BuildFloorRows();
            plinthBox.CheckedChanged += (s, e) => pbB.Enabled = pbH.Enabled = plinthBox.Checked;
            groundSlabBox.CheckedChanged += (s, e) => gsT.Enabled = groundSlabBox.Checked;
            pbB.Enabled = pbH.Enabled = plinthBox.Checked;
            gsT.Enabled = groundSlabBox.Checked;
        }

        // ---------- layout helpers ----------
        Label AddLabel(string text, int x, int y, bool bold = false)
        {
            var l = new Label { Text = text, AutoSize = true, Location = new Point(x, y) };
            if (bold) l.Font = new Font(Font, FontStyle.Bold);
            Controls.Add(l);
            return l;
        }

        int Row(int y, params (string Text, NumericUpDown Box)[] items)
        {
            int x = 15;
            foreach (var (text, box) in items)
            {
                AddLabel(text, x, y + 3);
                x += TextRenderer.MeasureText(text, Font).Width + 8;
                box.SetBounds(x, y, 90, 25);
                Controls.Add(box);
                x += 110;
            }
            return y + 35;
        }

        // one row per storey: name, DXF path, Browse, units
        void BuildFloorRows()
        {
            for (int i = 0; i < rows.Count && i < floorData.Count; i++)
                floorData[i] = (rows[i].Path.Text, (string)rows[i].Units.SelectedItem ?? "auto");

            int n = (int)storeys.Value;
            while (floorData.Count < n)
                floorData.Add(floorData.Count > 0 ? floorData[floorData.Count - 1] : ("", "auto"));

            floorsPanel.Controls.Clear();
            rows.Clear();
            for (int i = 0; i < n; i++)
            {
                int y = 6 + i * 32;
                var lbl = new Label { Text = FloorName(i), Location = new Point(8, y + 4), Size = new Size(110, 20) };
                var box = new TextBox { Location = new Point(120, y), Width = 640, Text = floorData[i].Dxf };
                var browse = new Button { Text = "Browse...", Location = new Point(770, y - 1), Size = new Size(90, 27) };
                var unitLbl = new Label { Text = "Units", AutoSize = true, Location = new Point(875, y + 4) };
                var units = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Location = new Point(920, y), Width = 80 };
                units.Items.AddRange(new object[] { "auto", "mm", "cm", "m", "in", "ft" });
                units.SelectedItem = floorData[i].Units;
                if (units.SelectedIndex < 0) units.SelectedItem = "auto";
                browse.Click += (s, e) => Browse(box);

                bool enabled = i == 0 || !sameForAll.Checked;
                box.Enabled = browse.Enabled = units.Enabled = enabled;
                floorsPanel.Controls.AddRange(new Control[] { lbl, box, browse, unitLbl, units });
                rows.Add((box, units));
            }
        }

        // ---------- settings.json ----------
        void LoadSettings()
        {
            JsonNode s = JsonNode.Parse(File.ReadAllText(SettingsPath));
            var floors = s["floors"]?.AsArray();
            if (floors != null && floors.Count > 0)
                foreach (JsonNode f in floors)
                    floorData.Add(((string)f["dxf"] ?? "", (string)f["units"] ?? "auto"));
            else
                floorData.Add(((string)s["input_dxf"] ?? "", (string)s["dxf_units"] ?? "auto"));
            sameForAll.Checked = (bool?)s["same_plan_all_floors"] ?? (floors == null || floors.Count <= 1);
            plinthBox.Checked = (bool?)s["plinth_beams"] ?? true;
            groundSlabBox.Checked = (bool?)s["ground_slab"] ?? false;

            Set(storeys, s["storeys"]); Set(floorH, s["floor_height"]); Set(maxSpan, s["max_span"]);
            Set(colB, s["column_width"]); Set(colH, s["column_depth"]);
            Set(beamB, s["beam_width"]); Set(beamH, s["beam_depth"]); Set(slabT, s["slab_thickness"]);
            Set(pbB, s["plinth_beam_width"]); Set(pbH, s["plinth_beam_depth"]); Set(gsT, s["ground_slab_thickness"]);
        }

        static void Set(NumericUpDown box, JsonNode v)
        {
            if (v == null) return;
            decimal d = (decimal)v.GetValue<double>();
            box.Value = Math.Max(box.Minimum, Math.Min(box.Maximum, d));
        }

        void SaveSettings()
        {
            JsonNode s = JsonNode.Parse(File.ReadAllText(SettingsPath));
            var floors = new JsonArray();
            for (int i = 0; i < rows.Count; i++)
            {
                var (box, units) = rows[sameForAll.Checked ? 0 : i];
                floors.Add(new JsonObject
                {
                    ["dxf"] = box.Text.Replace("\\", "/"),
                    ["units"] = (string)units.SelectedItem ?? "auto"
                });
            }
            s["floors"] = floors;
            s["same_plan_all_floors"] = sameForAll.Checked;
            s["plinth_beams"] = plinthBox.Checked;
            s["ground_slab"] = groundSlabBox.Checked;
            s["input_dxf"] = rows[0].Path.Text.Replace("\\", "/");
            s["dxf_units"] = (string)rows[0].Units.SelectedItem ?? "auto";
            s["storeys"] = rows.Count;
            s["floor_height"] = (int)floorH.Value;
            s["max_span"] = (int)maxSpan.Value;
            s["column_width"] = (int)colB.Value;
            s["column_depth"] = (int)colH.Value;
            s["beam_width"] = (int)beamB.Value;
            s["beam_depth"] = (int)beamH.Value;
            s["slab_thickness"] = (int)slabT.Value;
            s["plinth_beam_width"] = (int)pbB.Value;
            s["plinth_beam_depth"] = (int)pbH.Value;
            s["ground_slab_thickness"] = (int)gsT.Value;
            s["overrides"] = JsonNode.Parse("{\"columns\": [], \"beams\": [], \"slabs\": []}");   // fresh start
            File.WriteAllText(SettingsPath, s.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
        }

        // ---------- buttons ----------
        void Browse(TextBox target)
        {
            using var dlg = new OpenFileDialog
            {
                Filter = "AutoCAD DXF (*.dxf)|*.dxf",
                InitialDirectory = Path.Combine(Root, "data", "input")
            };
            if (dlg.ShowDialog(this) == DialogResult.OK)
                target.Text = dlg.FileName;
        }

        async Task RunAnalysis()
        {
            int needed = sameForAll.Checked ? 1 : rows.Count;
            for (int i = 0; i < needed; i++)
            {
                string t = rows[i].Path.Text;
                string full = Path.IsPathRooted(t) ? t : Path.Combine(Root, t);
                if (!File.Exists(full)) { status.Text = $"Please choose a DXF for the {FloorName(i)}."; return; }
            }
            if (!File.Exists(PythonExe)) { status.Text = "Python not found at " + PythonExe; return; }

            try { SaveSettings(); }
            catch (Exception ex)
            {
                status.Text = "settings.json could not be read - fix the typing mistake and try again.";
                log.Text = ex.Message;
                return;
            }
            runButton.Enabled = sizesButton.Enabled = buildButton.Enabled = false;
            status.Text = "Reading the drawings and placing the structure... (a few seconds per floor)";
            pic1.Image = null;
            pic2.Image = null;   // let go of the old pictures so Python can overwrite them

            var (code, output) = await Task.Run(() => RunPython(@"python\run_all.py"));
            ShowLog(output, code != 0 || output.Contains("STOPPED"));
            runButton.Enabled = true;

            if (code != 0 || output.Contains("STOPPED"))
            {
                status.Text = FirstProblem(output) ?? "Something went wrong - see the details at the bottom.";
                return;
            }
            status.Text = "Done. Check the pictures, then click 'Build in Revit'.";
            FillPreviewList();
            buildButton.Enabled = true;
            sizesButton.Enabled = true;
        }

        async Task EditSizes()
        {
            int custom;
            using (var w = new PlanEditor())
            {
                if (w.ShowDialog(this) != DialogResult.OK)
                    return;
                custom = w.CustomCount;
            }

            status.Text = "Applying sizes...";
            runButton.Enabled = sizesButton.Enabled = buildButton.Enabled = false;
            var (code, output) = await Task.Run(() => RunPython(@"python\make_proposal.py"));
            ShowLog(output, code != 0);
            runButton.Enabled = sizesButton.Enabled = true;

            if (code != 0)
            {
                status.Text = "Something went wrong - see the details at the bottom.";
                return;
            }
            status.Text = $"Sizes applied: {custom} member(s) with custom sizes. Click 'Build in Revit'.";
            buildButton.Enabled = true;
        }

        // save the full output, then show either the short summary or (if it failed) everything
        void ShowLog(string output, bool failed)
        {
            output = output.Replace("\r\n", "\n");
            try
            {
                Directory.CreateDirectory(OutDir);
                File.WriteAllText(LogPath, output.Replace("\n", "\r\n"));
                logButton.Enabled = true;
            }
            catch { }   // if the log can't be saved, the box still shows the text
            if (!failed)
            {
                log.Text = Summary(output).Replace("\n", "\r\n");
                return;
            }
            var problems = new StringBuilder();
            foreach (string line in output.Split('\n'))
                if (line.StartsWith("PROBLEM:"))
                    problems.AppendLine(line);
            if (problems.Length > 0)
                log.Text = (problems + "\nClick 'Full log' for all the details.").Replace("\n", "\r\n");
            else
            {
                log.Text = output.Replace("\n", "\r\n");
                log.SelectionStart = log.Text.Length;
                log.ScrollToCaret();                   // no plain message: jump to the error
            }
        }

        // the first "PROBLEM:" line, for the status bar
        static string FirstProblem(string output)
        {
            foreach (string line in output.Replace("\r", "").Split('\n'))
                if (line.StartsWith("PROBLEM:"))
                    return line.Substring(8).Trim();
            return null;
        }

        // keep only the final counts (the make_proposal part), plus a hint
        static string Summary(string output)
        {
            var sb = new StringBuilder();
            bool on = !output.Contains("===== make_proposal.py");   // Edit sizes runs make_proposal on its own
            foreach (string line in output.Split('\n'))
            {
                if (line.StartsWith("===== make_proposal.py")) { on = true; continue; }
                if (line.StartsWith("=====")) on = false;
                if (on && line.Trim().Length > 0 && !line.StartsWith("Saved:") && !line.StartsWith("All steps finished"))
                    sb.AppendLine(line);
            }
            sb.AppendLine("Flagged members are coloured in Revit: select one and click Explain to see why. 'Full log' shows every detail.");
            return sb.ToString();
        }

        class PreviewItem { public int Level; public string Text; public override string ToString() => Text; }

        void FillPreviewList()
        {
            previewBox.Items.Clear();
            int n = rows.Count;
            for (int k = 0; k <= n; k++)
            {
                if (!Directory.Exists(Path.Combine(OutDir, $"level_{k}")))
                    continue;
                string text = k == n ? "Roof" : (k == 0 ? "Ground Floor (plinth)" : FloorName(k));
                previewBox.Items.Add(new PreviewItem { Level = k, Text = text });
            }
            if (previewBox.Items.Count > 0)   // start on the first suspended floor
                previewBox.SelectedIndex = previewBox.Items.Count > 1 && ((PreviewItem)previewBox.Items[0]).Level == 0 ? 1 : 0;
            ShowPreview();
        }

        void ShowPreview()
        {
            if (previewBox.SelectedItem is not PreviewItem item)
                return;
            int floor = Math.Min(item.Level, rows.Count - 1);     // the Roof shows the top floor's columns
            leftPic = $"floor_{floor}/columns_final.png";
            rightPic = $"level_{item.Level}/beams_slabs_check.png";
            pic1.Image = LoadImage(Path.Combine(OutDir, leftPic));
            pic2.Image = LoadImage(Path.Combine(OutDir, rightPic));
        }

        // open a copy in the Windows picture viewer (so the original file is never locked)
        static void OpenPicture(string name)
        {
            string src = Path.Combine(OutDir, name);
            if (!File.Exists(src)) return;
            string copy = Path.Combine(Path.GetTempPath(), $"Convert to Frame_{DateTime.Now:HHmmss}_{name.Replace('/', '_')}");
            File.Copy(src, copy, true);
            Process.Start(new ProcessStartInfo(copy) { UseShellExecute = true });
        }

        // copy the picture into memory, so the file is not locked
        static Image LoadImage(string path) =>
            File.Exists(path) ? Image.FromStream(new MemoryStream(File.ReadAllBytes(path))) : null;

        public static (int, string) RunPython(string script)
        {
            var psi = new ProcessStartInfo(PythonExe, script)
            {
                WorkingDirectory = Root,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8
            };
            psi.Environment["MPLBACKEND"] = "Agg";
            psi.Environment["PYTHONIOENCODING"] = "utf-8";
            using var p = Process.Start(psi);
            var err = p.StandardError.ReadToEndAsync();
            string outText = p.StandardOutput.ReadToEnd();
            p.WaitForExit();
            return (p.ExitCode, outText + err.Result);
        }
    }
}