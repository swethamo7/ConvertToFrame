using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows.Forms;

namespace ConvertToFrameAddIn
{
    public class PlanEditor : Form
    {
        static string OutDir => Path.Combine(MainWindow.Root, "data", "output");
        static string SettingsPath => Path.Combine(MainWindow.Root, "settings.json");

        class Col { public string Id, Grid; public double X, Y, Rot; }
        class Beam { public string Id, Grid; public double X1, Y1, X2, Y2, Len; }
        class Slab { public string Id, Name; public double X1, Y1, X2, Y2; }
        class Wall { public double X1, Y1, X2, Y2; }
        class FloorItem { public int Index; public string Text; public override string ToString() => Text; }

        // a drawing surface that doesn't flicker and can receive the mouse wheel
        class Canvas : UserControl
        {
            public Canvas() { DoubleBuffered = true; ResizeRedraw = true; BackColor = Color.White; }
        }

        // ---------- the building, floor by floor and level by level ----------
        readonly List<string> levelNames = new();                     // 0 = Ground Floor ... last = Roof
        readonly List<List<Col>> floorCols = new();                   // columns of each floor (storey)
        readonly List<List<Wall>> floorWalls = new();                 // walls of each floor
        readonly Dictionary<int, List<Beam>> levelBeams = new();      // beams of each level
        readonly Dictionary<int, List<Slab>> levelSlabs = new();      // slabs of each level

        JsonNode settings;
        double defCW, defCD, defBW, defBD, defT, plinthBW, plinthBD, groundT;
        public int CustomCount { get; private set; }

        // sizes chosen by the user
        readonly Dictionary<string, (double W, double D)> colAll = new();                  // column, all floors
        readonly Dictionary<(string, string), (double W, double D)> colFloor = new();      // column, one floor
        readonly Dictionary<(int, string), (double W, double D)> beamSize = new();         // (level, beam id)
        readonly Dictionary<(int, string), double> slabT = new();                          // (level, slab id)

        readonly Canvas canvas = new Canvas { Dock = DockStyle.Fill };
        readonly RadioButton rCol = new RadioButton { Text = "Columns", Checked = true, AutoSize = true };
        readonly RadioButton rBeam = new RadioButton { Text = "Beams", AutoSize = true };
        readonly RadioButton rSlab = new RadioButton { Text = "Slabs", AutoSize = true };
        readonly ComboBox floorBox = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList };
        readonly CheckBox allFloors = new CheckBox { Text = "All floors", Checked = true, AutoSize = true };

        // view: screen x = (world x - ox) * scale ; screen y is flipped
        double scale = 0.05, ox, oy;
        Point downAt;
        double downOx, downOy;
        bool mouseDown;

