// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Date and time fields in the app's date format (format.ts), not the browser's: its date and time inputs follow the
 * system's locale (11/29/2026, 03:00 AM), whatever Glodrik shows elsewhere. Values stay YYYY-MM-DD and HH:MM. */
import { DatePicker, TimePicker } from "@patternfly/react-core";
import { dateFormat, datePattern, dateText, formatDate, parseDate } from "./format";

const NOT_A_DATE = new Date(Number.NaN);

/** A day, YYYY-MM-DD or "" (none). */
export function DateField({
  id,
  value,
  onChange,
  label,
  isDisabled,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  label?: string;
  isDisabled?: boolean;
}) {
  return (
    <DatePicker
      value={dateText(value)}
      placeholder={datePattern()}
      isDisabled={isDisabled}
      dateFormat={(d) => formatDate(d)}
      invalidFormatText={`A date as ${datePattern()}`}
      dateParse={(text) => {
        const iso = parseDate(text);
        return iso ? new Date(`${iso}T12:00:00`) : NOT_A_DATE;
      }}
      onChange={(_e, text) => {
        if (!text.trim()) onChange("");
        else {
          const iso = parseDate(text);
          if (iso) onChange(iso);
        }
      }}
      weekStart={dateFormat() === "us" ? 0 : 1}
      inputProps={{ id, "aria-label": label }}
      className="glodrik-date-field"
    />
  );
}

const pad = (n: number) => String(n).padStart(2, "0");

/** A time of the day, HH:MM; in 12-hour form where the format has it (us). */
export function TimeField({
  id,
  value,
  onChange,
  label,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  label?: string;
}) {
  const us = dateFormat() === "us";
  const [h, m] = value.split(":").map(Number);
  const shown =
    !value || h === undefined || m === undefined
      ? ""
      : us
        ? `${h % 12 || 12}:${pad(m)} ${h < 12 ? "AM" : "PM"}`
        : `${pad(h)}:${pad(m)}`;
  return (
    <TimePicker
      time={shown}
      width="100%"
      is24Hour={!us}
      stepMinutes={30}
      placeholder={us ? "hh:mm AM" : "HH:MM"}
      invalidFormatErrorMessage={us ? "A time as 3:00 PM" : "A time as 15:00"}
      onChange={(_e, _text, hour, minute, _s, valid) => {
        if (valid && hour !== undefined && minute !== undefined && hour >= 0)
          onChange(`${pad(hour)}:${pad(minute)}`);
      }}
      inputProps={{ id, "aria-label": label }}
      className="glodrik-date-field"
    />
  );
}
