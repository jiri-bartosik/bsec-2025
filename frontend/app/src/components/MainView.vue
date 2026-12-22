<script setup>
import { ref, useTemplateRef } from "vue";
import DayPicker from "./DayPicker.vue";
import MapView from "./MapView.vue";
import PlaceCard from "./PlaceCard.vue";
import { MAPY_API_KEY } from "../config.js";
import { HEAT_COLORS } from "../heat.js";

const BASE_MAPS = [
    { id: "basic", label: "Základní" },
    { id: "aerial", label: "Letecká" },
];

const mapView = useTemplateRef("mapView");
const baseMap = ref("basic");
const day = ref(null);
const place = ref(null);
const mapState = ref("loading"); // loading | ready | failed | unsupported

const heatStops = HEAT_COLORS.map(([density, color]) => `${color} ${density * 100}%`);
const legendGradient = `linear-gradient(to right, ${heatStops.join(", ")})`;

const closePlace = () => {
    place.value = null;
    mapView.value.focus();
};
</script>

<template>
    <main class="relative w-full h-dvh overflow-hidden">
        <!-- The map MUST be before UI elements so it renders below -->
        <MapView
            ref="mapView"
            v-model:state="mapState"
            :base-map="baseMap"
            :day-factor="day?.factor ?? 1"
            :selected-id="place?.clusterId ?? null"
            @place-selected="place = $event"
        />

        <!-- Left column on wide screens; a header and a bottom sheet on phones -->
        <div
            class="absolute z-10 inset-x-2 top-2 sm:right-auto sm:left-4 sm:top-4 sm:bottom-14 sm:w-96 flex flex-col gap-3 pointer-events-none *:pointer-events-auto"
        >
            <header class="bg-base-100 shadow-lg rounded-box p-3 sm:p-4 shrink-0">
                <h1 class="text-lg sm:text-xl font-semibold mb-2">Riziková místa v Brně</h1>
                <DayPicker v-model:day="day" />
            </header>

            <div v-if="mapState === 'unsupported'" role="alert" class="alert alert-error">
                Mapu se nepodařilo zobrazit. Zkontrolujte, zda má prohlížeč zapnutou podporu WebGL.
            </div>
            <div v-else-if="mapState === 'failed'" role="alert" class="alert alert-error">
                Data o nehodách se nepodařilo načíst.
                <button type="button" class="btn btn-sm" @click="mapView.fetchData()">Zkusit znovu</button>
            </div>
            <div role="status" :class="mapState === 'loading' ? 'self-start' : 'sr-only'">
                <span
                    v-if="mapState === 'loading'"
                    class="bg-base-100 shadow rounded-full px-3 py-1 text-sm flex items-center gap-2"
                >
                    <span class="loading loading-spinner loading-xs" aria-hidden="true"></span> Načítám mapu rizik…
                </span>
                <template v-else-if="mapState === 'ready'">Mapa rizik je načtená</template>
            </div>

            <PlaceCard
                v-if="place"
                class="max-sm:fixed max-sm:inset-x-2 max-sm:bottom-12 max-sm:max-h-[42dvh] sm:min-h-0"
                :place="place"
                :day="day"
                @close="closePlace"
            />
        </div>

        <!-- Legend, left of the zoom buttons and above the attribution -->
        <div
            v-if="mapState !== 'unsupported'"
            class="absolute z-5 bottom-12 sm:bottom-9 right-13 w-44 sm:w-64 bg-base-100 rounded-box shadow p-3 text-xs"
            :class="{ 'max-sm:hidden': place }"
        >
            <div class="font-semibold">Nehody se zraněním</div>
            <div class="h-3 rounded mt-1" :style="{ background: legendGradient }"></div>
            <div class="flex justify-between mt-0.5"><span>méně</span><span>více</span></div>
            <details class="mt-1">
                <summary class="cursor-pointer">Co mapa ukazuje</summary>
                <p class="mt-1">
                    Kde se od roku 2010 hromadí nehody, při kterých se někdo zranil nebo zemřel. Rušné silnice vystupují
                    i proto, že po nich jezdí víc aut. Datum mění celkovou úroveň, ne to, která místa jsou riziková.
                </p>
            </details>
            <fieldset v-if="MAPY_API_KEY" class="mt-2 flex flex-wrap gap-x-3">
                <legend class="sr-only">Podkladová mapa</legend>
                <label v-for="{ id, label } in BASE_MAPS" :key="id" class="flex items-center gap-1">
                    <input v-model="baseMap" type="radio" name="base-map" class="radio radio-xs" :value="id" /> {{ label }}
                </label>
            </fieldset>
        </div>
    </main>
</template>
