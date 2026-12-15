// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { PageSection, Title } from "@patternfly/react-core";
import { useEffect } from "react";
import { Link } from "react-router";
import { type ErrorCode, errorHeading, errorText } from "../errorPages";
import { useLatest } from "./useLatest";

/** A page that can't be shown: nginx's error page in the app, with its image (public/errors). Those that may pass
 * (502, 503, 504, maintenance) try again every 30 seconds. */
export function ErrorPage({ code, retry }: { code: ErrorCode; retry?: () => void }) {
  const { text, reload } = errorText(code);
  const latest = useLatest(retry);
  useEffect(() => {
    if (!reload) return;
    const timer = setInterval(() => latest.current?.(), 30_000);
    return () => clearInterval(timer);
  }, [reload, latest]);
  return (
    <PageSection className="glodrik-error-page">
      <img src={`/errors/${code}.webp`} alt="" width={320} height={320} />
      <Title headingLevel="h1">{errorHeading(code)}</Title>
      <p className="glodrik-muted glodrik-error-text">{text}</p>
      <Link to="/overview">Go to the overview</Link>
    </PageSection>
  );
}
