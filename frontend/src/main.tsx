// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import "@patternfly/react-core/dist/styles/base.css";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "./theme.css";
import "./app.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { App } from "./App";
import { reportBrowserFigures } from "./api";
import { applyTheme, resolve, storedChoice, ThemeProvider } from "./theme";

applyTheme(resolve(storedChoice())); // before the first paint, so the page doesn't flash light
reportBrowserFigures();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </ThemeProvider>
  </StrictMode>,
);
