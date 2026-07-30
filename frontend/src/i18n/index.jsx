import { createContext, useContext, useCallback, useMemo, useState } from "react";
import it from "./it.json";
import en from "./en.json";

const dictionaries = { it, en };

function getByPath(obj, path) {
  return path.split(".").reduce((acc, key) => (acc == null ? undefined : acc[key]), obj);
}

const I18nContext = createContext(null);

export function I18nProvider({ children, lang, setLang }) {
  const dict = dictionaries[lang] || dictionaries.it;

  const t = useCallback(
    (key, fallback = key) => {
      const value = getByPath(dict, key);
      return value == null ? fallback : value;
    },
    [dict]
  );

  const value = useMemo(
    () => ({ lang, setLang, t, dict }),
    [lang, setLang, t, dict]
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useTranslation() {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    throw new Error("useTranslation must be used within I18nProvider");
  }
  return ctx;
}

/** Standalone helper when provider is not available (e.g. early boot). */
export function useLocalTranslation(initialLang = "it") {
  const [lang, setLang] = useState(initialLang);
  const dict = dictionaries[lang] || dictionaries.it;

  const t = useCallback(
    (key, fallback = key) => {
      const value = getByPath(dict, key);
      return value == null ? fallback : value;
    },
    [dict]
  );

  return { lang, setLang, t, dict };
}

export { dictionaries };
