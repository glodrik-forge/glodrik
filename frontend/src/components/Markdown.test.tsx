// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown, parseBlocks } from "./Markdown";

describe("Markdown", () => {
  it("splits blocks", () => {
    const blocks = parseBlocks(
      "# Title\n\nSome text\nmore\n\n- a\n- b\n\n```yaml\nx: 1\n```\n| A | B |\n|---|---|\n| 1 | 2 |",
    );
    expect(blocks.map((b) => b.type)).toEqual(["heading", "paragraph", "list", "code", "table"]);
    expect(blocks[1]).toEqual({ type: "paragraph", text: "Some text\nmore" });
  });

  it("renders no HTML and only safe links", () => {
    const { container } = render(
      <Markdown
        text={
          "<script>alert(1)</script> [ok](https://example.com) [bad](javascript:alert(1)) **b** `c`"
        }
      />,
    );
    expect(container.querySelector("script")).toBeNull();
    expect(container.textContent).toContain("<script>alert(1)</script>");
    const links = container.querySelectorAll("a");
    expect(links).toHaveLength(1);
    expect(links[0].getAttribute("href")).toBe("https://example.com");
    expect(screen.getByText("b").tagName).toBe("STRONG");
    expect(screen.getByText("c").tagName).toBe("CODE");
  });

  it("folds <details> under its summary, closed unless open, nested ones inside", () => {
    const { container } = render(
      <Markdown
        text={
          "| A |\n|---|\n| 1 |\n<details>\n<summary><b>🧩 Arguments</b></summary>\n\n### main\n" +
          "<b>name:</b> text\n<details open><summary>Inner</summary>x</details>\n</details>\n\n## After"
        }
      />,
    );
    const [outer, inner] = [...container.querySelectorAll("details")];
    expect(outer.open).toBe(false);
    expect(outer.querySelector("summary")?.textContent).toBe("🧩 Arguments");
    expect(outer.querySelector("summary strong")).not.toBeNull();
    expect(outer.querySelector("h4")?.textContent).toBe("main");
    expect(screen.getByText("name:").tagName).toBe("STRONG");
    expect(inner.open).toBe(true);
    expect(inner.parentElement).toBe(outer);
    expect(container.querySelector("table")?.contains(outer)).toBe(false);
    expect(container.querySelector(":scope > div > h3")?.textContent).toBe("After");
    expect(container.querySelector("script")).toBeNull();
  });

  it("renders tables without outer pipes, aligned, with escaped pipes", () => {
    const { container } = render(
      <Markdown
        text={
          "Name | Description | Tests\n--- | :---: | ---:\n[a](https://x.example)|One \\| two|ok"
        }
      />,
    );
    const cells = [...container.querySelectorAll("td")];
    expect(container.querySelectorAll("th")).toHaveLength(3);
    expect(cells.map((c) => c.textContent)).toEqual(["a", "One | two", "ok"]);
    expect(cells[1].style.textAlign).toBe("center");
    expect(cells[0].querySelector("a")?.getAttribute("href")).toBe("https://x.example");
  });

  it("shows badges as labels in their links and drops HTML images", () => {
    const { container } = render(
      <Markdown
        text={
          '# <img src="https://x.example/i.ico" alt="drawing" height="25"/> Title\n\n' +
          "[![Sanity Tests](https://x.example/badge.svg)](https://x.example/actions)"
        }
      />,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("h2")?.textContent?.trim()).toBe("Title");
    const link = container.querySelector("a");
    expect(link?.getAttribute("href")).toBe("https://x.example/actions");
    expect(link?.querySelector(".glodrik-markdown-image")?.textContent).toBe("Sanity Tests");
  });

  it("nests lists and keeps indented code", () => {
    const blocks = parseBlocks(
      "- Modules\n  - Monitoring\n    - Event Console\n- OMD\n\nRun:\n\n    ansible-doc x\n      y",
    );
    expect(blocks.map((b) => b.type)).toEqual(["list", "paragraph", "code"]);
    const { container } = render(
      <Markdown text={"- Modules\n  - Monitoring\n    - Event Console\n- OMD"} />,
    );
    expect(container.querySelectorAll("ul")).toHaveLength(3);
    expect(container.querySelector("ul ul ul li")?.textContent).toBe("Event Console");
    expect(blocks[2]).toEqual({ type: "code", text: "ansible-doc x\n  y", lang: "" });
  });

  it("turns shortcodes into emoji, but not in code", async () => {
    render(<Markdown text={"## :wrench: Installing\n\n`:wrench:` and :not_an_emoji:"} />);
    expect(await screen.findByText(/🔧 Installing/)).toBeTruthy();
    expect(screen.getByText(":wrench:").tagName).toBe("CODE");
    expect(screen.getByText(/:not_an_emoji:/)).toBeTruthy();
  });

  it("makes headings of underlined lines", () => {
    expect(
      parseBlocks("Title\n=====\n\nSub\n---").map((b) => b.type === "heading" && b.level),
    ).toEqual([1, 2]);
  });
});
