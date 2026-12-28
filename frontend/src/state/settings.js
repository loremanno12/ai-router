export const SETTINGS_KEY = "ai-router-settings";
export const PRIORITIES = ["economy", "balanced", "quality"];

export function loadSettings() {
  let saved = {};
  try {
    saved = JSON.parse(localStorage.getItem(SETTINGS_KEY)) ?? {};
  } catch {
    // Damaged or blocked storage: start from the defaults
  }
  return {
    priority: PRIORITIES.includes(saved.priority) ? saved.priority : "balanced",
    creators: Array.isArray(saved.creators) ? saved.creators : [],
    lang: saved.lang === "en" || saved.uiLang === "en" ? "en" : "it",
  };
}