        public PlanEditor()
        {
            Text = "Convert to Frame - edit member sizes on the plan";
            Font = new Font("Segoe UI", 9);
            Size = new Size(1100, 800);
            StartPosition = FormStartPosition.CenterParent;

            var top = new Panel { Dock = DockStyle.Top, Height = 45 };
            var editLabel = new Label { Text = "Edit:", AutoSize = true, Location = new Point(10, 14) };
            rCol.Location = new Point(50, 12);
            rBeam.Location = new Point(135, 12);
            rSlab.Location = new Point(210, 12);
            var floorLabel = new Label { Text = "Floor:", AutoSize = true, Location = new Point(285, 14) };
            floorBox.SetBounds(330, 10, 230, 25);
            allFloors.Location = new Point(570, 12);
            var fit = new Button { Text = "Fit view", Location = new Point(670, 8), Size = new Size(80, 28) };
            var apply = new Button { Text = "Apply sizes", Location = new Point(880, 8), Size = new Size(100, 28) };
            var cancel = new Button
            {
                Text = "Cancel",
                Location = new Point(988, 8),
                Size = new Size(80, 28),
                DialogResult = DialogResult.Cancel
            };
            top.Controls.AddRange(new Control[] { editLabel, rCol, rBeam, rSlab, floorLabel, floorBox, allFloors, fit, apply, cancel });

            var info = new Label
            {
                Dock = DockStyle.Bottom,
                Height = 26,
                Padding = new Padding(8, 5, 0, 0),
                Text = "Click a member to change its size.  Scroll = zoom, drag = move.  Purple = not the default size.  " +
                       "'All floors' = the same member on every floor (the plinth level is always separate)."
            };

            Controls.Add(canvas);
            Controls.Add(top);
            Controls.Add(info);
            canvas.BringToFront();
            CancelButton = cancel;

            rCol.CheckedChanged += (s, e) => { if (rCol.Checked) RefreshFloors(); };
            rBeam.CheckedChanged += (s, e) => { if (rBeam.Checked) RefreshFloors(); };
            rSlab.CheckedChanged += (s, e) => { if (rSlab.Checked) RefreshFloors(); };
            floorBox.SelectedIndexChanged += (s, e) => canvas.Invalidate();
            fit.Click += (s, e) => FitView();
            apply.Click += (s, e) => { SaveSizes(); DialogResult = DialogResult.OK; Close(); };
            Shown += (s, e) => FitView();

            canvas.Paint += OnPaintCanvas;
            canvas.MouseEnter += (s, e) => canvas.Focus();
            canvas.MouseDown += (s, e) => { mouseDown = true; downAt = e.Location; downOx = ox; downOy = oy; };
            canvas.MouseMove += (s, e) =>
            {
                if (!mouseDown) return;
                ox = downOx - (e.X - downAt.X) / scale;
                oy = downOy + (e.Y - downAt.Y) / scale;
                canvas.Invalidate();
            };
            canvas.MouseUp += (s, e) =>
            {
                mouseDown = false;
                bool isClick = Math.Abs(e.X - downAt.X) + Math.Abs(e.Y - downAt.Y) < 4;
                if (isClick && e.Button == MouseButtons.Left)
                    EditAt(e.Location);
            };
            canvas.MouseWheel += (s, e) =>
            {
                double wx = ox + e.X / scale, wy = oy + (canvas.Height - e.Y) / scale;
                scale *= e.Delta > 0 ? 1.2 : 1 / 1.2;
                ox = wx - e.X / scale;
                oy = wy - (canvas.Height - e.Y) / scale;
                canvas.Invalidate();
            };

            LoadData();
            RefreshFloors();
        }

        // ---------- which floor / level is shown ----------
        int Sel => floorBox.SelectedItem is FloorItem f ? f.Index : 0;

        // columns mode: Sel = storey. beams/slabs mode: Sel = level.
        int FloorForView => rCol.Checked ? Sel : Math.Max(0, Math.Min(Sel - 1, floorCols.Count - 1));
        int LevelForView => rCol.Checked ? Sel + 1 : Sel;
        List<Beam> ViewBeams => levelBeams.TryGetValue(LevelForView, out var b) ? b : new List<Beam>();
        List<Slab> ViewSlabs => levelSlabs.TryGetValue(LevelForView, out var s) ? s : new List<Slab>();

        void RefreshFloors()
        {
            int keep = floorBox.SelectedItem is FloorItem fi ? fi.Index : -1;
            floorBox.Items.Clear();
            if (rCol.Checked)
            {
                for (int i = 0; i < floorCols.Count; i++)
                    floorBox.Items.Add(new FloorItem { Index = i, Text = $"{levelNames[i]} to {levelNames[i + 1]}" });
            }
            else
            {
                foreach (int k in levelBeams.Keys.OrderBy(x => x))
                    floorBox.Items.Add(new FloorItem { Index = k, Text = k == 0 ? "Ground Floor (plinth)" : levelNames[k] });
            }
            var items = floorBox.Items.Cast<FloorItem>().ToList();
            int idx = items.FindIndex(f => f.Index == keep);
            if (idx < 0) idx = Math.Max(0, items.FindIndex(f => f.Index == 1));
            if (items.Count > 0) floorBox.SelectedIndex = idx;
            canvas.Invalidate();
        }

