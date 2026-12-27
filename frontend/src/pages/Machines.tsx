// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Administration › Topology › Machines: the machines Glodrik is installed on, as the installer registered them,
// and their update: one after the other, each by a job of the pre-defined template "Update Glodrik".

import {
  Alert,
  Button,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  Radio,
  TextInput,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import ArrowCircleUpIcon from "@patternfly/react-icons/dist/esm/icons/arrow-circle-up-icon";
import ServerIcon from "@patternfly/react-icons/dist/esm/icons/server-icon";
import StopCircleIcon from "@patternfly/react-icons/dist/esm/icons/stop-circle-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useState } from "react";
import { Link } from "react-router";
import { api, type Zone } from "../api";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { formatAgo, formatTime } from "../components/format";
import { RowActions } from "../components/RowActions";
import { StatusLabel } from "../components/StatusLabel";
import { useSort } from "../components/useSort";
import { names } from "../rollingUpdate";
import {
  type Machine,
  type Machines,
  releasesText,
  serviceNames,
  stepDetails,
  type UpdateRun,
  type UpdateTo,
  updateChoices,
  updateLook,
} from "../updates";
import { zoneName } from "./HostForm";

const muted = (text = "–") => <span className="glodrik-muted">{text}</span>;

export function MachinesTab({
  data,
  zones,
  state,
  identity,
  onChange,
  onError,
}: {
  data: Machines;
  zones: Zone[];
  /** A machine's state and name as the topology's other tabs show theirs. */
  state: (m: Machine) => React.ReactNode;
  identity: (m: Machine, note: string | null) => React.ReactNode;
  onChange: () => void;
  onError: (error: string | null) => void;
}) {
  const [updating, setUpdating] = useState<Machine[] | null>(null);
  const [forgetting, setForgetting] = useState<Machine | null>(null);
  const { machines, releases, run } = data;
  const busy = run?.status === "running";
  const ready = machines.filter((m) => !m.obstacle);
  const { sorted, th } = useSort(
    machines,
    {
      name: (m) => m.name,
      services: serviceNames,
      state: (m) => (m.online === null ? 1 : m.online ? 0 : 2),
      version: (m) => m.version,
      zone: (m) => zoneName(zones, m.zone_id),
      credential: (m) => m.credential_name ?? "",
    },
    { key: "name", dir: "asc" },
  );
  async function check() {
    onError(null);
    try {
      await api.post("/machines/check-releases", {});
      onChange();
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <>
      <div className="glodrik-machines">
        {run && <UpdateProgress run={run} onChange={onChange} />}
        <div className="glodrik-panel">
          <Toolbar>
            <ToolbarContent>
              <ToolbarItem alignSelf="center">
                <span className="glodrik-strong">{releasesText(releases)}</span>
                {releases.checked_at && (
                  <Tooltip content={formatTime(releases.checked_at)}>
                    <span className="glodrik-muted" tabIndex={0}>
                      checked {formatAgo(releases.checked_at)}
                    </span>
                  </Tooltip>
                )}
              </ToolbarItem>
              <ToolbarGroup align={{ default: "alignEnd" }}>
                <ToolbarItem>
                  <Button
                    variant="secondary"
                    icon={<SyncIcon />}
                    isLoading={releases.checking}
                    isDisabled={releases.checking}
                    onClick={() => void check()}
                  >
                    Check for updates
                  </Button>
                </ToolbarItem>
                <ToolbarItem>
                  <Button
                    icon={<ArrowCircleUpIcon />}
                    isDisabled={busy || !ready.length}
                    onClick={() => setUpdating(ready)}
                  >
                    Update all
                  </Button>
                </ToolbarItem>
              </ToolbarGroup>
            </ToolbarContent>
          </Toolbar>
          {releases.error && (
            <Alert
              variant="warning"
              isInline
              isPlain
              title={`The available versions couldn't be listed: ${releases.error}`}
            />
          )}
          <Table aria-label="Machines" variant="compact">
            <Thead>
              <Tr>
                <Th sort={th("name")}>Machine</Th>
                <Th sort={th("services")} modifier="nowrap">
                  Runs
                </Th>
                <Th sort={th("state")} modifier="nowrap">
                  State
                </Th>
                <Th sort={th("version")} modifier="nowrap">
                  Version
                </Th>
                <Th sort={th("zone")} modifier="nowrap">
                  Zone
                </Th>
                <Th sort={th("credential")} modifier="nowrap">
                  Credential
                </Th>
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {sorted.map((m) => {
                const host =
                  m.host_id && data.inventory_id
                    ? `/inventories/${data.inventory_id}/hosts/${m.host_id}`
                    : null;
                return (
                  <Tr key={m.id}>
                    <Td dataLabel="Machine">
                      {identity(m, m.obstacle && `Can't be updated here. ${m.obstacle}`)}
                    </Td>
                    <Td dataLabel="Runs" modifier="nowrap">
                      {serviceNames(m)}
                    </Td>
                    <Td dataLabel="State">{state(m)}</Td>
                    <Td dataLabel="Version" className="glodrik-mono">
                      {m.version}
                    </Td>
                    <Td dataLabel="Zone" modifier="nowrap">
                      {zoneName(zones, m.zone_id)}
                    </Td>
                    <Td dataLabel="Credential" modifier="nowrap">
                      {host ? (
                        <Link to={host}>{m.credential_name ?? "Set a credential"}</Link>
                      ) : (
                        (m.credential_name ?? muted())
                      )}
                    </Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions
                        name={m.name}
                        main={{
                          label: "Update",
                          icon: <ArrowCircleUpIcon />,
                          onClick: () => setUpdating([m]),
                          disabled: busy || Boolean(m.obstacle),
                        }}
                        more={[
                          {
                            label: "Forget",
                            danger: true,
                            onClick: () => setForgetting(m),
                            disabled: busy && "An update is running",
                          },
                        ]}
                      />
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
        </div>
      </div>
      {updating && (
        <UpdateModal
          machines={updating}
          left={updating.length > 1 ? machines.filter((m) => m.obstacle) : []}
          data={data}
          onClose={() => setUpdating(null)}
          onDone={() => {
            setUpdating(null);
            onChange();
          }}
        />
      )}
      {forgetting && (
        <ConfirmModal
          title="Forget machine?"
          confirm="Forget machine"
          icon={<TrashIcon />}
          action={() => api.delete(`/machines/${forgetting.id}`)}
          onClose={() => setForgetting(null)}
          onDone={() => {
            setForgetting(null);
            onChange();
          }}
        >
          <DialogObject
            label="Machine"
            icon={<ServerIcon className="glodrik-tone-admin" aria-hidden />}
            name={forgetting.name}
          />
          <p>The installer adds it again as long as its inventory has it.</p>
        </ConfirmModal>
      )}
    </>
  );
}

/** The running update, else the last one: its machines in their order, each with its job. */
function UpdateProgress({ run, onChange }: { run: UpdateRun; onChange: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const running = run.status === "running";
  async function stop() {
    setError(null);
    try {
      await api.post(`/updates/${run.id}/stop`, {});
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <div className="glodrik-panel">
      <Toolbar>
        <ToolbarContent>
          <ToolbarItem alignSelf="center">
            <Title headingLevel="h2" size="md">
              Update to Glodrik {run.version}
            </Title>
          </ToolbarItem>
          <ToolbarItem alignSelf="center">
            <StatusLabel {...updateLook(run.status)} />
          </ToolbarItem>
          <ToolbarItem alignSelf="center">
            <span className="glodrik-muted">
              {run.launched_by ? `${run.launched_by} · ` : ""}
              {formatTime(run.created_at)}
            </span>
          </ToolbarItem>
          {running && (
            <ToolbarItem align={{ default: "alignEnd" }}>
              <Button
                variant="secondary"
                icon={<StopCircleIcon />}
                isDisabled={run.stop_requested}
                onClick={() => void stop()}
              >
                {run.stop_requested ? "Stops after this machine" : "Stop after this machine"}
              </Button>
            </ToolbarItem>
          )}
        </ToolbarContent>
      </Toolbar>
      {error && <Alert variant="danger" isInline isPlain title={error} />}
      <Table aria-label={`Update to Glodrik ${run.version}`} variant="compact">
        <Thead>
          <Tr>
            <Th>Machine</Th>
            <Th>State</Th>
            <Th>From</Th>
            <Th>Job</Th>
            <Th>Details</Th>
          </Tr>
        </Thead>
        <Tbody>
          {run.steps.map((x) => (
            <Tr key={x.id}>
              <Td dataLabel="Machine" className="glodrik-strong">
                {x.name}
              </Td>
              <Td dataLabel="State">
                <StatusLabel {...updateLook(x.status)} />
              </Td>
              <Td dataLabel="From" className="glodrik-mono">
                {x.from_version}
              </Td>
              <Td dataLabel="Job">
                {x.job_id ? <Link to={`/jobs/${x.job_id}`}>#{x.job_number}</Link> : muted()}
              </Td>
              <Td dataLabel="Details" className="glodrik-break">
                {stepDetails(x)}
              </Td>
            </Tr>
          ))}
        </Tbody>
      </Table>
    </div>
  );
}

function UpdateModal({
  machines,
  left,
  data,
  onClose,
  onDone,
}: {
  machines: Machine[];
  /** Updating all: the machines that can't be. */
  left: Machine[];
  data: Machines;
  onClose: () => void;
  onDone: () => void;
}) {
  const [to, setTo] = useState<UpdateTo>("minor");
  const [version, setVersion] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const all = machines.length > 1;
  const valid = to !== "version" || /^\d+\.\d+\.\d+\S*$/.test(version.trim());
  async function start(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/machines/update", {
        machine_ids: all ? null : machines.map((m) => m.id),
        update_to: to,
        version: to === "version" ? version.trim() : null,
      });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }
  return (
    <Modal
      variant="small"
      isOpen
      onClose={busy ? undefined : onClose}
      aria-labelledby="update-title"
    >
      <ModalHeader
        title={all ? "Update all machines" : `Update ${machines[0].name}`}
        labelId="update-title"
      />
      <ModalBody className="glodrik-dialog-body">
        <Form id="update-form" onSubmit={start}>
          {error && <Alert variant="danger" isInline title={error} />}
          <ul className="glodrik-panel glodrik-dialog-list" aria-label="Machines to update">
            {machines.map((m) => (
              <li key={m.id}>
                <ServerIcon className="glodrik-tone-admin" aria-hidden />
                <span className="glodrik-break">
                  <span className="glodrik-strong">{m.name}</span>
                  <span className="glodrik-muted"> · {serviceNames(m)}</span>
                </span>
                <span className="glodrik-dialog-chip glodrik-chip glodrik-mono">{m.version}</span>
              </li>
            ))}
          </ul>
          <FormGroup label="Version" role="radiogroup" fieldId="update-to">
            {updateChoices(data.releases).map((c) => (
              <Radio
                key={c.value}
                id={`update-${c.value}`}
                name="update-to"
                label={c.label}
                isChecked={to === c.value}
                onChange={() => setTo(c.value)}
                body={
                  c.value === "version" &&
                  to === "version" && (
                    <TextInput
                      id="update-version"
                      aria-label="Version"
                      value={version}
                      className="glodrik-mono"
                      onChange={(_e, v) => setVersion(v)}
                      validated={!version || valid ? "default" : "error"}
                    />
                  )
                }
              />
            ))}
          </FormGroup>
          <Alert
            variant="warning"
            isInline
            title={
              machines.some((m) => m.services.includes("glodrik"))
                ? "Back up the database and the secrets first"
                : "Running jobs may be stopped"
            }
          >
            <p>
              {all ? "The machines are updated one after the other. Jobs" : "Jobs"} running on a
              machine, or through a gateway, get 5 minutes to finish and are then stopped.
            </p>
            {left.length > 0 && (
              <p>
                {names(left.map((m) => m.name))} can't be updated here: run the installer for{" "}
                {left.length > 1 ? "them" : "it"}.
              </p>
            )}
          </Alert>
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="update-form"
          icon={<ArrowCircleUpIcon />}
          isLoading={busy}
          isDisabled={busy || !valid}
        >
          {all ? "Update all" : "Update"}
        </Button>
      </ModalFooter>
    </Modal>
  );
}
