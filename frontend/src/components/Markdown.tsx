// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A collection's README, rendered from Markdown the way GitHub shows it, as far as it can be without HTML:
 * headings, paragraphs, nested lists, quotes, fenced and indented code, tables (with or without outer pipes,
 * aligned), rules; inline code, bold, italic, links (http, https and mailto only; others stay text) and
 * :emoji: shortcodes. The text is someone else's: nothing of it becomes HTML, so it can't run anything. HTML tags
 * GitHub would render are dropped and their text kept (<br> breaks the line, <b>/<strong> and <i>/<em> pairs are
 * bold and italic; <details> with its <summary> folds, closed unless it says open); others stay text. Images aren't
 * loaded (the page's Content-Security-Policy allows none from elsewhere): each shows its alt text as a label,
 * which is what badges say anyway; images in HTML are dropped, they're mostly logos. */
import { Fragment, type ReactNode, useEffect, useState } from "react";
import "./markdown.css";

type Align = "left" | "center" | "right" | undefined;
type Block =
  | { type: "heading"; level: number; text: string }
  | { type: "paragraph"; text: string }
  | { type: "code"; text: string; lang: string }
  | { type: "list"; ordered: boolean; start: number; items: Block[][] }
  | { type: "quote"; blocks: Block[] }
  | { type: "table"; head: string[]; align: Align[]; rows: string[][] }
  | { type: "details"; summary: string; open: boolean; blocks: Block[] }
  | { type: "rule" };

const ITEM = /^( *)([-*+]|\d{1,9}[.)])( +|$)(.*)$/;
const FENCE = /^ {0,3}(`{3,}|~{3,})\s*([\w+-]*)/;
const HEADING = /^ {0,3}(#{1,6})(?:\s+(.*?))?\s*#*\s*$/;
const RULE = /^ {0,3}([-*_])(\s*\1){2,}\s*$/;
const QUOTE = /^ {0,3}>/;
const DETAILS = /^ {0,3}<details(\s[^>]*)?>/i;
const SUMMARY = /^\s*<summary\b[^>]*>([\s\S]*?)<\/summary>/i;
const DELIMITER = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;

/** Tabs as four spaces, so indents compare. */
const untab = (line: string) => line.replace(/^\t+/, (t) => "    ".repeat(t.length));
const indent = (line: string) => /^ */.exec(line)?.[0].length ?? 0;

/** A table row's cells: split at pipes that aren't escaped; the outer pipes are optional. */
function cells(line: string): string[] {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  return s.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

const startsBlock = (line: string) =>
  FENCE.test(line) ||
  HEADING.test(line) ||
  QUOTE.test(line) ||
  RULE.test(line) ||
  ITEM.test(line) ||
  DETAILS.test(line);

/** The blocks of a Markdown text. */
export function parseBlocks(text: string): Block[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n").map(untab);
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }
    const fence = FENCE.exec(line);
    if (fence) {
      const pad = indent(line);
      const body: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith(fence[1])) {
        body.push(lines[i].slice(Math.min(pad, indent(lines[i]))));
        i++;
      }
      i++;
      blocks.push({ type: "code", text: body.join("\n"), lang: fence[2] });
      continue;
    }
    if (indent(line) >= 4) {
      const body: string[] = [];
      while (i < lines.length && (indent(lines[i]) >= 4 || !lines[i].trim()))
        body.push(lines[i++].slice(4));
      while (body.length && !body[body.length - 1].trim()) body.pop();
      blocks.push({ type: "code", text: body.join("\n"), lang: "" });
      continue;
    }
    if (line.trim().startsWith("<!--")) {
      while (i < lines.length && !lines[i].includes("-->")) i++;
      i++;
      continue;
    }
    const details = DETAILS.exec(line);
    if (details) {
      // Up to its </details>, nested ones counted; the <summary> at its start is the title.
      const body: string[] = [];
      let rest = line.slice(details.index + details[0].length);
      let depth = 1;
      i++;
      for (;;) {
        let end = -1;
        for (const m of rest.matchAll(/<(\/?)details\b[^>]*>/gi)) {
          depth += m[1] ? -1 : 1;
          if (!depth) {
            end = m.index;
            break;
          }
        }
        if (end >= 0 || i >= lines.length) {
          body.push(end >= 0 ? rest.slice(0, end) : rest);
          break;
        }
        body.push(rest);
        rest = lines[i++];
      }
      const inner = body.join("\n");
      const summary = SUMMARY.exec(inner);
      blocks.push({
        type: "details",
        summary: summary ? summary[1].trim() : "Details",
        open: /\sopen\b/i.test(details[1] ?? ""),
        blocks: parseBlocks(summary ? inner.slice(summary[0].length) : inner),
      });
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      blocks.push({ type: "heading", level: heading[1].length, text: heading[2] ?? "" });
      i++;
      continue;
    }
    if (RULE.test(line)) {
      blocks.push({ type: "rule" });
      i++;
      continue;
    }
    if (
      line.includes("|") &&
      DELIMITER.test(lines[i + 1] ?? "") &&
      cells(line).length === cells(lines[i + 1]).length
    ) {
      const head = cells(line);
      const align = cells(lines[i + 1]).map((c): Align => {
        const left = c.startsWith(":");
        const right = c.endsWith(":");
        return left && right ? "center" : right ? "right" : left ? "left" : undefined;
      });
      const rows: string[][] = [];
      i += 2;
      while (
        i < lines.length &&
        lines[i].trim() &&
        lines[i].includes("|") &&
        !startsBlock(lines[i])
      )
        rows.push(cells(lines[i++]));
      blocks.push({ type: "table", head, align, rows });
      continue;
    }
    if (QUOTE.test(line)) {
      const body: string[] = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        (QUOTE.test(lines[i]) || !startsBlock(lines[i]))
      )
        body.push(lines[i++].replace(/^ {0,3}>\s?/, ""));
      blocks.push({ type: "quote", blocks: parseBlocks(body.join("\n")) });
      continue;
    }
    const first = ITEM.exec(line);
    if (first) {
      const ordered = /\d/.test(first[2]);
      const base = first[1].length;
      const items: Block[][] = [];
      while (i < lines.length) {
        const item = ITEM.exec(lines[i]);
        if (!item || item[1].length !== base || /\d/.test(item[2]) !== ordered) break;
        // The item's content starts after its marker; lines indented that far (or further) belong to it.
        const inner = base + item[2].length + Math.max(1, Math.min(item[3].length, 4));
        const body = [item[4]];
        i++;
        while (i < lines.length) {
          const next = lines[i];
          if (!next.trim()) {
            const after = lines.slice(i + 1).find((l) => l.trim());
            if (after === undefined || indent(after) < inner) break;
            body.push("");
          } else if (indent(next) >= inner || (indent(next) > base && ITEM.test(next))) {
            body.push(next.slice(Math.min(inner, indent(next))));
          } else if (!startsBlock(next) && body[body.length - 1].trim()) {
            body.push(next.trim()); // a paragraph's lazy continuation
          } else break;
          i++;
        }
        items.push(parseBlocks(body.join("\n")));
        while (i < lines.length && !lines[i].trim()) {
          const after = lines.slice(i + 1).find((l) => l.trim());
          const again = after !== undefined ? ITEM.exec(after) : null;
          if (!again || again[1].length !== base) break;
          i++;
        }
      }
      blocks.push({
        type: "list",
        ordered,
        start: ordered ? Number.parseInt(first[2], 10) : 1,
        items,
      });
      continue;
    }
    const body: string[] = [];
    let setext: RegExpExecArray | null = null;
    while (i < lines.length && lines[i].trim()) {
      setext = body.length ? /^ {0,3}(=+|-+)\s*$/.exec(lines[i]) : null;
      if (body.length && !setext && startsBlock(lines[i])) break;
      body.push(lines[i++].trim());
      if (setext) break;
    }
    if (setext && body.length > 1)
      blocks.push({
        type: "heading",
        level: setext[1][0] === "=" ? 1 : 2,
        text: body.slice(0, -1).join(" "),
      });
    else blocks.push({ type: "paragraph", text: body.join("\n") });
  }
  return blocks;
}

const SAFE_URL = /^(https?:\/\/|mailto:)/i;
/** HTML GitHub renders in a README: the tags are dropped, their text kept. */
const HTML_TAGS =
  "a|abbr|b|br|center|code|dd|del|details|div|dl|dt|em|font|h[1-6]|hr|i|img|ins|kbd|li|ol|p|picture|pre|s|samp|small|source|span|strike|strong|sub|summary|sup|table|tbody|td|tfoot|th|thead|tr|tt|u|ul|var";
const INLINE = new RegExp(
  [
    /(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/.source, // 1, 2 code
    /<(https?:\/\/[^>\s]+)>/.source, // 3 autolink
    /<!--[\s\S]*?-->/.source, // comment
    "<(b|strong|i|em)>([\\s\\S]+?)<\\/\\4>", // 4 tag, 5 text: bold or italic (\4: in the whole pattern)
    `<\\/?(${HTML_TAGS})\\b[^>]*>`, // 6 tag
    /(!?)\[((?:[^[\]]|\[[^\]]*\])*)\]\(\s*<?([^)\s>]*)>?(?:\s+"[^"]*")?\s*\)/.source, // 7 !, 8 text, 9 url
    /\*\*(.+?)\*\*|__(.+?)__/.source, // 10, 11 bold
    /\*(?!\s)(.+?)\*|\b_(.+?)_\b/.source, // 12, 13 italic
    /\\([\\`*_{}[\]()#+\-.!|<>~])/.source, // 14 escape
    /\n/.source, // a line break inside a paragraph: a space
  ].join("|"),
  "gi",
);
const SHORTCODE = /:([a-z0-9_+-]+):/g;