        // ---------- sizes ----------
        (double W, double D) ColSize(string id, int storey) =>
            colFloor.TryGetValue((id, levelNames[storey]), out var f) ? f : colAll.TryGetValue(id, out var a) ? a : (defCW, defCD);

        (double W, double D) BeamDefault(int k) => k == 0 ? (plinthBW, plinthBD) : (defBW, defBD);
        double SlabDefault(int k) => k == 0 ? groundT : defT;

        (double W, double D) BeamSizeOf(int k, string id) =>
            beamSize.TryGetValue((k, id), out var v) ? v : BeamDefault(k);

        double SlabTOf(int k, string id) =>
            slabT.TryGetValue((k, id), out var v) ? v : SlabDefault(k);

        // ---------- reading the files ----------
        static JsonArray ReadArr(string path) => JsonNode.Parse(File.ReadAllText(path)).AsArray();
        static double V(JsonNode n) => n == null ? 0 : n.GetValue<double>();

        static void ReadRules(JsonNode rules, IEnumerable<string> allIds, Action<string, string, JsonNode> apply)
        {
            if (rules == null) return;
            foreach (JsonNode r in rules.AsArray())
            {
                var ids = r["ids"] != null ? r["ids"].AsArray().Select(x => (string)x).ToList() : allIds.ToList();
                var lvls = r["levels"] != null ? r["levels"].AsArray().Select(x => (string)x).ToList() : new List<string> { null };
                foreach (var id in ids)
                    foreach (var lv in lvls)
                        apply(id, lv, r);
            }
        }

        static void ApplyPair(Dictionary<string, (double W, double D)> all, Dictionary<(string, string), (double W, double D)> floor,
                              (double W, double D) def, string id, string lv, JsonNode r)
        {
            (double W, double D) baseVal = all.TryGetValue(id, out var a) ? a : def;
            (double W, double D) cur = lv != null && floor.TryGetValue((id, lv), out var f) ? f : baseVal;
            (double W, double D) v = (r["width"] != null ? V(r["width"]) : cur.W, r["depth"] != null ? V(r["depth"]) : cur.D);
            if (lv == null) all[id] = v;
            else floor[(id, lv)] = v;
        }

        // which (level, id) pairs a beam/slab rule applies to
        IEnumerable<(int, string)> Targets(JsonNode r, Dictionary<int, HashSet<string>> idsByLevel)
        {
            var ids = r["ids"]?.AsArray().Select(x => (string)x).ToList();
            var lvls = r["levels"]?.AsArray().Select(x => levelNames.IndexOf((string)x)).ToList();
            foreach (var kv in idsByLevel)
            {
                if (lvls != null && !lvls.Contains(kv.Key)) continue;
                foreach (string id in ids ?? kv.Value.ToList())
                    if (kv.Value.Contains(id))
                        yield return (kv.Key, id);
            }
        }

