// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A Slack notifier's message, shown roughly as Slack does (docs: design/notifications.md). Only the blocks
 * Glodrik's messages use (api: slack.py): header, context, section (plain text, or mrkdwn with *bold* and
 * <url|label> links), rich_text (sections with bold and code, preformatted) and divider. Emoji codes show as
 * the few emoji Glodrik uses. */
import type { ReactNode } from "react";
import { LogoMark } from "./Logo";
import "./adaptive-card.css";

type Node = Record<string, unknown>;

const EMOJI: Record<string, string> = {
  ":white_check_mark:": "✅",
  ":x:": "❌",
  ":warning:": "⚠️",
  ":information_source:": "ℹ️",
  ":large_blue_circle:": "🔵",
  ":red_circle:": "🔴",
  ":large_orange_circle:": "🟠",
};
const emoji = (s: string) => s.replace(/:[a-z_]+:/g, (m) => EMOJI[m] ?? m);

/** Slack's mrkdwn as Glodrik writes it: *bold*, <url|label>, &amp; &lt; &gt;. */
function Mrkdwn({ text }: { text: string }) {
  const out: ReactNode[] = [];
  const re = /<([^|>]+)\|([^>]+)>|\*([^*]+)\*/g;
  let at = 0;
  const plain = (s: string) =>
    emoji(s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&"));
  for (let m = re.exec(text); m; m = re.exec(text)) {
    out.push(plain(text.slice(at, m.index)));
    if (m[1])
      out.push(
        <a key={m.index} href={plain(m[1])} target="_blank" rel="noreferrer">
          {plain(m[2])}
        </a>,
      );
    else
      out.push(
        <strong key={m.index}>
          <Mrkdwn text={m[3]} />
        </strong>,
      );
    at = m.index + m[0].length;
  }
  out.push(plain(text.slice(at)));
  return <>{out}</>;
}

function Text({ t }: { t: Node }) {
  return t.type === "mrkdwn" ? (
    <Mrkdwn text={String(t.text)} />
  ) : (
    <>{t.emoji === false ? String(t.text) : emoji(String(t.text))}</>
  );
}

function Rich({ el }: { el: Node }) {
  const parts = (el.elements as Node[]) ?? [];
  if (el.type === "rich_text_preformatted") {
    return <pre className="glodrik-slack-pre">{parts.map((p) => String(p.text)).join("")}</pre>;
  }
  return (
    <div className="glodrik-slack-text">
      {parts.map((p, i) => {
        const style = (p.style as Record<string, boolean> | undefined) ?? {};
        const text = String(p.text);
        return style.code ? (
          <code key={i}>{text}</code>
        ) : style.bold ? (
          <strong key={i}>{text}</strong>
        ) : (
          <span key={i}>{text}</span>
        );
      })}
    </div>
  );
}

function Block({ b }: { b: Node }): ReactNode {
  switch (b.type) {
    case "header":
      return (
        <div className="glodrik-slack-header">
          <Text t={b.text as Node} />
        </div>
      );
    case "context":
      return (
        <div className="glodrik-slack-context">
          {((b.elements as Node[]) ?? []).map((e, i) => (
            <Text key={i} t={e} />
          ))}
        </div>
      );
    case "section":
      return (
        <div className="glodrik-slack-text">
          <Text t={b.text as Node} />
        </div>
      );
    case "rich_text":
      return (
        <>
          {((b.elements as Node[]) ?? []).map((e, i) => (
            <Rich key={i} el={e} />
          ))}
        </>
      );
    case "divider":
      return <hr className="glodrik-slack-divider" />;
    default:
      return null;
  }
}

export function SlackMessageView({ message }: { message: Node }) {
  return (
    <div className="glodrik-ac-frame">
      <div className="glodrik-slack">
        <LogoMark className="glodrik-slack-avatar" />
        <div className="glodrik-slack-body">
          <div>
            <strong>Glodrik</strong> <span className="glodrik-slack-app">APP</span>
          </div>
          {((message.blocks as Node[]) ?? []).map((b, i) => (
            <Block key={i} b={b} />
          ))}
        </div>
      </div>
    </div>
  );
}
