// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A Teams notifier's Adaptive Card, shown roughly as Teams does (docs: design/notifications.md). Only the
 * elements Glodrik's cards use (api: teams.py): ColumnSet, Column, Container, RichTextBlock with TextRuns,
 * TextBlock, Image and Action.OpenUrl. Not a general renderer: unknown elements are left out. */
import type { CSSProperties, ReactNode } from "react";
import "./adaptive-card.css";

type Node = Record<string, unknown>;

const SIZES: Record<string, string> = {
  Small: "0.8rem",
  Default: "0.875rem",
  Medium: "1rem",
  Large: "1.25rem",
  ExtraLarge: "1.5rem",
};
const SPACING: Record<string, string> = {
  None: "0",
  Small: "4px",
  Default: "8px",
  Medium: "16px",
  Large: "24px",
};

function runStyle(r: Node): CSSProperties {
  return {
    fontWeight: r.weight === "Bolder" ? 700 : undefined,
    fontSize: SIZES[(r.size as string) ?? "Default"],
    fontStyle: r.italic ? "italic" : undefined,
    fontFamily: r.fontType === "Monospace" ? "var(--pf-t--global--font--family--mono)" : undefined,
  };
}

function runClass(r: Node): string {
  return [
    "glodrik-ac-run",
    r.color ? `glodrik-ac-${String(r.color).toLowerCase()}` : "",
    r.isSubtle ? "glodrik-ac-subtle" : "",
  ]
    .filter(Boolean)
    .join(" ");
}

function spacing(n: Node, first: boolean): CSSProperties {
  const top = first ? "0" : (SPACING[(n.spacing as string) ?? "Default"] ?? "8px");
  return n.separator && !first
    ? { marginTop: top, paddingTop: top, borderTop: "1px solid var(--glodrik-ac-line)" }
    : { marginTop: top };
}

function Element({ n, first }: { n: Node; first: boolean }): ReactNode {
  const style = spacing(n, first);
  switch (n.type) {
    case "RichTextBlock":
      return (
        <div style={style} className="glodrik-ac-text">
          {((n.inlines as Node[]) ?? []).map((r, i) => (
            <span key={i} className={runClass(r)} style={runStyle(r)}>
              {String(r.text ?? "")}
            </span>
          ))}
        </div>
      );
    case "TextBlock":
      return (
        <div style={{ ...style, ...runStyle(n) }} className={runClass(n)}>
          {String(n.text ?? "")}
        </div>
      );
    case "Image":
      return (
        <img
          src={String(n.url)}
          alt={String(n.altText ?? "")}
          style={{ ...style, width: String(n.width ?? "auto"), display: "block" }}
        />
      );
    case "Container":
      return (
        <div style={style} className={n.style === "emphasis" ? "glodrik-ac-emphasis" : undefined}>
          <Items items={n.items as Node[]} />
        </div>
      );
    case "ColumnSet":
      return (
        <div style={style} className="glodrik-ac-columns">
          {((n.columns as Node[]) ?? []).map((c, i) => {
            const w = String(c.width ?? "stretch");
            const flex: CSSProperties =
              w === "auto"
                ? { flex: "0 0 auto" }
                : w.endsWith("px")
                  ? { flex: `0 0 ${w}` }
                  : { flex: "1 1 0" };
            const sep: CSSProperties =
              c.separator && i
                ? {
                    borderLeft: "1px solid var(--glodrik-ac-line)",
                    paddingLeft: "12px",
                    marginLeft: "4px",
                  }
                : {};
            return (
              <div
                key={i}
                style={{
                  ...flex,
                  ...sep,
                  minWidth: 0,
                  alignSelf: c.verticalContentAlignment === "Center" ? "center" : undefined,
                }}
              >
                <Items items={c.items as Node[]} />
              </div>
            );
          })}
        </div>
      );
    default:
      return null;
  }
}

function Items({ items }: { items?: Node[] }) {
  return (
    <>
      {(items ?? []).map((n, i) => (
        <Element key={i} n={n} first={i === 0} />
      ))}
    </>
  );
}

export function AdaptiveCardView({ card }: { card: Node }) {
  const actions = (card.actions as Node[] | undefined) ?? [];
  return (
    <div className="glodrik-ac-frame">
      <div className="glodrik-ac-card">
        <Items items={card.body as Node[]} />
        {actions.length > 0 && (
          <div className="glodrik-ac-actions">
            {actions.map((a, i) => (
              <a
                key={i}
                href={String(a.url)}
                target="_blank"
                rel="noreferrer"
                className="glodrik-ac-action"
              >
                {String(a.title)}
              </a>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