        void LoadData()
        {
            settings = JsonNode.Parse(File.ReadAllText(SettingsPath));
            defCW = V(settings["column_width"]); defCD = V(settings["column_depth"]);
            defBW = V(settings["beam_width"]); defBD = V(settings["beam_depth"]);
            defT = V(settings["slab_thickness"]);
            plinthBW = V(settings["plinth_beam_width"] ?? settings["beam_width"]);
            plinthBD = V(settings["plinth_beam_depth"] ?? settings["beam_depth"]);
            groundT = V(settings["ground_slab_thickness"] ?? settings["slab_thickness"]);

            foreach (JsonNode l in JsonNode.Parse(File.ReadAllText(Path.Combine(OutDir, "proposal.json")))["levels"].AsArray())
                levelNames.Add((string)l["name"]);
            int floors = levelNames.Count - 1;

            for (int i = 0; i < floors; i++)
            {
                string d = Path.Combine(OutDir, $"floor_{i}");
                floorCols.Add(ReadArr(Path.Combine(d, "columns_final.json")).Select(x => new Col
                {
                    Id = (string)x["id"],
                    Grid = (string)x["grid"],
                    X = V(x["x"]),
                    Y = V(x["y"]),
                    Rot = V(x["rotation"])
                }).ToList());
                floorWalls.Add(ReadArr(Path.Combine(d, "walls_joined.json")).Select(x => new Wall
                {
                    X1 = V(x["x1"]),
                    Y1 = V(x["y1"]),
                    X2 = V(x["x2"]),
                    Y2 = V(x["y2"])
                }).ToList());
            }
            for (int k = 0; k <= floors; k++)
            {
                string d = Path.Combine(OutDir, $"level_{k}");
                if (!Directory.Exists(d)) continue;
                levelBeams[k] = ReadArr(Path.Combine(d, "beams.json")).Select(x => new Beam
                {
                    Id = (string)x["id"],
                    Grid = (string)x["grid"],
                    X1 = V(x["x1"]),
                    Y1 = V(x["y1"]),
                    X2 = V(x["x2"]),
                    Y2 = V(x["y2"]),
                    Len = V(x["length"])
                }).ToList();
                levelSlabs[k] = ReadArr(Path.Combine(d, "slabs.json")).Select(x => new Slab
                {
                    Id = (string)x["id"],
                    Name = (string)x["name"],
                    X1 = V(x["xmin"]),
                    Y1 = V(x["ymin"]),
                    X2 = V(x["xmax"]),
                    Y2 = V(x["ymax"])
                }).ToList();
            }

            // existing overrides
            var ov = settings["overrides"];
            ReadRules(ov?["columns"], floorCols.SelectMany(f => f).Select(c => c.Id).Distinct(),
                      (id, lv, r) => ApplyPair(colAll, colFloor, (defCW, defCD), id, lv, r));

            var beamIds = levelBeams.ToDictionary(x => x.Key, x => x.Value.Select(b => b.Id).ToHashSet());
            foreach (JsonNode r in ov?["beams"]?.AsArray() ?? new JsonArray())
                foreach (var (k, id) in Targets(r, beamIds))
                {
                    var cur = BeamSizeOf(k, id);
                    beamSize[(k, id)] = (r["width"] != null ? V(r["width"]) : cur.W, r["depth"] != null ? V(r["depth"]) : cur.D);
                }

            var slabIds = levelSlabs.ToDictionary(x => x.Key, x => x.Value.Select(s => s.Id).ToHashSet());
            foreach (JsonNode r in ov?["slabs"]?.AsArray() ?? new JsonArray())
                foreach (var (k, id) in Targets(r, slabIds))
                    if (r["thickness"] != null)
                        slabT[(k, id)] = V(r["thickness"]);
        }

        // ---------- drawing ----------
        PointF P(double wx, double wy) =>
            new PointF((float)((wx - ox) * scale), (float)(canvas.Height - (wy - oy) * scale));

        RectangleF R(double x1, double y1, double x2, double y2, float min = 0)
        {
            PointF a = P(x1, y2), b = P(x2, y1);
            float w = Math.Max(b.X - a.X, min), h = Math.Max(b.Y - a.Y, min);
            return new RectangleF((a.X + b.X) / 2 - w / 2, (a.Y + b.Y) / 2 - h / 2, w, h);
        }

        (double hx, double hy) Half(Col c, int storey)
        {
            var (w, d) = ColSize(c.Id, storey);
            return c.Rot == 0 ? (d / 2, w / 2) : (w / 2, d / 2);
        }

        void DrawLabel(Graphics g, string text, PointF at, bool custom)
        {
            using var f = new Font("Segoe UI", 7.5f, custom ? FontStyle.Bold : FontStyle.Regular);
            SizeF sz = g.MeasureString(text, f);
            var r = new RectangleF(at.X - sz.Width / 2, at.Y - sz.Height / 2, sz.Width, sz.Height);
            g.FillRectangle(Brushes.White, r);
            g.DrawString(text, f, custom ? Brushes.Purple : Brushes.Black, r.Location);
        }

