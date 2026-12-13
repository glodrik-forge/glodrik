// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Organization page's Galaxy servers tab (docs: design/projects.md): the Galaxy and Automation Hub servers syncs
// install projects' requirements from, in order, as one list like the other tabs (how they're used beside the
// toolbar, Add Galaxy server at its end). They're credentials of the type Galaxy the organization owns or is shared;
// organization admins add, order and remove them. The entry "library" is the organization's own Library (docs:
// design/library.md#installing), first for new organizations; jobs reach it with a token of their own.

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  Popover,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import ArrowDownIcon from "@patternfly/react-icons/dist/esm/icons/arrow-down-icon";
import ArrowUpIcon from "@patternfly/react-icons/dist/esm/icons/arrow-up-icon";
import OutlinedQuestionCircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-question-circle-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useState } from "react";
import { api, type Credential, can, type Organization } from "../api";
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import { libraryUrl } from "../library";
import { whyNot } from "../owners";
import { ConfirmModal, DialogObject } from "./ConfirmModal";
import { CredentialIcon, CredentialLink, credentialOption } from "./CredentialIcon";
import { KindLink } from "./DetailCard";
import { MenuSelect } from "./FormCard";
import { RowActions } from "./RowActions";
import { TableFooter, usePaging } from "./TableFooter";
import { useLoad } from "./useLoad";

/** The Library's entry in galaxy_credential_ids. */
export const LIBRARY_SERVER = "library";
const LibraryIcon = KIND_ICONS.collection;

/** The Library as a server's name: a link to its collections. */
export function LibraryServerLink() {
  return (
    <KindLink kind="collection" to="/library/collections">
      Library
    </KindLink>
  );
}

