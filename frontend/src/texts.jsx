import { createContext, useContext, useMemo } from "react";
import en from "./texts/en.json";
import it from "./texts/it.json";

const LANGUAGES = { it, en };
const TextsContext = createContext(null);

/** Replaces {name} placeholders with the given values. */
const fill = (text, values) => text.replace(/\{(\w+)\}/g, (whole, name) => values[name] ?? whole);

export function TextsProvider({ lang, children }) {
  const value = useMemo(() => {
    const find = (key) => key.split(".").reduce((branch, name) => branch?.[name], LANGUAGES[lang]);
    /** t("status.ready", { count: 1 }) uses "status.ready_one" when it exists. */
    const t = (key, values = {}) => {
      const text = (values.count === 1 && find(`${key}_one`)) || find(key);
      return typeof text === "string" ? fill(text, values) : text;
    };
    return { lang, t, formats: makeFormats(lang, t) };
  }, [lang]);

  return <TextsContext.Provider value={value}>{children}</TextsContext.Provider>;
}

export const useTexts = () => useContext(TextsContext);

/* ─── Numbers, costs, times and dates in the language of the page ─── */
function makeFormats(lang, t) {
  const number = (value) => new Intl.NumberFormat(lang, { useGrouping: "always" }).format(value);
  const dollars = (value) =>
    new Intl.NumberFormat(lang, {
      style: "currency",
      currency: "USD",
      currencyDisplay: "narrowSymbol",
      // Two decimals from ten cents up, two significant digits below
      ...(value >= 0.1 ? {} : { maximumSignificantDigits: 2 }),
    }).format(value);

  return {
    number,
    /** "scrittura, precisione e codice", from the names in both languages. */
    list: (names) => new Intl.ListFormat(lang).format(names.map((name) => name[lang])),
    names: (names) => new Intl.ListFormat(lang).format(names),
    cost(value) {
      if (value === 0) return t("free");
      return value < 0.0001 ? `< ${dollars(0.0001)}` : dollars(value);
    },
    time(seconds) {
      if (seconds < 1) return "< 1 s";
      if (seconds < 90) return `${Math.round(seconds)} s`;
      return `${number(Math.round(seconds / 6) / 10)} min`;
    },
    /** "≈ 0,008 $", but "< 0,0001 $" and "Gratis" stay as they are. */
    about: (label) => (/^[\d$]/.test(label) ? `≈ ${label}` : label),
    date: (value) => new Intl.DateTimeFormat(lang, { dateStyle: "medium", timeZone: "UTC" }).format(new Date(value)),
    /** "15:40", or "martedì 09:12" on another day. Rounded up: at that time it is really over. */
    moment(value) {
      const when = new Date(new Date(value).getTime() + 59000);
      const isToday = when.toDateString() === new Date().toDateString();
      const hour = new Intl.DateTimeFormat(lang, { hour: "2-digit", minute: "2-digit" }).format(when);
      const day = isToday ? "" : `${new Intl.DateTimeFormat(lang, { weekday: "long" }).format(when)} `;
      return `${day}${t("at", { hour })}`;
    },
  };
}
