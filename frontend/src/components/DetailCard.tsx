/** An object page's cards (project, host, inventory variables): a title with an optional Edit, and rows of term
 * and value. The layout is in pages/project-detail.css, shared by every object page. */
import { Button, Title } from "@patternfly/react-core";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import "../pages/project-detail.css";

/** A card: a title with an optional Edit, and rows of term and value. */
export function Card({ title, onEdit, children, className = "" }: {
  title: string; onEdit?: () => void; children: React.ReactNode; className?: string;
}) {
  return (
    <section className={`glodrik-panel glodrik-card ${className}`} aria-label={title}>
      <header className="glodrik-card-head">
        <Title headingLevel="h2" size="lg">{title}</Title>
        {onEdit && <Button variant="link" size="sm" icon={<PencilAltIcon />} onClick={onEdit}>Edit</Button>}
      </header>
      <dl className="glodrik-card-rows">{children}</dl>
    </section>
  );
}

export function Row({ term, children }: { term: string; children: React.ReactNode }) {
  return <><dt>{term}</dt><dd>{children}</dd></>;
}