/** The :name: shortcodes of text as emoji, those emoji knows. */
const withEmoji = (text: string, emoji?: Record<string, string>) =>
  emoji ? text.replace(SHORTCODE, (code, name: string) => emoji[name] ?? code) : text;

/** Inline Markdown as React nodes; emoji, once loaded, turns :name: shortcodes into emoji. */
export function inline(text: string, emoji?: Record<string, string>): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let k = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push(withEmoji(text.slice(last, m.index), emoji));
    last = m.index + m[0].length;
    const key = k++;
    if (m[2] !== undefined) out.push(<code key={key}>{m[2].replace(/\n/g, " ")}</code>);
    else if (m[3] !== undefined)
      out.push(
        <a key={key} href={m[3]} target="_blank" rel="noopener noreferrer nofollow">
          {m[3]}
        </a>,
      );
    else if (m[4] !== undefined) {
      const Tag = /^(b|strong)$/i.test(m[4]) ? "strong" : "em";
      out.push(<Tag key={key}>{inline(m[5], emoji)}</Tag>);
    } else if (m[6] !== undefined) {
      if (m[6].toLowerCase() === "br") out.push(<br key={key} />);
    } else if (m[8] !== undefined) {
      if (m[7])
        out.push(
          m[8].trim() ? (
            <span key={key} className="glodrik-markdown-image" title={m[9]}>
              {withEmoji(m[8], emoji)}
            </span>
          ) : null,
        );
      else if (SAFE_URL.test(m[9]))
        out.push(
          <a key={key} href={m[9]} target="_blank" rel="noopener noreferrer nofollow">
            {inline(m[8], emoji)}
          </a>,
        );
      else out.push(<Fragment key={key}>{inline(m[8], emoji)}</Fragment>);
    } else if (m[10] !== undefined || m[11] !== undefined)
      out.push(<strong key={key}>{inline(m[10] ?? m[11], emoji)}</strong>);
    else if (m[12] !== undefined || m[13] !== undefined)
      out.push(<em key={key}>{inline(m[12] ?? m[13], emoji)}</em>);
    else if (m[14] !== undefined) out.push(m[14]);
    else if (m[0] === "\n") out.push(" ");
  }
  if (last < text.length) out.push(withEmoji(text.slice(last), emoji));
  return out;
}

