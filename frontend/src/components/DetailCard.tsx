/** An object page's cards (project, host, inventory variables): a title with an optional Edit, and rows of term
 * and value. */
import { Button, Title } from "@patternfly/react-core";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import MinusCircleIcon from "@patternfly/react-icons/dist/esm/icons/minus-circle-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import "./detail-card.css";

/** A card: a title with an optional Edit, rows of term and value, and optionally something across the card's
 * width after them (after: e.g. a table). */
export function Card({ title, subtitle, onEdit, children, className = "", after }: {
  title: string; subtitle?: React.ReactNode; onEdit?: () => void; children?: React.ReactNode;
  className?: string; after?: React.ReactNode;
}) {
  return (
    <section className={`glodrik-panel glodrik-card ${className}`} aria-label={title}>
      <header className={`glodrik-card-head${children === undefined ? " glodrik-card-head-tall" : ""}`}>
        <div>
          <Title headingLevel="h2" size="lg">{title}</Title>
          {subtitle && <div className="glodrik-muted glodrik-small">{subtitle}</div>}
        </div>
        {onEdit && <Button variant="link" size="sm" icon={<PencilAltIcon />} onClick={onEdit}>Edit</Button>}
      </header>
      {children !== undefined && <dl className="glodrik-card-rows">{children}</dl>}
      {after && <div className="glodrik-card-after">{after}</div>}
    </section>
  );
}

export function Row({ term, children }: { term: string; children: React.ReactNode }) {
  return <><dt>{term}</dt><dd>{children}</dd></>;
}

export function SettingStatus({ enabled, children }: { enabled: boolean; children?: React.ReactNode }) {
  return (
    <span className={`glodrik-badge glodrik-badge-compact glodrik-badge-${enabled ? "success" : "neutral"}`}>
      {enabled ? <CheckCircleIcon /> : <MinusCircleIcon />}{children ?? (enabled ? "Enabled" : "Disabled")}
    </span>
  );
}

