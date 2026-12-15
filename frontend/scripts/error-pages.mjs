// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Writes the error pages nginx serves (the frontend's and the proxy's, which runs this image): dist/errors/<code>.html
// for browsers and <code>.json, FastAPI's {"detail": ...}, for /api. Texts from src/errors.json, as the UI's ErrorPage
// shows them; colours from src/theme.css, both themes. Run after vite build.
import { readFileSync, writeFileSync } from "node:fs";

const here = new URL("..", import.meta.url);
const errors = JSON.parse(readFileSync(new URL("src/errors.json", here), "utf8"));
const theme = readFileSync(new URL("src/theme.css", here), "utf8");

/** A theme's colours: the tokens in the block that starts with this selector. */
function colours(selector) {
  const start = theme.indexOf(`${selector} {`);
  const block = theme.slice(start, theme.indexOf("\n}", start));
  const token = (name) => {
    const m = block.match(new RegExp(`--glodrik-${name}:\\s*(#[0-9a-fA-F]{3,8})`));
    if (!m) throw new Error(`no --glodrik-${name} in ${selector}`);
    return m[1];
  };
  return { page: token("page"), text: token("text"), muted: token("muted"), link: token("accent") };
}

const light = colours(":root");
const dark = colours(":root.pf-v6-theme-dark");
const vars = (c) => `--page: ${c.page}; --text: ${c.text}; --muted: ${c.muted}; --link: ${c.link};`;
const html = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

function page(code, { title, text, reload }) {
  const heading = code === "maintenance" ? title : `${code} · ${title}`;
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
${reload ? '<meta http-equiv="refresh" content="30">\n' : ""}<title>${html(heading)} · Glodrik</title>
<style>
:root { ${vars(dark)} color-scheme: dark; }
@media (prefers-color-scheme: light) { :root { ${vars(light)} color-scheme: light; } }
body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: var(--page); color: var(--text);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 32rem; padding: 2rem; text-align: center; }
img { width: min(20rem, 70vw); height: auto; }
h1 { font-size: 1.75rem; font-weight: 600; margin: 1rem 0 0.5rem; }
p { color: var(--muted); margin: 0 0 1.5rem; }
a { color: var(--link); }
</style>
</head>
<body>
<main>
<img src="/errors/${code}.webp" alt="">
<h1>${html(heading)}</h1>
<p>${html(text)}</p>
<p><a href="/">Glodrik</a></p>
</main>
</body>
</html>
`;
}

for (const [code, error] of Object.entries(errors)) {
  writeFileSync(new URL(`dist/errors/${code}.html`, here), page(code, error));
  writeFileSync(
    new URL(`dist/errors/${code}.json`, here),
    `${JSON.stringify({ detail: error.text })}\n`,
  );
}
