import { Alert, Modal, ModalBody, ModalHeader } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, type AuditPage } from "../api";
import { actionLabel, clientName } from "../audit";
import { formatTime } from "./format";
import { useLoad } from "./useLoad";

/** The user's own recent sign-ins, failed ones and sign-outs, to notice one that wasn't them. */
export function SignInsModal({ onClose }: { onClose: () => void }) {
  const log = useLoad((s) => api.get<AuditPage>("/me/sign-ins?limit=20", s), []);
  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="sign-ins-title">
      <ModalHeader title="Recent sign-ins" labelId="sign-ins-title"
        description="Your last 20 sign-ins, failed attempts with your username, and sign-outs. One you don't recognise? Change your password." />
      <ModalBody>
        {log.error && <Alert variant="danger" isInline isPlain title={log.error} />}
        <Table aria-label="Recent sign-ins" variant="compact">
          <Thead><Tr><Th>Time</Th><Th>What</Th><Th>From</Th><Th>Client</Th></Tr></Thead>
          <Tbody>
            {(log.data?.items ?? []).map((e) => {
              const failed = e.action === "session.failed";
              return (
                <Tr key={e.id} className={failed ? "glodrik-row-failed" : undefined}>
                  <Td dataLabel="Time">{formatTime(e.time)}</Td>
                  <Td dataLabel="What">
                    {actionLabel(e.action)}
                    {failed && typeof e.changes.reason === "string" && <div className="glodrik-muted glodrik-small">{e.changes.reason}</div>}
                  </Td>
                  <Td dataLabel="From">{e.forwarded_for?.split(",")[0]?.trim() || e.source || "–"}</Td>
                  <Td dataLabel="Client"><span title={e.user_agent ?? undefined}>{clientName(e.user_agent)}</span></Td>
                </Tr>
              );
            })}
          </Tbody>
        </Table>
      </ModalBody>
    </Modal>
  );
}
