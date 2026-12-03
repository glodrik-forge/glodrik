// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { Alert, Modal, ModalBody, ModalHeader } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { type AuditPage, api } from "../api";
import { actionLabel, clientName } from "../audit";
import { useSort } from "../components/useSort";
import { formatTime } from "./format";
import { useLoad } from "./useLoad";

/** The user's own recent sign-ins, failed ones and sign-outs, to notice one that wasn't them. */
export function SignInsModal({ onClose }: { onClose: () => void }) {
  const log = useLoad((s) => api.get<AuditPage>("/me/sign-ins?limit=20", s), []);
  const { sorted, th } = useSort(log.data?.items ?? [], {
    time: (e) => -new Date(e.time).getTime(),
    what: (e) => actionLabel(e.action),
    from: (e) => e.forwarded_for?.split(",")[0]?.trim() || e.source,
    client: (e) => clientName(e.user_agent),
  });
  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="sign-ins-title">
      <ModalHeader
        title="Recent sign-ins"
        labelId="sign-ins-title"
        description="Your last 20 sign-ins, failed attempts with your username, and sign-outs. One you don't recognise? Change your password."
      />
      <ModalBody>
        {log.error && <Alert variant="danger" isInline isPlain title={log.error} />}
        <Table aria-label="Recent sign-ins" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("time")}>Time</Th>
              <Th sort={th("what")}>What</Th>
              <Th sort={th("from")}>From</Th>
              <Th sort={th("client")}>Client</Th>
            </Tr>
          </Thead>
          <Tbody>
            {sorted.map((e) => {
              const failed = e.action === "session.failed";
              return (
                <Tr key={e.id} className={failed ? "glodrik-row-failed" : undefined}>
                  <Td dataLabel="Time">{formatTime(e.time)}</Td>
                  <Td dataLabel="What">
                    {actionLabel(e.action)}
                    {failed && typeof e.changes.reason === "string" && (
                      <div className="glodrik-muted glodrik-small">{e.changes.reason}</div>
                    )}
                  </Td>
                  <Td dataLabel="From">
                    {e.forwarded_for?.split(",")[0]?.trim() || e.source || "–"}
                  </Td>
                  <Td dataLabel="Client">
                    <span title={e.user_agent ?? undefined}>{clientName(e.user_agent)}</span>
                  </Td>
                </Tr>
              );
            })}
          </Tbody>
        </Table>
      </ModalBody>
    </Modal>
  );
}
