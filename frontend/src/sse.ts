// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Server-sent events over fetch (with the session cookie), read and parsed here: fetch reconnects with
// Last-Event-ID as this code decides, and a refused stream ends instead of retrying forever.

export interface SseMessage {
  id?: string;
  event: string;
  data: string;
}

/** Splits a text/event-stream into messages. Feed it chunks; it keeps partial lines. */
export class SseParser {
  private buffer = "";
  private msg: { id?: string; event?: string; data: string[] } = { data: [] };

  feed(chunk: string): SseMessage[] {
    this.buffer += chunk;
    const out: SseMessage[] = [];
    for (;;) {
      const nl = this.buffer.search(/\r\n|\r|\n/);
      if (nl < 0) break;
      const line = this.buffer.slice(0, nl);
      const sep = this.buffer.startsWith("\r\n", nl) ? 2 : 1;
      this.buffer = this.buffer.slice(nl + sep);
      if (line === "") {
        if (this.msg.data.length || this.msg.event) {
          out.push({
            id: this.msg.id,
            event: this.msg.event ?? "message",
            data: this.msg.data.join("\n"),
          });
        }
        this.msg = { data: [] };
        continue;
      }
      if (line.startsWith(":")) continue; // comment, e.g. keepalive
      const colon = line.indexOf(":");
      const field = colon < 0 ? line : line.slice(0, colon);
      let value = colon < 0 ? "" : line.slice(colon + 1);
      if (value.startsWith(" ")) value = value.slice(1);
      if (field === "data") this.msg.data.push(value);
      else if (field === "event") this.msg.event = value;
      else if (field === "id") this.msg.id = value;
    }
    return out;
  }
}

export class StreamRefused extends Error {
  constructor(public status: number) {
    super(`stream refused (${status})`);
  }
}

/**
 * Reads an SSE endpoint until it ends or signal aborts. Reconnects after
 * network errors with Last-Event-ID, so no event is lost or repeated.
 */
export async function streamEvents(
  url: string,
  onMessage: (m: SseMessage) => void,
  signal: AbortSignal,
): Promise<void> {
  let lastId: string | undefined;
  let ended = false;
  for (let attempt = 0; !ended && !signal.aborted; attempt++) {
    try {
      const headers: Record<string, string> = { Accept: "text/event-stream" };
      if (lastId) headers["Last-Event-ID"] = lastId;
      const r = await fetch(url, { headers, signal });
      if (r.status >= 400 && r.status < 500) throw new StreamRefused(r.status);
      if (!r.ok || !r.body) throw new Error(`stream answered ${r.status}`);
      const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
      const parser = new SseParser();
      attempt = 0;
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        for (const m of parser.feed(value)) {
          if (m.id) lastId = m.id;
          if (m.event === "end") ended = true;
          onMessage(m);
        }
      }
    } catch (e) {
      if (signal.aborted) return;
      if (e instanceof StreamRefused) throw e; // retrying won't help
    }
    if (!ended && !signal.aborted)
      await new Promise((r) => setTimeout(r, Math.min(1000 * 2 ** attempt, 10000)));
  }
}
