// Colours of the heatmap by density, shared by the map and the legend: [density, colour]
export const HEAT_COLORS = [
    [0, "rgba(253, 224, 71, 0)"],
    [0.06, "rgba(253, 224, 71, 0.45)"],
    [0.2, "rgba(251, 146, 60, 0.7)"],
    [0.45, "rgba(239, 68, 68, 0.8)"],
    [0.75, "rgba(159, 18, 57, 0.88)"],
    [1, "rgba(76, 5, 25, 0.92)"],
];

// [zoom, radius in px, intensity]. The intensity makes up for more accidents falling within the radius when
// zoomed out: on an average day the densest 0.5 % of spots reach density 0.65, which leaves room for the riskiest
// days (about 1.5 times the average).
export const HEAT_ZOOMS = [
    [10, 10, 0.0123],
    [11, 13, 0.0224],
    [12, 18, 0.0327],
    [13, 22, 0.05],
    [14, 28, 0.073],
    [15, 36, 0.094],
    [16, 46, 0.107],
];
