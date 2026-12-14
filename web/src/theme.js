import { useCallback, useEffect, useState } from "react";

export const THEME_STORAGE_KEY = "netdiag-theme";
export const DEFAULT_THEME = "dark";

export function normalizeTheme(value) {
  return value === "light" || value === "dark" ? value : DEFAULT_THEME;
}

export function getInitialTheme(storage = globalThis.localStorage) {
  try {
    const saved = storage?.getItem?.(THEME_STORAGE_KEY);
    return normalizeTheme(saved);
  } catch {
    return DEFAULT_THEME;
  }
}

export function applyTheme(theme, doc = globalThis.document, storage = globalThis.localStorage) {
  const resolved = normalizeTheme(theme);
  if (doc?.documentElement) {
    doc.documentElement.setAttribute("data-theme", resolved);
  }
  try {
    storage?.setItem?.(THEME_STORAGE_KEY, resolved);
  } catch {
    // Ignore storage write errors (e.g., private browsing restrictions)
  }
  return resolved;
}

export function useTheme() {
  const [theme, setTheme] = useState(() => getInitialTheme());

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  }, []);

  return { theme, setTheme, toggleTheme };
}
