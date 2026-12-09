using System.Collections.Generic;

namespace ConvertToFrameAddIn
{
    public class Proposal
    {
        public string Project { get; set; }
        public string Units { get; set; }
        public List<LevelData> Levels { get; set; }
        public List<GridData> Grids { get; set; }
        public List<ColumnData> Columns { get; set; }
        public List<BeamData> Beams { get; set; }
        public List<SlabData> Slabs { get; set; }
    }

    public class LevelData
    {
        public string Name { get; set; }
        public double Elevation { get; set; }
    }

    public class GridData
    {
        public string Name { get; set; }
        public double X1 { get; set; }
        public double Y1 { get; set; }
        public double X2 { get; set; }
        public double Y2 { get; set; }
    }

    public class ColumnData
    {
        public string Id { get; set; }
        public string PlanId { get; set; }
        public string Grid { get; set; }
        public double X { get; set; }
        public double Y { get; set; }
        public double Rotation { get; set; }
        public double Width { get; set; }
        public double Depth { get; set; }
        public string BaseLevel { get; set; }
        public string TopLevel { get; set; }
        public string Status { get; set; }
        public List<string> Flags { get; set; }
        public bool Review { get; set; }
    }

    public class BeamData
    {
        public string Id { get; set; }
        public string PlanId { get; set; }
        public string Grid { get; set; }
        public double X1 { get; set; }
        public double Y1 { get; set; }
        public double X2 { get; set; }
        public double Y2 { get; set; }
        public double Width { get; set; }
        public double Depth { get; set; }
        public string Level { get; set; }
        public string Status { get; set; }
        public List<string> Flags { get; set; }
        public bool Review { get; set; }
    }

    public class SlabData
    {
        public string Id { get; set; }
        public string PlanId { get; set; }
        public string Name { get; set; }
        public List<List<double>> Boundary { get; set; }
        public double Thickness { get; set; }
        public string Type { get; set; }
        public string Level { get; set; }
        public List<List<List<double>>> Openings { get; set; }
        public string Status { get; set; }
        public List<string> Flags { get; set; }
        public bool Review { get; set; }
    }
}