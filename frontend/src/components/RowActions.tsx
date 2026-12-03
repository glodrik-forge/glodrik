// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A table row's actions (AGENTS.md, "Tables"), the same on every list: the row's main action if it has one
 * (Sync, Launch, Send a test) and Edit, both plain icon buttons with a tooltip, then the "⋮" (RowMenu) with the
 * rarer actions and, last and red, Delete: behind the menu, so it isn't one click away. Edit and Delete show only
 * where the user may do them; a Delete that can't be done now (a host from a source) is disabled with its reason. */

import { Button, Flex, Tooltip } from "@patternfly/react-core";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { Fragment } from "react";
import { Link } from "react-router";
import { RowMenu, type RowMenuItem } from "./RowMenu";

/** A row's main action as an icon: what the tooltip and screen readers say, e.g. "Sync". */
export interface RowAction {
  label: string;
  icon: React.ReactNode;
  onClick: () => void;
  disabled?: boolean;
}

export function RowActions({
  name,
  main,
  edit,
  remove,
  more = [],
}: {
  name: string;
  /** One main action, or a few (an ordered list's Move up and Move down). */
  main?: RowAction | false | RowAction[];
  /** Its edit page (a link, so it can open in a new tab) or what opens its edit dialog. */
  edit?: string | (() => void) | false;
  /** Asks before deleting (ConfirmModal); `{ disabled }`: why it can't be deleted now. */
  remove?: (() => void) | { disabled: string } | false;
  more?: (RowMenuItem | false | null | undefined)[];
}) {
  const icon = (label: string, iconNode: React.ReactNode, props: object) => (
    <Tooltip content={label}>
      <Button
        variant="plain"
        size="sm"
        icon={iconNode}
        aria-label={`${label} ${name}`}
        {...props}
      />
    </Tooltip>
  );
  const editTo = edit;
  return (
    <Flex
      gap={{ default: "gapXs" }}
      flexWrap={{ default: "nowrap" }}
      justifyContent={{ default: "justifyContentFlexEnd" }}
      alignItems={{ default: "alignItemsCenter" }}
      className="glodrik-row-actions"
    >
      {(Array.isArray(main) ? main : main ? [main] : []).map((m) => (
        <Fragment key={m.label}>
          {icon(m.label, m.icon, { onClick: m.onClick, isAriaDisabled: m.disabled })}
        </Fragment>
      ))}
      {editTo &&
        icon(
          "Edit",
          <PencilAltIcon />,
          typeof editTo === "string"
            ? { component: (props: object) => <Link {...props} to={editTo} /> }
            : { onClick: editTo },
        )}
      <RowMenu
        name={name}
        items={[
          ...more,
          remove && {
            label: "Delete",
            danger: true,
            onClick: typeof remove === "function" ? remove : () => {},
            disabled: typeof remove === "function" ? false : remove.disabled,
          },
        ]}
      />
    </Flex>
  );
}