        void OnPaintCanvas(object sender, PaintEventArgs e)
        {
            if (floorCols.Count == 0) return;
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            int lv = LevelForView, fl = FloorForView;

            foreach (var s in ViewSlabs)
            {
                double t = SlabTOf(lv, s.Id);
                bool custom = t != SlabDefault(lv);
                var r = R(s.X1, s.Y1, s.X2, s.Y2);
                Color normal = lv == 0 ? Color.FromArgb(235, 235, 235) : Color.FromArgb(250, 245, 215);
                using var fill = new SolidBrush(custom && rSlab.Checked ? Color.FromArgb(230, 205, 255) : normal);
                g.FillRectangle(fill, r);
                g.DrawRectangle(Pens.Tan, r.X, r.Y, r.Width, r.Height);
                if (rSlab.Checked)
                    DrawLabel(g, $"{s.Id}\n{t:0}", new PointF(r.X + r.Width / 2, r.Y + r.Height / 2), custom);
            }

            using (var wallPen = new Pen(Color.LightGray, 3))
                foreach (var w in floorWalls[fl])
                    g.DrawLine(wallPen, P(w.X1, w.Y1), P(w.X2, w.Y2));

            foreach (var b in ViewBeams)
            {
                var (bw, bd) = BeamSizeOf(lv, b.Id);
                bool custom = (bw, bd) != BeamDefault(lv);
                using var pen = new Pen(custom && rBeam.Checked ? Color.Purple : Color.Navy, custom && rBeam.Checked ? 3 : 2);
                PointF a = P(b.X1, b.Y1), c = P(b.X2, b.Y2);
                g.DrawLine(pen, a, c);
                if (rBeam.Checked)
                    DrawLabel(g, $"{bw:0}x{bd:0}", new PointF((a.X + c.X) / 2, (a.Y + c.Y) / 2), custom);
            }

            foreach (var c in floorCols[fl])
            {
                var (cw, cd) = ColSize(c.Id, fl);
                bool custom = cw != defCW || cd != defCD;
                var (hx, hy) = Half(c, fl);
                var r = R(c.X - hx, c.Y - hy, c.X + hx, c.Y + hy, 4);
                g.FillRectangle(custom && rCol.Checked ? Brushes.Purple : Brushes.Black, r);
                if (rCol.Checked)
                    DrawLabel(g, $"{cw:0}x{cd:0}", new PointF(r.X + r.Width / 2, r.Y - 9), custom);
            }
        }

        void FitView()
        {
            var xs = floorWalls.SelectMany(f => f).SelectMany(w => new[] { w.X1, w.X2 }).ToList();
            var ys = floorWalls.SelectMany(f => f).SelectMany(w => new[] { w.Y1, w.Y2 }).ToList();
            if (xs.Count == 0 || canvas.Width == 0) return;
            double minX = xs.Min(), maxX = xs.Max(), minY = ys.Min(), maxY = ys.Max();
            scale = Math.Min(canvas.Width / (maxX - minX), canvas.Height / (maxY - minY)) * 0.9;
            ox = minX - (canvas.Width / scale - (maxX - minX)) / 2;
            oy = minY - (canvas.Height / scale - (maxY - minY)) / 2;
            canvas.Invalidate();
        }

        // ---------- clicking a member ----------
        static double DistToSeg(double px, double py, Beam b)
        {
            double dx = b.X2 - b.X1, dy = b.Y2 - b.Y1, len2 = dx * dx + dy * dy;
            double t = len2 == 0 ? 0 : Math.Clamp(((px - b.X1) * dx + (py - b.Y1) * dy) / len2, 0, 1);
            double cx = b.X1 + t * dx, cy = b.Y1 + t * dy;
            return Math.Sqrt((px - cx) * (px - cx) + (py - cy) * (py - cy));
        }

