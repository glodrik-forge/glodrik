// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A gateway (jump host) where it's referred to (a host's or group's connection, a variable preview), with its
 * kind's icon. Gateways have no page of their own: for system admins it opens the gateway on the topology's
 * Gateways tab, for everyone else it's its name. */
import { useContext } from "react";
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import { MeContext } from "../me";
import { KindLink } from "./DetailCard";

export function GatewayLink({
  g,
  children,
}: {
  g: { id: string; name: string };
  children?: React.ReactNode;
}) {
  const me = useContext(MeContext);
  if (me?.is_admin) {
    return (
      <KindLink
        kind="gateway"
        to={`/topology?${new URLSearchParams({ tab: "gateways", component: `gateway:${g.id}` })}`}
      >
        {children ?? g.name}
      </KindLink>
    );
  }
  const Icon = KIND_ICONS.gateway;
  return (
    <span className="glodrik-kind-link">
      <Icon className={toneClass(KIND_TONES.gateway)} aria-hidden />
      <span>{children ?? g.name}</span>
    </span>
  );
}
