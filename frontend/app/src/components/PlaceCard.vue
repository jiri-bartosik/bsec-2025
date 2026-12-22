<script setup>
import { computed, onMounted, ref, useTemplateRef, watch } from "vue";
import { getJson } from "../api.js";
import { accidentCount, compareWithAverage, formatNumber, formatPercent } from "../texts.js";

const NOTABLE_PEDESTRIANS = { count: 3, share: 0.2 };
const NOTABLE_WEEKEND_SHARE = 0.35; // two days of seven are 0.29

const props = defineProps({
    // { clusterId }; the id is null when there is no cluster at the chosen spot
    place: { type: Object, required: true },
    day: { type: Object, default: null },
});
const emit = defineEmits(["close"]);

const card = useTemplateRef("card");
const cluster = ref(null);
const failed = ref(false);

let request;
const fetchCluster = async () => {
    request?.abort(); // only the last chosen place matters
    cluster.value = null;
    failed.value = false;
    if (props.place.clusterId === null) {
        return;
    }
    const current = new AbortController();
    request = current;
    try {
        const result = await getJson(`/clusters/${props.place.clusterId}`, current.signal);
        if (!current.signal.aborted) {
            cluster.value = result;
        }
    } catch (error) {
        if (!current.signal.aborted) {
            console.error("Failed to load the place:", error);
            failed.value = true;
        }
    }
};

const showPlace = () => {
    fetchCluster();
    card.value.scrollTo(0, 0);
    card.value.focus({ preventScroll: true });
};
onMounted(showPlace);
watch(() => props.place, showPlace);

const rankText = computed(() => {
    const rank = cluster.value.rank_percent;
    if (rank == null) {
        return "Nehody se zraněním tu data neevidují";
    }
    return rank <= 50
        ? `Patří mezi ${Math.ceil(rank)}\u00a0% nejrizikovějších míst v Brně`
        : "Méně nehod se zraněním než na většině míst v mapě";
});

const perYearText = computed(() => {
    const perYear = cluster.value.injury_accidents_per_year;
    return perYear < 1 ? "méně než jedna ročně" : `asi\u00a0${Math.round(perYear)} ročně`;
});

const pedestrians = computed(() => {
    const { pedestrian_injury_accidents: count, injury_accidents: all } = cluster.value;
    return count >= NOTABLE_PEDESTRIANS.count && count / all >= NOTABLE_PEDESTRIANS.share ? count : 0;
});

const lists = computed(() =>
    [
        { title: "Nejčastější nehody", items: cluster.value.collisions, isCollisions: true },
        { title: "Na co si dát pozor: nejčastější příčiny", items: cluster.value.causes },
    ].filter(({ items }) => items?.length),
);

const timeText = computed(() => {
    const { busiest_hours: hours, weekend_share: weekend } = cluster.value;
    const parts = [];
    if (hours) {
        parts.push(`Nejčastěji mezi ${hours.from}. a ${hours.to}. hodinou (${formatPercent(hours.share)} nehod).`);
    }
    if (weekend >= NOTABLE_WEEKEND_SHARE) {
        parts.push(`O víkendu se tu stalo ${formatPercent(weekend)} nehod, víc než bývá obvyklé.`);
    }
    return parts.join(" ");
});

const injured = computed(() =>
    [
        { label: "Usmrceno", count: cluster.value.fatalities },
        { label: "Těžce zraněno", count: cluster.value.serious_injuries },
        { label: "Lehce zraněno", count: cluster.value.light_injuries },
    ].filter(({ count }) => count > 0),
);
</script>

<template>
    <section
        ref="card"
        tabindex="-1"
        aria-labelledby="place-title"
        class="bg-base-100 shadow-lg rounded-box p-4 overflow-y-auto overscroll-contain outline-none text-sm"
        @keydown.esc="emit('close')"
    >
        <button
            type="button"
            class="btn btn-ghost btn-sm btn-circle float-right -mt-1 -mr-1 ml-2 text-lg"
            aria-label="Zavřít"
            @click="emit('close')"
        >
            ✕
        </button>

        <template v-if="place.clusterId === null">
            <h2 id="place-title" class="text-lg font-semibold leading-snug">Tady žádné rizikové místo není</h2>
            <p class="mt-1">V datech tu není žádná oblast s nehodami. Klikněte na barevnou plochu.</p>
        </template>

        <template v-else-if="!cluster">
            <h2 id="place-title" class="text-lg font-semibold leading-snug">Vybrané místo</h2>
            <p v-if="failed" role="alert" class="mt-1">
                Podrobnosti se nepodařilo načíst.
                <button type="button" class="link" @click="fetchCluster">Zkusit znovu</button>
            </p>
            <p v-else role="status" class="mt-1">Načítám podrobnosti…</p>
        </template>

        <div v-else class="space-y-4">
            <div>
                <h2 id="place-title" class="text-lg font-semibold leading-snug">{{ rankText }}</h2>
                <p v-if="cluster.injury_accidents" class="mt-1">
                    <b>{{ accidentCount(cluster.injury_accidents) }} se zraněním</b>
                    v letech {{ cluster.first_year }}–{{ cluster.last_year }} ({{ perYearText }}).
                </p>
            </div>

            <div v-for="{ title, items, isCollisions } in lists" :key="title">
                <h3 class="font-semibold">{{ title }}</h3>
                <ul class="mt-1 space-y-1.5">
                    <li v-for="{ label, share } in items" :key="label">
                        <div class="flex justify-between gap-3">
                            <span>{{ label }}</span>
                            <span class="tabular-nums whitespace-nowrap">{{ formatPercent(share) }}</span>
                        </div>
                        <div class="h-1 rounded bg-base-300" aria-hidden="true">
                            <div class="h-full rounded bg-red-500" :style="{ width: `${share * 100}%` }"></div>
                        </div>
                    </li>
                </ul>
                <p v-if="isCollisions && pedestrians" class="mt-3 rounded-lg bg-warning text-warning-content px-3 py-2 font-semibold">
                    <span aria-hidden="true">🚶</span> Pozor na chodce: {{ accidentCount(pedestrians) }}
                </p>
            </div>

            <div v-if="timeText">
                <h3 class="font-semibold">Kdy</h3>
                <p>{{ timeText }}</p>
            </div>

            <div v-if="injured.length">
                <h3 class="font-semibold">Zranění lidé</h3>
                <ul class="flex flex-wrap gap-x-4">
                    <li v-for="{ label, count } in injured" :key="label">{{ label }} <b>{{ count }}</b></li>
                </ul>
            </div>

            <div v-if="day">
                <h3 class="font-semibold">V den vaší cesty</h3>
                <p>V celém Brně bývá nehod se zraněním {{ compareWithAverage(day.factor) }}.</p>
            </div>

            <p class="text-xs opacity-70">Všech nehod včetně drobných: {{ formatNumber(cluster.accidents) }}</p>
        </div>
    </section>
</template>