        static bool Near(double a, double b) => Math.Abs(a - b) < 1;
        static bool SameBeam(Beam a, Beam b) =>
            (Near(a.X1, b.X1) && Near(a.Y1, b.Y1) && Near(a.X2, b.X2) && Near(a.Y2, b.Y2)) ||
            (Near(a.X1, b.X2) && Near(a.Y1, b.Y2) && Near(a.X2, b.X1) && Near(a.Y2, b.Y1));
        static bool SameSlab(Slab a, Slab b) =>
            Near(a.X1, b.X1) && Near(a.Y1, b.Y1) && Near(a.X2, b.X2) && Near(a.Y2, b.Y2);

        object HitTest(Point p)
        {
            double wx = ox + p.X / scale, wy = oy + (canvas.Height - p.Y) / scale;
            double tol = 6 / scale;   // 6 pixels, in mm
            int fl = FloorForView;
            if (rCol.Checked)
                return floorCols[fl].FirstOrDefault(c =>
                {
                    var (hx, hy) = Half(c, fl);
                    return Math.Abs(wx - c.X) <= hx + tol && Math.Abs(wy - c.Y) <= hy + tol;
                });
            if (rBeam.Checked)
                return ViewBeams.Where(b => DistToSeg(wx, wy, b) <= tol)
                                .OrderBy(b => DistToSeg(wx, wy, b)).FirstOrDefault();
            return ViewSlabs.FirstOrDefault(s => wx >= s.X1 && wx <= s.X2 && wy >= s.Y1 && wy <= s.Y2);
        }

        void EditAt(Point p)
        {
            string here = floorBox.SelectedItem?.ToString() ?? "";
            int lv = LevelForView;
            bool allLevels = allFloors.Checked && lv != 0;   // the plinth level is always separate

            switch (HitTest(p))
            {
                case Col c:
                    {
                        var (w, d) = ColSize(c.Id, Sel);
                        var v = Ask($"Column {c.Id} (grid {c.Grid}) - {(allFloors.Checked ? "all floors" : here)}",
                                    ("Width b (mm)", w), ("Depth h (mm)", d));
                        if (v == null) break;
                        if (allFloors.Checked)
                        {
                            colAll[c.Id] = (v[0], v[1]);
                            foreach (var k in colFloor.Keys.Where(k => k.Item1 == c.Id).ToList())
                                colFloor.Remove(k);
                        }
                        else
                        {
                            colFloor[(c.Id, levelNames[Sel])] = (v[0], v[1]);
                        }
                        break;
                    }
                case Beam b:
                    {
                        var (w, d) = BeamSizeOf(lv, b.Id);
                        var v = Ask($"Beam {b.Id} (grid {b.Grid}, {b.Len:0} mm) - {(allLevels ? "same beam on all floors" : here)}",
                                    ("Width b (mm)", w), ("Depth h (mm)", d));
                        if (v == null) break;
                        if (allLevels)
                        {
                            foreach (var kv in levelBeams.Where(x => x.Key != 0))
                                foreach (var other in kv.Value.Where(o => SameBeam(o, b)))
                                    beamSize[(kv.Key, other.Id)] = (v[0], v[1]);
                        }
                        else
                        {
                            beamSize[(lv, b.Id)] = (v[0], v[1]);
                        }
                        break;
                    }
                case Slab s:
                    {
                        var v = Ask($"Slab {s.Id} ({s.Name}) - {(allLevels ? "same slab on all floors" : here)}",
                                    ("Thickness (mm)", SlabTOf(lv, s.Id)));
                        if (v == null) break;
                        if (allLevels)
                        {
                            foreach (var kv in levelSlabs.Where(x => x.Key != 0))
                                foreach (var other in kv.Value.Where(o => SameSlab(o, s)))
                                    slabT[(kv.Key, other.Id)] = v[0];
                        }
                        else
                        {
                            slabT[(lv, s.Id)] = v[0];
                        }
                        break;
                    }
            }
            canvas.Invalidate();
        }

