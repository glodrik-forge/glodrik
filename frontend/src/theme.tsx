/** Dark or light (docs: design/ui-cli-and-tui.md, "Theme and pages"): dark by default, the choice kept per
 * browser; "system" follows the operating system. PatternFly switches with the class pf-v6-theme-dark on
 * <html>; the charts read their colours from theme.css (charts/Chart.tsx). */
import { createContext, useCallback, useContext, useEffect, useState } from "react";

export type ThemeChoice = "dark" | "light" | "system";
export type Theme = "dark" | "light";

const KEY = "glodrik.theme";
const DARK_CLASS = "pf-v6-theme-dark";

export function storedChoice(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "system" || v === "dark" ? v : "dark";
  } catch {
    return "dark";
  }
}

function systemTheme(): Theme {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

export function resolve(choice: ThemeChoice): Theme {
  return choice === "system" ? systemTheme() : choice;
}

export function applyTheme(theme: Theme): void {
  document.documentElement.classList.toggle(DARK_CLASS, theme === "dark");
  document.documentElement.style.colorScheme = theme;
}

const ThemeContext = createContext<{ theme: Theme; choice: ThemeChoice; choose: (c: ThemeChoice) => void }>({
  theme: "dark", choice: "dark", choose: () => {},
});

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [choice, setChoice] = useState<ThemeChoice>(storedChoice);
  const [theme, setTheme] = useState<Theme>(() => resolve(storedChoice()));
  useEffect(() => {
    const update = () => setTheme(resolve(choice));
    update();
    if (choice !== "system") return;
    const mq = window.matchMedia?.("(prefers-color-scheme: light)");
    mq?.addEventListener("change", update);
    return () => mq?.removeEventListener("change", update);
  }, [choice]);
  useEffect(() => applyTheme(theme), [theme]);
  const choose = useCallback((c: ThemeChoice) => {
    try {
      localStorage.setItem(KEY, c);
    } catch {
      // private mode: the choice lasts for this page only
    }
    setChoice(c);
  }, []);
  return <ThemeContext.Provider value={{ theme, choice, choose }}>{children}</ThemeContext.Provider>;
}

export const useTheme = () => useContext(ThemeContext);