/** Whether inline Markdown shows anything: a paragraph of HTML tags only (a centred logo, say) doesn't. */
const shows = (text: string) =>
  text
    .replace(new RegExp(`<!--[\\s\\S]*?-->|<\\/?(${HTML_TAGS})\\b[^>]*>`, "gi"), "")
    .replace(/!\[\s*\]\([^)]*\)/g, "")
    .trim() !== "";

function Blocks({ blocks, emoji }: { blocks: Block[]; emoji?: Record<string, string> }) {
  return blocks.map((b, i) => {
    switch (b.type) {
      case "heading": {
        if (!shows(b.text)) return null;
        const H = `h${Math.min(6, b.level + 1)}` as "h2";
        return <H key={i}>{inline(b.text, emoji)}</H>;
      }
      case "paragraph":
        return shows(b.text) ? <p key={i}>{inline(b.text, emoji)}</p> : null;
      case "code":
        return (
          <pre key={i}>
            <code>{b.text}</code>
          </pre>
        );
      case "list": {
        const L = b.ordered ? "ol" : "ul";
        return (
          <L key={i} start={b.ordered && b.start !== 1 ? b.start : undefined}>
            {b.items.map((item, j) => (
              <li key={j}>
                {item[0]?.type === "paragraph" ? (
                  <>
                    {inline(item[0].text, emoji)}
                    <Blocks blocks={item.slice(1)} emoji={emoji} />
                  </>
                ) : (
                  <Blocks blocks={item} emoji={emoji} />
                )}
              </li>
            ))}
          </L>
        );
      }
      case "quote":
        return (
          <blockquote key={i}>
            <Blocks blocks={b.blocks} emoji={emoji} />
          </blockquote>
        );
      case "table":
        return (
          <div key={i} className="glodrik-markdown-table">
            <table>
              <thead>
                <tr>
                  {b.head.map((c, j) => (
                    <th key={j} style={{ textAlign: b.align[j] }}>
                      {inline(c, emoji)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((r, j) => (
                  <tr key={j}>
                    {b.head.map((_, n) => (
                      <td key={n} style={{ textAlign: b.align[n] }}>
                        {inline(r[n] ?? "", emoji)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      case "details":
        return (
          <details key={i} open={b.open || undefined}>
            <summary>{shows(b.summary) ? inline(b.summary, emoji) : "Details"}</summary>
            <Blocks blocks={b.blocks} emoji={emoji} />
          </details>
        );
      default:
        return <hr key={i} />;
    }
  });
}

let loaded: Record<string, string> | undefined;

/** GitHub's emoji names, loaded the first time a text uses a shortcode. */
function useEmoji(text: string) {
  const [emoji, setEmoji] = useState(loaded);
  useEffect(() => {
    if (emoji || !/:[a-z0-9_+-]+:/.test(text)) return;
    let current = true;
    import("gemoji").then((m) => {
      loaded = m.nameToEmoji;
      if (current) setEmoji(loaded);
    });
    return () => {
      current = false;
    };
  }, [text, emoji]);
  return emoji;
}

export function Markdown({ text }: { text: string }) {
  const emoji = useEmoji(text);
  return (
    <div className="glodrik-markdown">
      <Blocks blocks={parseBlocks(text)} emoji={emoji} />
    </div>
  );
}
