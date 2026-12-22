<script setup>
import { computed, ref, watch } from "vue";
import { getJson } from "../api.js";
import { addDays, capitalize, compareWithAverage, DAY_MS, formatDate, formatNumber, todayInBrno } from "../texts.js";

const FIRST_DATE = "2010-01-01";
const FORECAST_DAYS = 16;

// The answer of /day for the chosen date, null while it is not known
const day = defineModel("day", { type: Object, default: null });

const today = todayInBrno();
const lastDate = addDays(today, 365);
const date = ref(today);
const state = ref("loading"); // loading | ready | invalid | failed

let request;
const fetchDay = async () => {
    request?.abort(); // only the last chosen date matters
    if (!date.value || date.value < FIRST_DATE || date.value > lastDate) {
        day.value = null;
        state.value = "invalid";
        return;
    }
    const current = new AbortController();
    request = current;
    state.value = "loading";
    try {
        const result = await getJson(`/day?date=${date.value}`, current.signal);
        if (!current.signal.aborted) {
            day.value = result;
            state.value = "ready";
        }
    } catch (error) {
        if (!current.signal.aborted) {
            console.error("Failed to load the day:", error);
            day.value = null;
            state.value = "failed";
        }
    }
};
watch(date, fetchDay, { immediate: true });

// Information only: the weather is not part of the day's factor
const weatherText = computed(() => {
    const { date: chosen, weather } = day.value;
    if (weather.source === "unknown") {
        if (chosen < today) {
            return "Počasí pro tento den v datech nemáme.";
        }
        return Date.parse(chosen) - Date.parse(today) >= FORECAST_DAYS * DAY_MS
            ? "Předpověď počasí na tak vzdálený den ještě není."
            : "Předpověď počasí teď není dostupná.";
    }
    const parts = [];
    if (weather.temperature_min != null && weather.temperature_max != null) {
        parts.push(`${Math.round(weather.temperature_min)} až ${Math.round(weather.temperature_max)} °C`);
    }
    if (weather.rain != null) {
        parts.push(weather.rain > 0 ? `srážky ${formatNumber(weather.rain)} mm` : "beze srážek");
    }
    return `${weather.source === "forecast" ? "Předpověď počasí" : "Počasí"}: ${parts.join(", ")}.`;
});
</script>

<template>
    <div>
        <div class="flex items-center gap-3">
            <label for="trip-date" class="font-semibold whitespace-nowrap">Datum cesty</label>
            <input
                id="trip-date"
                v-model="date"
                type="date"
                class="input flex-1 min-w-0"
                :min="FIRST_DATE"
                :max="lastDate"
                aria-describedby="day-text"
            />
        </div>
        <div id="day-text" role="status" class="mt-2 text-sm">
            <!-- The previous day stays, dimmed, until the new one arrives, so the panel does not jump -->
            <div v-if="day" :class="{ 'opacity-50': state === 'loading' }">
                <p>
                    <b>{{ capitalize(formatDate(day.date)) }}{{ day.holiday ? ` (${day.holiday})` : "" }}:</b>
                    nehod se zraněním bývá {{ compareWithAverage(day.factor) }}.
                </p>
                <p class="text-xs opacity-70 mt-1">{{ weatherText }}</p>
            </div>
            <p v-else-if="state === 'loading'">Zjišťuji, jaký to bývá den…</p>
            <p v-else-if="state === 'invalid'">Vyberte datum od 1. 1. 2010 nejvýš rok dopředu.</p>
            <p v-else>
                Údaje pro tento den se nepodařilo načíst, mapa ukazuje průměrný den.
                <button type="button" class="link" @click="fetchDay">Zkusit znovu</button>
            </p>
        </div>
    </div>
</template>