export function GalaxyServers({ org, onChange }: { org: Organization; onChange: () => void }) {
  const creds = useLoad(
    (s) => api.get<Credential[]>(`/credentials?organization=${org.id}`, s),
    [org.id],
  );
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<string | null>(null);
  const admin = can(org, "admin");
  const ids = org.galaxy_credential_ids;
  const paging = usePaging(ids);
  const byId = Object.fromEntries(
    (creds.data ?? []).filter((c) => c.kind === "galaxy").map((c) => [c.id, c]),
  );
  // The organization's own Galaxy servers: others are offered greyed out, with why.
  const addable = Object.values(byId).filter((c) => !ids.includes(c.id) && can(c, "use"));
  const libraryMissing = !ids.includes(LIBRARY_SERVER);
  const name = (id: string) =>
    id === LIBRARY_SERVER ? "Library" : (byId[id]?.name ?? "a credential not visible to you");

  async function save(next: string[]) {
    setError(null);
    try {
      await api.patch(`/organizations/${org.id}`, { galaxy_credential_ids: next });
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  const move = (i: number, d: number) => {
    const next = [...ids];
    [next[i], next[i + d]] = [next[i + d]!, next[i]!];
    void save(next);
  };

  return (
    <>
      {(error || creds.error) && (
        <Alert variant="danger" isInline title={error ?? creds.error} className="pf-v6-u-mb-md" />
      )}
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem>
              <GalaxyHelp />
            </ToolbarItem>
            {admin && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                {libraryMissing || addable.some((c) => !whyNot(c, null)) ? (
                  <Button variant="secondary" icon={<PlusIcon />} onClick={() => setAdding(true)}>
                    Add Galaxy server
                  </Button>
                ) : (
                  <Tooltip
                    content={
                      creds.data
                        ? "No other Galaxy credential the organization may use"
                        : "Loading…"
                    }
                  >
                    <Button variant="secondary" icon={<PlusIcon />} isAriaDisabled>
                      Add Galaxy server
                    </Button>
                  </Tooltip>
                )}
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        {ids.length === 0 ? (
          <EmptyState titleText="No Galaxy servers" headingLevel="h2" variant="sm">
            <EmptyStateBody>Syncs install requirements from galaxy.ansible.com.</EmptyStateBody>
          </EmptyState>
        ) : (
          <Table aria-label="Galaxy servers" variant="compact">
            <Thead>
              <Tr>
                <Th className="glodrik-number">#</Th>
                <Th>Server</Th>
                <Th>URL</Th>
                <Th>Token</Th>
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((id) => {
                const i = ids.indexOf(id);
                const c = byId[id];
                return (
                  <Tr key={id}>
                    <Td dataLabel="#" className="glodrik-number">
                      {i + 1}
                    </Td>
                    <Td dataLabel="Server">
                      {id === LIBRARY_SERVER ? (
                        <LibraryServerLink />
                      ) : c ? (
                        <CredentialLink c={c} />
                      ) : (
                        <span className="glodrik-muted">{name(id)}</span>
                      )}
                    </Td>
                    <Td dataLabel="URL">
                      {id === LIBRARY_SERVER ? (
                        <span className="glodrik-mono glodrik-break">
                          {libraryUrl(window.location.origin, org.name)}
                        </span>
                      ) : c?.url ? (
                        <span className="glodrik-mono glodrik-break">{c.url}</span>
                      ) : (
                        <span className="glodrik-muted">–</span>
                      )}
                    </Td>
                    <Td dataLabel="Token">
                      {id === LIBRARY_SERVER ? (
                        "One per job"
                      ) : c ? (
                        c.has_password ? (
                          "Stored"
                        ) : (
                          <span className="glodrik-muted">None</span>
                        )
                      ) : (
                        <span className="glodrik-muted">–</span>
                      )}
                    </Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      {admin && (
                        <RowActions
                          name={name(id)}
                          main={[
                            {
                              label: "Move up",
                              icon: <ArrowUpIcon />,
                              onClick: () => move(i, -1),
                              disabled: i === 0,
                            },
                            {
                              label: "Move down",
                              icon: <ArrowDownIcon />,
                              onClick: () => move(i, 1),
                              disabled: i === ids.length - 1,
                            },
                          ]}
                          more={[
                            {
                              label: "Remove from the list",
                              danger: true,
                              onClick: () => setRemoving(id),
                            },
                          ]}
                        />
                      )}
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
        )}
      </div>
      {ids.length > 0 && <TableFooter {...paging.footer} notes="In the order syncs try them" />}
      {adding && (
        <AddServerModal
          addable={addable}
          library={libraryMissing}
          onClose={() => setAdding(false)}
          onAdd={async (id) => {
            await api.patch(`/organizations/${org.id}`, { galaxy_credential_ids: [...ids, id] });
            onChange();
          }}
        />
      )}
      {removing && (
        <ConfirmModal
          title="Remove Galaxy server?"
          confirm="Remove server"
          icon={<TrashIcon />}
          action={() =>
            api.patch(`/organizations/${org.id}`, {
              galaxy_credential_ids: ids.filter((x) => x !== removing),
            })
          }
          onClose={() => setRemoving(null)}
          onDone={() => {
            setRemoving(null);
            onChange();
          }}
        >
          {removing === LIBRARY_SERVER ? (
            <>
              <DialogObject kind="collection" label="Server" name="Library" />
              <p>
                Syncs and jobs no longer install requirements from the Library. Its content stays.
              </p>
            </>
          ) : (
            <>
              <DialogObject
                label="Server"
                icon={<CredentialIcon kind="galaxy" />}
                name={name(removing)}
                detail={byId[removing]?.url}
              />
              <p>Syncs no longer install requirements from it. The credential stays.</p>
            </>
          )}
        </ConfirmModal>
      )}
    </>
  );
}

/** How syncs use the servers: beside the toolbar, as Permissions' "About … roles". */
function GalaxyHelp() {
  return (
    <Popover
      headerContent="Galaxy servers"
      maxWidth="28rem"
      bodyContent={
        <p>
          Project syncs install the collections and roles of their requirements files from these
          servers, trying them in this order. Without any, they use galaxy.ansible.com. A server is
          the organization's Library or a credential of the type "Galaxy / Automation Hub / Library"
          that the organization owns or that's shared with it.
        </p>
      }
    >
      <Button variant="link" icon={<OutlinedQuestionCircleIcon />}>
        About Galaxy servers
      </Button>
    </Popover>
  );
}

/** Adding a server at the end of the list, on the dialog blueprint. */
function AddServerModal({
  addable,
  library,
  onClose,
  onAdd,
}: {
  addable: Credential[];
  /** The Library isn't in the list: offered first. */
  library: boolean;
  onClose: () => void;
  onAdd: (id: string) => Promise<void>;
}) {
  const [value, setValue] = useState(
    library ? LIBRARY_SERVER : (addable.find((c) => !whyNot(c, null))?.id ?? ""),
  );
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!value || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onAdd(value);
      onClose();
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
      aria-labelledby="galaxy-add-title"
    >
      <ModalHeader title="Add Galaxy server" labelId="galaxy-add-title" />
      <ModalBody className="glodrik-dialog-body">
        <Form id="galaxy-add-form" onSubmit={add}>
          {error && <Alert variant="danger" isInline title={error} />}
          <FormGroup label="Server" isRequired fieldId="galaxy-server">
            <MenuSelect
              id="galaxy-server"
              value={value}
              onChange={setValue}
              filter={addable.length > 10}
              options={[
                ...(library
                  ? [
                      {
                        value: LIBRARY_SERVER,
                        label: "Library: the organization's own",
                        icon: (
                          <LibraryIcon className={toneClass(KIND_TONES.collection)} aria-hidden />
                        ),
                      },
                    ]
                  : []),
                ...addable.map((c) => credentialOption(c, `${c.name}: ${c.url}`, whyNot(c, null))),
              ]}
            />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="galaxy-add-form"
          icon={<PlusIcon />}
          isLoading={busy}
          isDisabled={busy || !value}
        >
          Add server
        </Button>
      </ModalFooter>
    </Modal>
  );
}