        double[] Ask(string title, params (string Label, double Value)[] fields)
        {
            using var f = new Form
            {
                Text = title,
                Font = Font,
                FormBorderStyle = FormBorderStyle.FixedDialog,
                MaximizeBox = false,
                MinimizeBox = false,
                StartPosition = FormStartPosition.CenterParent,
                ClientSize = new Size(380, 60 + fields.Length * 35)
            };
            var boxes = new List<NumericUpDown>();
            for (int i = 0; i < fields.Length; i++)
            {
                f.Controls.Add(new Label { Text = fields[i].Label, AutoSize = true, Location = new Point(12, 17 + i * 35) });
                var n = new NumericUpDown
                {
                    Minimum = 50,
                    Maximum = 3000,
                    Increment = 5,
                    Width = 110,
                    Location = new Point(220, 14 + i * 35),
                    Value = (decimal)Math.Clamp(fields[i].Value, 50, 3000)
                };
                boxes.Add(n);
                f.Controls.Add(n);
            }
            var ok = new Button { Text = "OK", DialogResult = DialogResult.OK, Width = 80, Location = new Point(160, 20 + fields.Length * 35) };
            var cancel = new Button { Text = "Cancel", DialogResult = DialogResult.Cancel, Width = 80, Location = new Point(250, 20 + fields.Length * 35) };
            f.Controls.Add(ok);
            f.Controls.Add(cancel);
            f.AcceptButton = ok;
            f.CancelButton = cancel;
            return f.ShowDialog(this) == DialogResult.OK ? boxes.Select(b => (double)b.Value).ToArray() : null;
        }

        // ---------- saving changed sizes as overrides ----------
        static JsonObject Rule(string id, string level, params (string Key, double Value)[] values)
        {
            var o = new JsonObject { ["ids"] = new JsonArray(id) };
            if (level != null)
                o["levels"] = new JsonArray(level);
            foreach (var (k, v) in values)
                o[k] = v;
            return o;
        }

        static JsonArray PairRules(Dictionary<string, (double W, double D)> all,
                                   Dictionary<(string, string), (double W, double D)> floor, (double W, double D) def)
        {
            var arr = new JsonArray();
            foreach (var kv in all)
                if (kv.Value != def)
                    arr.Add(Rule(kv.Key, null, ("width", kv.Value.W), ("depth", kv.Value.D)));
            foreach (var kv in floor)
            {
                (double W, double D) baseVal = all.TryGetValue(kv.Key.Item1, out var a) ? a : def;
                if (kv.Value != baseVal)
                    arr.Add(Rule(kv.Key.Item1, kv.Key.Item2, ("width", kv.Value.W), ("depth", kv.Value.D)));
            }
            return arr;
        }

        void SaveSizes()
        {
            var colArr = PairRules(colAll, colFloor, (defCW, defCD));

            var beamArr = new JsonArray();
            foreach (var kv in beamSize.OrderBy(x => x.Key.Item1))
                if (kv.Value != BeamDefault(kv.Key.Item1))
                    beamArr.Add(Rule(kv.Key.Item2, levelNames[kv.Key.Item1], ("width", kv.Value.W), ("depth", kv.Value.D)));

            var slabArr = new JsonArray();
            foreach (var kv in slabT.OrderBy(x => x.Key.Item1))
                if (kv.Value != SlabDefault(kv.Key.Item1))
                    slabArr.Add(Rule(kv.Key.Item2, levelNames[kv.Key.Item1], ("thickness", kv.Value)));

            settings["overrides"] = new JsonObject { ["columns"] = colArr, ["beams"] = beamArr, ["slabs"] = slabArr };
            File.WriteAllText(SettingsPath, settings.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
            CustomCount = colArr.Count + beamArr.Count + slabArr.Count;
        }
    }
}