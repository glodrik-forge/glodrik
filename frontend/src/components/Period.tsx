// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The Statistics tabs' period: a preset ending now, or days of one's own; its toolbar group (dates, presets). */

import {
  Flex,
  ToggleGroup,
  ToggleGroupItem,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import { useMemo, useState } from "react";
import { DateField } from "./DateField";

type Range = "24h" | "7d" | "30d" | "custom";
const RANGES: { key: Range; label: string; ms: number }[] = [
  { key: "24h", label: "24 hours", ms: 864e5 },
  { key: "7d", label: "7 days", ms: 7 * 864e5 },
  { key: "30d", label: "30 days", ms: 30 * 864e5 },
];
const DAY = 864e5;
const isoDate = (d: Date) =>
  new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 10);

export function usePeriod() {
  const [range, setRange] = useState<Range>("30d");
  const [custom, setCustom] = useState(() => ({
    from: isoDate(new Date(Date.now() - 30 * DAY)),
    to: isoDate(new Date()),
  }));
  // Presets end now, rounded up to the minute (so it doesn't change on every render, and the jobs of this
  // minute count).
  const [now] = useState(() => Math.ceil(Date.now() / 60e3) * 60e3);
  const period = useMemo(() => {
    if (range === "custom") {
      const start = new Date(`${custom.from}T00:00:00`).getTime();
      const end = new Date(`${custom.to}T00:00:00`).getTime() + DAY;
      return { start, end };
    }
    const ms = RANGES.find((r) => r.key === range)!.ms;
    return { start: now - ms, end: now };
  }, [range, custom, now]);
  const valid =
    Number.isFinite(period.start) && Number.isFinite(period.end) && period.start < period.end;
  return { range, setRange, custom, setCustom, period, valid };
}

export function PeriodPicker({ p, id }: { p: ReturnType<typeof usePeriod>; id: string }) {
  return (
    <ToolbarGroup align={{ default: "alignEnd" }}>
      {p.range === "custom" && (
        <ToolbarItem>
          <Flex
            gap={{ default: "gapSm" }}
            alignItems={{ default: "alignItemsCenter" }}
            flexWrap={{ default: "nowrap" }}
          >
            <DateField
              id={`${id}-from`}
              label="From"
              value={p.custom.from}
              onChange={(v) => p.setCustom((c) => ({ ...c, from: v }))}
            />
            <span className="glodrik-muted">to</span>
            <DateField
              id={`${id}-to`}
              label="To"
              value={p.custom.to}
              onChange={(v) => p.setCustom((c) => ({ ...c, to: v }))}
            />
          </Flex>
        </ToolbarItem>
      )}
      <ToolbarItem>
        <ToggleGroup aria-label="Period">
          {RANGES.map((r) => (
            <ToggleGroupItem
              key={r.key}
              text={r.label}
              isSelected={p.range === r.key}
              onChange={() => p.setRange(r.key)}
            />
          ))}
          <ToggleGroupItem
            text="Custom"
            isSelected={p.range === "custom"}
            onChange={() => p.setRange("custom")}
          />
        </ToggleGroup>
      </ToolbarItem>
    </ToolbarGroup>
  );
}
