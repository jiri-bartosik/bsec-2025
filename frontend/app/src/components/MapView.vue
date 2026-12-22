<template>
    <div ref="container" class="map-container"></div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, useTemplateRef, watch } from "vue";
import maplibregl from "maplibre-gl";
import { getJson } from "../api.js";
import { MAPY_API_KEY } from "../config.js";
import { HEAT_COLORS, HEAT_ZOOMS } from "../heat.js";
import { MAP_LOCALE } from "../mapLocale.js";

const CITY_BOUNDS = [
    [16.54, 49.155],
    [16.675, 49.245],
];
const MAX_BOUNDS = [
    [15.9, 48.8],
    [17.3, 49.6],
];
const WIDE_SCREEN = "(min-width: 640px)"; // Tailwind's sm

const link = (url, text) => `<a href="${url}" target="_blank" rel="noopener">${text}</a>`;
const DATA_ATTRIBUTION = [
    `Nehody: ${link("https://data.brno.cz/", "data.brno.cz")}, CC BY`,
    `Počasí: ${link("https://www.chmi.cz/", "ČHMÚ")}, ${link("https://open-meteo.com/", "Open-Meteo.com")}, CC BY 4.0`,
];
const MAPY_ATTRIBUTION = link("https://api.mapy.com/copyright", "© Seznam.cz a.s. a další");
const OSM_ATTRIBUTION = link("https://www.openstreetmap.org/copyright", "© přispěvatelé OpenStreetMap");

const props = defineProps({
    baseMap: { type: String, required: true },
    dayFactor: { type: Number, required: true }, // accidents on the chosen day relative to an average day
    selectedId: { type: Number, default: null },
});
const emit = defineEmits(["placeSelected"]);
const state = defineModel("state", { type: String, required: true });
const container = useTemplateRef("container");
let map;
let styleLoaded;

const mapySource = (mapset) => ({
    type: "raster",
    url: `https://api.mapy.com/v1/maptiles/${mapset}/tiles.json?apikey=${MAPY_API_KEY}`,
    tileSize: 256,
    attribution: MAPY_ATTRIBUTION, // instead of the TileJSON text, so that it is not shown twice
});

const osmSource = {
    type: "raster",
    tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
    tileSize: 256,
    maxzoom: 19,
    attribution: OSM_ATTRIBUTION,
};

// Muted, so that the colours of the heatmap stand out
const MUTED = { "raster-saturation": -0.8, "raster-contrast": -0.15, "raster-brightness-min": 0.3 };

const baseMapStyle = () => ({
    version: 8,
    sources: MAPY_API_KEY ? { basic: mapySource("basic"), aerial: mapySource("aerial") } : { basic: osmSource },
    layers: [
        { id: "basic", type: "raster", source: "basic", paint: MUTED },
        ...(MAPY_API_KEY ? [{ id: "aerial", type: "raster", source: "aerial", layout: { visibility: "none" } }] : []),
    ],
});

const byZoom = (stops) => ["interpolate", ["linear"], ["zoom"], ...stops.flat()];

// The scale is the same for every date, so a calm day really looks weaker than a risky one
const heatIntensity = () => byZoom(HEAT_ZOOMS.map(([zoom, , intensity]) => [zoom, intensity * props.dayFactor]));

const addLayers = (heatmap, clusters) => {
    map.addSource("heatmap", { type: "geojson", data: heatmap });
    map.addSource("clusters", { type: "geojson", data: clusters, promoteId: "cluster_id" });
    map.addLayer({
        id: "heat",
        type: "heatmap",
        source: "heatmap",
        paint: {
            "heatmap-weight": ["get", "injury_accidents"],
            "heatmap-radius": byZoom(HEAT_ZOOMS.map(([zoom, radius]) => [zoom, radius])),
            "heatmap-intensity": heatIntensity(),
            "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], ...HEAT_COLORS.flat()],
            "heatmap-opacity": byZoom([[14, 1], [17, 0.6]]),
        },
    });
    // Exact spots once streets are recognisable
    map.addLayer({
        id: "spots",
        type: "circle",
        source: "heatmap",
        minzoom: 14.5,
        paint: {
            "circle-radius": ["interpolate", ["linear"], ["sqrt", ["get", "injury_accidents"]], 1, 3, 6, 12],
            "circle-color": "#4c0519",
            "circle-opacity": byZoom([[14.5, 0], [15.5, 0.65]]),
            "circle-stroke-color": "#fff",
            "circle-stroke-width": 1,
            "circle-stroke-opacity": byZoom([[14.5, 0], [15.5, 0.9]]),
        },
    });
    // The areas are only for clicking; the one under the pointer and the selected one get an outline
    const highlight = (selected, hover) => [
        "case",
        ["boolean", ["feature-state", "selected"], false],
        selected,
        ["boolean", ["feature-state", "hover"], false],
        hover,
        0,
    ];
    map.addLayer({
        id: "areas",
        type: "fill",
        source: "clusters",
        paint: { "fill-color": "#1e3a8a", "fill-opacity": highlight(0.12, 0.08) },
    });
    map.addLayer({
        id: "area-outlines",
        type: "line",
        source: "clusters",
        paint: { "line-color": "#1e3a8a", "line-width": 3, "line-opacity": highlight(1, 0.6) },
    });
};

