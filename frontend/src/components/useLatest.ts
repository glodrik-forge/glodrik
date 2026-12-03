// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { type RefObject, useLayoutEffect, useRef } from "react";

/** The value of the latest render, for a timer or callback that runs later: a search's pause must not undo a filter
 * chosen meanwhile. */
export function useLatest<T>(value: T): RefObject<T> {
  const ref = useRef(value);
  useLayoutEffect(() => {
    ref.current = value;
  });
  return ref;
}
