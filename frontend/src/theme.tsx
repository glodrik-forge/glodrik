// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Dark or light (docs: design/ui-cli-and-tui.md, "Theme and pages"): dark by default. The setting (choose) is
 * kept per browser, "system" follows the operating system; the header's switch (toggle) overrides it for this
 * browser tab's session only. PatternFly switches with the class pf-v6-theme-dark on
 * <html>; the charts read their colours from theme.css (charts/Chart.tsx). */
import { createContext, useCallback, useContext, useEffect, useState } from "react";

export type ThemeChoice = "dark" | "light" | "system";
export type Theme = "dark" | "light";

const KEY = "glodrik.theme";
const SESSION_KEY = "glodrik.theme.session";
const DARK_CLASS = "pf-v6-theme-dark";

export function storedChoice(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "system" || v === "dark" ? v : "dark";
  } catch {
    return "dark";
  }
}

function sessionTheme(): Theme | null {
  try {
    const v = sessionStorage.getItem(SESSION_KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
}

function systemTheme(): Theme {
  return typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-color-scheme: light)").matches
    ? "light"
    : "dark";
}

export function resolve(choice: ThemeChoice): Theme {
  return choice === "system" ? systemTheme() : choice;
}

export function applyTheme(theme: Theme): void {
  document.documentElement.classList.toggle(DARK_CLASS, theme === "dark");
  document.documentElement.style.colorScheme = theme;
}

const ThemeContext = createContext<{
  theme: Theme;
  choice: ThemeChoice;
  choose: (c: ThemeChoice) => void;
  toggle: () => void;
}>({ theme: "dark", choice: "dark", choose: () => {}, toggle: () => {} });

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [choice, setChoice] = useState<ThemeChoice>(storedChoice);
  const [session, setSession] = useState<Theme | null>(sessionTheme);
  const [theme, setTheme] = useState<Theme>(() => sessionTheme() ?? resolve(storedChoice()));
  useEffect(() => {
    const update = () => setTheme(session ?? resolve(choice));
    update();
    if (session || choice !== "system") return;
    const mq = window.matchMedia?.("(prefers-color-scheme: light)");
    mq?.addEventListener("change", update);
    return () => mq?.removeEventListener("change", update);
  }, [choice, session]);
  useEffect(() => applyTheme(theme), [theme]);
  const choose = useCallback((c: ThemeChoice) => {
    try {
      localStorage.setItem(KEY, c);
    } catch {
      // private mode: the choice lasts for this page only
    }
    try {
      sessionStorage.removeItem(SESSION_KEY);
    } catch {
      // nothing to remove
    }
    setSession(null);
    setChoice(c);
  }, []);
  /** The header's switch: the other theme, for this session only; the setting stays as it is. */
  const toggle = useCallback(() => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    try {
      sessionStorage.setItem(SESSION_KEY, next);
    } catch {
      // private mode: for this page only
    }
    setSession(next);
  }, [theme]);
  return (
    <ThemeContext.Provider value={{ theme, choice, choose, toggle }}>
      {children}
    </ThemeContext.Provider>
  );
}

export const useTheme = () => useContext(ThemeContext);