const fetchData = async () => {
    state.value = "loading";
    try {
        const [heatmap, clusters] = await Promise.all([getJson("/heatmap"), getJson("/clusters")]);
        await styleLoaded; // layers can only be added to a loaded style
        addLayers(heatmap, clusters);
        await areasLoaded();
        state.value = "ready";
    } catch (error) {
        console.error("Failed to load the accident data:", error);
        state.value = "failed";
    }
};

// MapLibre also loads the areas in tiles, after adding them and again after every zoom.
// Until that is done we cannot tell whether there is anything at a place.
const areasLoaded = () =>
    new Promise((resolve) => {
        const check = () => {
            if (map.isSourceLoaded("clusters")) {
                map.off("sourcedata", check);
                resolve();
            }
        };
        map.on("sourcedata", check);
        check();
    });

const areaAt = (point) => map.queryRenderedFeatures(point, { layers: ["areas"] })[0]?.id ?? null;

const selectPlace = async (lngLat) => {
    if (state.value !== "ready") {
        return;
    }
    await areasLoaded();
    emit("placeSelected", { clusterId: areaAt(map.project(lngLat)) });
    if (!window.matchMedia(WIDE_SCREEN).matches) {
        // Move the place into the strip left between the header and the bottom sheet
        map.easeTo({ center: lngLat, offset: [0, -map.getContainer().clientHeight / 9] });
    }
};

let hoveredId = null;
const setHovered = (id) => {
    if (id === hoveredId) {
        return;
    }
    if (hoveredId !== null) {
        map.setFeatureState({ source: "clusters", id: hoveredId }, { hover: false });
    }
    if (id !== null) {
        map.setFeatureState({ source: "clusters", id }, { hover: true });
    }
    hoveredId = id;
    map.getCanvas().style.cursor = id === null ? "" : "pointer";
};

watch(
    () => props.dayFactor,
    () => map?.getLayer("heat") && map.setPaintProperty("heat", "heatmap-intensity", heatIntensity()),
);

watch(
    () => props.selectedId,
    (id, previousId) => {
        if (previousId !== null) {
            map.setFeatureState({ source: "clusters", id: previousId }, { selected: false });
        }
        if (id !== null) {
            map.setFeatureState({ source: "clusters", id }, { selected: true });
        }
    },
);

// Both base maps live in the style: setStyle would drop the data layers
watch(
    () => props.baseMap,
    async (selected) => {
        await styleLoaded;
        for (const id of ["basic", "aerial"]) {
            map.setLayoutProperty(id, "visibility", id === selected ? "visible" : "none");
        }
    },
);

defineExpose({ fetchData, focus: () => map.getCanvas().focus({ preventScroll: true }) });

class LogoControl {
    onAdd() {
        this._container = document.createElement("div");
        this._container.className = "maplibregl-ctrl";
        this._container.innerHTML = link(
            "https://mapy.com/",
            '<img width="100" height="30" src="https://api.mapy.com/img/api/logo.svg" alt="Mapy.com">',
        );
        return this._container;
    }

    onRemove() {
        this._container.remove();
    }
}

onMounted(() => {
    const isWide = window.matchMedia(WIDE_SCREEN).matches;
    try {
        map = new maplibregl.Map({
            container: container.value,
            bounds: CITY_BOUNDS,
            // Keep the city clear of the panels
            fitBoundsOptions: {
                padding: isWide ? { left: 410, top: 20, right: 60, bottom: 40 } : { left: 0, top: 170, right: 0, bottom: 60 },
            },
            maxBounds: MAX_BOUNDS,
            maxZoom: 18,
            dragRotate: false,
            touchPitch: false,
            locale: MAP_LOCALE,
            attributionControl: {
                compact: false,
                customAttribution: [...DATA_ATTRIBUTION, MAPY_API_KEY ? MAPY_ATTRIBUTION : OSM_ATTRIBUTION],
            },
            style: baseMapStyle(),
        });
    } catch (error) {
        console.error("Failed to create the map (is WebGL available?):", error);
        state.value = "unsupported";
        return;
    }
    map.touchZoomRotate.disableRotation();
    map.keyboard.disableRotation();

    // "style.load" does not wait for tiles, unlike "load"
    styleLoaded = new Promise((resolve) => map.once("style.load", resolve));
    fetchData();

    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    if (MAPY_API_KEY) {
        map.addControl(new LogoControl(), "bottom-left");
    }

    map.on("click", (event) => selectPlace(event.lngLat));
    map.on("mousemove", (event) => state.value === "ready" && setHovered(areaAt(event.point)));
    map.on("mouseout", () => setHovered(null));
    map.getCanvas().addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
            event.preventDefault(); // or the same key press could activate something in the card
            selectPlace(map.getCenter());
        }
    });
});

onBeforeUnmount(() => map?.remove());
</script>

<style>
.map-container {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    z-index: 0; /* Ensures map is behind everything */
}

/* Crosshair at the place that Enter opens, only while the map has keyboard focus */
.maplibregl-canvas-container:has(.maplibregl-canvas:focus-visible)::after {
    content: "+";
    position: absolute;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    font-size: 2.5rem;
    line-height: 1;
    pointer-events: none;
}

/* On narrow screens the attribution needs the whole bottom */
@media (max-width: 639px) {
    .map-container .maplibregl-ctrl-attrib {
        font-size: 10px;
        line-height: 1.3;
    }

    .map-container .maplibregl-ctrl-bottom-left {
        bottom: 2.5rem;
    }
}
</style>
