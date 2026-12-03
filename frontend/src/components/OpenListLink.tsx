// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The link to a whole list, from a card's heading or a kind's heading in search: "Open list →", never underlined
 * (app.css .glodrik-open-list, its colour in theme.css). `list` names the list for screen readers ("Open the failed
 * jobs list"), as several cards have one. */

import ArrowRightIcon from "@patternfly/react-icons/dist/esm/icons/arrow-right-icon";
import { Link, type LinkProps } from "react-router";

export function OpenListLink({
  list,
  className = "",
  ...props
}: Omit<LinkProps, "children"> & { list: string }) {
  return (
    <Link
      {...props}
      aria-label={`Open the ${list} list`}
      className={`glodrik-open-list ${className}`.trim()}
    >
      Open list
      <ArrowRightIcon aria-hidden="true" />
    </Link>
  );
}
