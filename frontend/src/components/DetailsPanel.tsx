// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { Button, Title } from "@patternfly/react-core";
import TimesIcon from "@patternfly/react-icons/dist/esm/icons/times-icon";
import "./event-details.css";

/** A panel beside a list or map, with its close action in the heading. */
export function DetailsPanel({
  title,
  onClose,
  children,
  footer,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  return (
    <section className="glodrik-panel glodrik-event" aria-label={title}>
      <header className="glodrik-event-head">
        <Title headingLevel="h2" size="lg">
          {title}
        </Title>
        <Button
          variant="plain"
          aria-label="Close the details"
          icon={<TimesIcon />}
          onClick={onClose}
        />
      </header>
      <div className="glodrik-event-body">{children}</div>
      {footer && <footer className="glodrik-event-foot">{footer}</footer>}
    </section>
  );
}
