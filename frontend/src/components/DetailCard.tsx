// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** An object page's cards (project, host, inventory variables): a title with an optional Edit, and rows of term
 * and value. */
import { Button, Title } from "@patternfly/react-core";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import MinusCircleIcon from "@patternfly/react-icons/dist/esm/icons/minus-circle-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { Link } from "react-router";
import { type IconKind, KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import "./detail-card.css";

/** A card: a title with an optional Edit, rows of term and value, and optionally something across the card's
 * width after them (after: e.g. a table). */
export function Card({
  title,
  icon,
  subtitle,
  onEdit,
  action,
  children,
  className = "",
  after,
  headerDivider = children !== undefined,
}: {
  title: string;
  icon?: React.ReactNode;
  subtitle?: React.ReactNode;
  onEdit?: () => void;
  children?: React.ReactNode;
  /** At the heading's end instead of Edit: an OpenListLink. */
  action?: React.ReactNode;
  className?: string;
  after?: React.ReactNode;
  headerDivider?: boolean;
}) {
  return (
    <section className={`glodrik-panel glodrik-card ${className}`} aria-label={title}>
      <header className={`glodrik-card-head${headerDivider ? "" : " glodrik-card-head-tall"}`}>
        <div>
          <Title
            headingLevel="h2"
            size="lg"
            className={icon ? "glodrik-card-title-icon" : undefined}
          >
            {icon}
            {title}
          </Title>
          {subtitle && <div className="glodrik-muted glodrik-small">{subtitle}</div>}
        </div>
        {onEdit && (
          <Button variant="link" size="sm" icon={<PencilAltIcon />} onClick={onEdit}>
            Edit
          </Button>
        )}
        {action}
      </header>
      {children !== undefined && <dl className="glodrik-card-rows">{children}</dl>}
      {after && <div className="glodrik-card-after">{after}</div>}
    </section>
  );
}

export function Row({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <>
      <dt>{term}</dt>
      <dd>{children}</dd>
    </>
  );
}

export function SettingStatus({
  enabled,
  children,
}: {
  enabled: boolean;
  children?: React.ReactNode;
}) {
  return (
    <span
      className={`glodrik-badge glodrik-badge-compact glodrik-badge-${enabled ? "success" : "neutral"}`}
    >
      {enabled ? <CheckCircleIcon /> : <MinusCircleIcon />}
      {children ?? (enabled ? "Enabled" : "Disabled")}
    </span>
  );
}

/** A link to another object in a card's row, after its kind's icon (as in the navigation). */
export function KindLink({
  kind,
  to,
  className = "",
  icon,
  children,
}: {
  kind: IconKind;
  to: string;
  className?: string;
  children: React.ReactNode;
  /** A subtype's icon (a credential's type, credentialIcon), in the kind's tone. */
  icon?: (typeof KIND_ICONS)[IconKind];
}) {
  const Icon = icon ?? KIND_ICONS[kind];
  return (
    <span className="glodrik-kind-link">
      <Icon className={toneClass(KIND_TONES[kind])} aria-hidden />
      <Link to={to} className={className}>
        {children}
      </Link>
    </span>
  );
}
