/** The pieces of an object's form page (project, inventory): titled cards and field help. The layout (main column,
 * side column, footer bar) is in pages/project-form.css, shared by every form page. */
import { FormHelperText, HelperText, HelperTextItem, Title } from "@patternfly/react-core";
import "../pages/project-form.css";

export function Helper({ children }: { children: React.ReactNode }) {
  return <FormHelperText><HelperText><HelperTextItem>{children}</HelperTextItem></HelperText></FormHelperText>;
}

/** A form card: a titled section of the page. */
export function Section({ title, aside, children }: { title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="glodrik-panel glodrik-form-card" aria-label={title}>
      <header className="glodrik-form-card-head">
        <Title headingLevel="h2" size="xl">{title}</Title>
        {aside && <span className="glodrik-muted glodrik-small">{aside}</span>}
      </header>
      {children}
    </section>
  );
}
