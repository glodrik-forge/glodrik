// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Uploading a collection's or role's tarball into a namespace (docs: design/library.md#getting-content-in), on
 * the dialog blueprint: the namespace (and collection or role) as the bordered list, the file by drag and drop or
 * browsing; a role also with its name (unless it's the role's page) and version, which its files don't say. The API
 * stores it and starts the import job; the dialog then opens the collection or role. */
import {
  Alert,
  Button,
  FileUpload,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  TextInput,
} from "@patternfly/react-core";
import UploadIcon from "@patternfly/react-icons/dist/esm/icons/upload-icon";
import { useState } from "react";
import { type CollectionVersion, upload } from "../api";
import { formatSize } from "../library";
import { DialogObject } from "./ConfirmModal";

const ROLE_NAME = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
const ROLE_VERSION = /^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$/;

export function UploadModal({
  namespace,
  collection,
  kind = "collection",
  maxMb,
  onClose,
  onDone,
}: {
  namespace: { id: string; name: string };
  /** Only into this collection or role (its page's Upload). */
  collection?: { id: string; name: string };
  kind?: "collection" | "role";
  maxMb?: number;
  onClose: () => void;
  onDone: (v: CollectionVersion) => void;
}) {
  const role = kind === "role";
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState(collection?.name ?? "");
  const [version, setVersion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tooLarge = !!(file && maxMb && file.size > maxMb * 1024 * 1024);
  const notTarball = !!(file && !/\.(tar\.gz|tgz)$/.test(file.name));
  const badName = role && !!name && !ROLE_NAME.test(name);
  const badVersion = role && !!version && !ROLE_VERSION.test(version);
  const ready =
    !!file &&
    !tooLarge &&
    !notTarball &&
    (!role || (ROLE_NAME.test(name) && ROLE_VERSION.test(version)));

  async function send() {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const path = role
        ? `/namespaces/${namespace.id}/roles?${new URLSearchParams({ name, version })}`
        : `/namespaces/${namespace.id}/upload${collection ? `?collection=${collection.id}` : ""}`;
      onDone(await upload<CollectionVersion>(path, file));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <Modal
      isOpen
      onClose={busy ? undefined : onClose}
      variant="small"
      aria-labelledby="upload-title"
    >
      <ModalHeader
        title={collection ? "Upload a version" : role ? "Upload a role" : "Upload a collection"}
        labelId="upload-title"
      />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        <DialogObject
          kind={collection ? kind : "namespace"}
          label={collection ? (role ? "Role" : "Collection") : "Namespace"}
          name={collection ? `${namespace.name}.${collection.name}` : namespace.name}
        />
        {role && (
          <Form onSubmit={(e) => e.preventDefault()}>
            {!collection && (
              <FormGroup label="Name" isRequired fieldId="role-name">
                <TextInput
                  id="role-name"
                  value={name}
                  onChange={(_e, v) => setName(v.trim())}
                  validated={badName ? "error" : "default"}
                  isRequired
                />
              </FormGroup>
            )}
            <FormGroup label="Version" isRequired fieldId="role-version">
              <TextInput
                id="role-version"
                value={version}
                onChange={(_e, v) => setVersion(v.trim())}
                validated={badVersion ? "error" : "default"}
                isRequired
              />
            </FormGroup>
            {(badName || badVersion) && (
              <p className="glodrik-danger-text">
                {badName
                  ? "A name has letters, digits, _ and -."
                  : "A version has letters, digits, ., _, + and -."}
              </p>
            )}
          </Form>
        )}
        <FileUpload
          id="library-upload"
          filename={file?.name ?? ""}
          filenamePlaceholder="Drag a .tar.gz here or browse"
          browseButtonText="Browse…"
          hideDefaultPreview
          isLoading={busy}
          dropzoneProps={{ accept: { "application/gzip": [".tar.gz", ".gz"] } }}
          onFileInputChange={(_e, f) => setFile(f)}
          onClearClick={() => setFile(null)}
          validated={tooLarge || notTarball ? "error" : "default"}
        />
        {file && (
          <p className={tooLarge || notTarball ? "glodrik-danger-text" : "glodrik-muted"}>
            {notTarball
              ? role
                ? "Not a role tarball: a .tar.gz of the role's directory."
                : "Not a collection tarball: ansible-galaxy collection build makes a .tar.gz."
              : tooLarge
                ? `${formatSize(file.size)}: larger than ${maxMb} MB.`
                : formatSize(file.size)}
          </p>
        )}
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          icon={<UploadIcon />}
          isLoading={busy}
          isDisabled={busy || !ready}
          onClick={() => void send()}
        >
          Upload
        </Button>
      </ModalFooter>
    </Modal>
  );
}
