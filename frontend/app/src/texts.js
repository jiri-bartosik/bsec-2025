// Czech wording of dates, numbers and comparisons

const pluralRules = new Intl.PluralRules("cs");
const NOTABLE_PERCENT = 5; // smaller differences are not worth telling apart

export const DAY_MS = 86_400_000;

export const formatNumber = (value) => value.toLocaleString("cs", { maximumFractionDigits: 1 });

export const formatPercent = (share) => `${Math.round(share * 100)}\u00a0%`;

// "1 nehoda", "3 nehody", "5 nehod", "2,5 nehody"
export const accidentCount = (count) => {
    const word = { one: "nehoda", few: "nehody", many: "nehody", other: "nehod" }[pluralRules.select(count)];
    return `${formatNumber(count)} ${word}`;
};

export const capitalize = (text) => text.charAt(0).toUpperCase() + text.slice(1);

// Today in Brno as YYYY-MM-DD; the Swedish locale uses the ISO format
export const todayInBrno = () => new Intl.DateTimeFormat("sv", { timeZone: "Europe/Prague" }).format(new Date());

export const addDays = (isoDate, days) => new Date(Date.parse(isoDate) + days * DAY_MS).toISOString().slice(0, 10);

// "čtvrtek 10. června 2027"
export const formatDate = (isoDate) => {
    const part = (options) => new Date(isoDate).toLocaleDateString("cs", { timeZone: "UTC", ...options });
    return `${part({ weekday: "long" })} ${part({ day: "numeric", month: "long", year: "numeric" })}`;
};

// "o 27 % víc než v průměrný den"
export const compareWithAverage = (factor) => {
    const percent = Math.round((factor - 1) * 100);
    const amount =
        Math.abs(percent) < NOTABLE_PERCENT
            ? "zhruba stejně jako"
            : `o\u00a0${Math.abs(percent)}\u00a0% ${percent > 0 ? "víc" : "míň"} než`;
    return `${amount} v průměrný den`;
};
