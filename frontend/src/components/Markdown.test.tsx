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
    expect(blocks[1]).toEqual({ type: "paragraph", text: "Some text more" });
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
});
