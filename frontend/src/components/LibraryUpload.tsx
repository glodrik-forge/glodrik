// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Uploading a collection tarball into a namespace (docs: design/library.md#getting-content-in), on the dialog
 * blueprint: the namespace (and collection) as the bordered list, the file by drag and drop or browsing. The API
 * stores it and starts the import job; the dialog then opens the collection. */
import {
  Alert,
  Button,
  FileUpload,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
} from "@patternfly/react-core";
import UploadIcon from "@patternfly/react-icons/dist/esm/icons/upload-icon";
import { useState } from "react";
import { type CollectionVersion, upload } from "../api";
import { formatSize } from "../library";
import { DialogObject } from "./ConfirmModal";

export function UploadModal({
  namespace,
  collection,
  maxMb,
  onClose,
  onDone,
}: {
  namespace: { id: string; name: string };
  /** Only into this collection (its page's Upload). */
  collection?: { id: string; name: string };
  maxMb?: number;
  onClose: () => void;
  onDone: (v: CollectionVersion) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tooLarge = !!(file && maxMb && file.size > maxMb * 1024 * 1024);
  const notTarball = !!(file && !file.name.endsWith(".tar.gz"));

  async function send() {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const query = collection ? `?collection=${collection.id}` : "";
      onDone(await upload<CollectionVersion>(`/namespaces/${namespace.id}/upload${query}`, file));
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
        title={collection ? "Upload a version" : "Upload a collection"}
        labelId="upload-title"
      />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        <DialogObject
          kind={collection ? "collection" : "namespace"}
          label={collection ? "Collection" : "Namespace"}
          name={collection ? `${namespace.name}.${collection.name}` : namespace.name}
        />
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
              ? "Not a collection tarball: ansible-galaxy collection build makes a .tar.gz."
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
          isDisabled={busy || !file || tooLarge || notTarball}
          onClick={() => void send()}
        >
          Upload
        </Button>
      </ModalFooter>
    </Modal>
  );
}
