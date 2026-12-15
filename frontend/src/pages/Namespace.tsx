// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A namespace's page (docs: design/library.md#namespaces-and-ownership), laid out as an environment's: its
// collections with Recent changes, its permissions, which its collections share, and the notifiers on its imports.

import {
  Alert,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  EmptyState,
  EmptyStateBody,
  Flex,
  MenuToggle,
  PageSection,
  Tab,
  Tabs,
  TabTitleText,
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import UploadIcon from "@patternfly/react-icons/dist/esm/icons/upload-icon";
import { useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { api, type Collection, can, type Namespace, upload } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { UploadModal } from "../components/LibraryUpload";
import { avatarUrl } from "../components/NamespaceAvatar";
import { NotificationsTab } from "../components/NotificationsCard";
import { PermissionsView } from "../components/Permissions";
import { useLoad } from "../components/useLoad";
import { KIND_ICONS } from "../kindIcons";
import { contentPath } from "../library";
import { useOwners } from "../owners";
import { CollectionsTable } from "./Collections";
import { DeleteNamespaceModal, FilledBy } from "./Namespaces";
import "./project-detail.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

const TABS = ["collections", "roles", "permissions", "notifications"] as const;
type TabKey = (typeof TABS)[number];

export function NamespacePage() {
  const { id = "" } = useParams();
  const owners = useOwners();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((t) => t === params.get("tab")) ?? "collections";
  const loaded = useLoad((s) => api.get<Namespace>(`/namespaces/${id}`, s), [id]);
  const collections = useLoad(
    (s) => api.get<Collection[]>(`/collections?namespace=${id}`, s),
    [id],
  );
  const roles = useLoad(
    (s) => api.get<Collection[]>(`/collections?kind=role&namespace=${id}`, s),
    [id],
  );
  const ns = loaded.data;
  useBreadcrumb([{ label: ns?.name ?? "…" }]);
  const auditLink = useAuditLink(ns);
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [uploadMenu, setUploadMenu] = useState(false);
  const [uploading, setUploading] = useState<Collection["kind"] | null>(null);
  const [iconError, setIconError] = useState<string | null>(null);
  const iconInput = useRef<HTMLInputElement>(null);
  const setIcon = async (file: File | null) => {
    setIconError(null);
    try {
      if (file) await upload(`/namespaces/${id}/avatar`, file, undefined, "PUT");
      else await api.delete(`/namespaces/${id}/avatar`);
      loaded.reload();
      collections.reload();
      roles.reload();
    } catch (err) {
      setIconError(err instanceof Error ? err.message : String(err));
    }
  };
  const edit =
    ns && can(ns, "edit") ? () => navigate(`/library/namespaces/${ns.id}/edit`) : undefined;
  const count = (collections.data?.length ?? 0) + (roles.data?.length ?? 0);

  const failed = failedLoad(loaded);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {(loaded.error || collections.error || roles.error || iconError) && (
          <Alert
            variant="danger"
            isInline
            title={loaded.error ?? collections.error ?? roles.error ?? iconError}
            className="pf-v6-u-my-sm"
          />
        )}
        {ns && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle
                  kind="namespace"
                  image={ns.avatar_sha256 ? avatarUrl(ns.id, ns.avatar_sha256) : undefined}
                >
                  {ns.name}
                </KindTitle>
                <FilledBy ns={ns} />
              </Flex>
              {ns.description && <p className="glodrik-project-description">{ns.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                Owner: {owners.ownerLabel(ns)}
              </div>
              {ns.links.length > 0 && (
                <Flex gap={{ default: "gapMd" }} className="pf-v6-u-mt-xs">
                  {ns.links.map((l) => (
                    <a key={l.url} href={l.url} target="_blank" rel="noopener noreferrer">
                      {l.name} <ExternalLinkAltIcon aria-hidden />
                    </a>
                  ))}
                </Flex>
              )}
            </div>
            <div className="glodrik-project-actions">
              <Flex
                gap={{ default: "gapSm" }}
                justifyContent={{ default: "justifyContentFlexEnd" }}
              >
                {edit && !ns.synced && (
                  <Dropdown
                    isOpen={uploadMenu}
                    onOpenChange={setUploadMenu}
                    toggle={(ref) => (
                      <MenuToggle
                        ref={ref}
                        variant="primary"
                        icon={<UploadIcon />}
                        isExpanded={uploadMenu}
                        onClick={() => setUploadMenu((o) => !o)}
                      >
                        Upload
                      </MenuToggle>
                    )}
                  >
                    <DropdownList>
                      {(["collection", "role"] as const).map((k) => (
                        <DropdownItem
                          key={k}
                          onClick={() => {
                            setUploadMenu(false);
                            setUploading(k);
                          }}
                        >
                          {k === "role" ? "A role" : "A collection"}
                        </DropdownItem>
                      ))}
                    </DropdownList>
                  </Dropdown>
                )}
                {edit && (
                  <Button variant="secondary" icon={<PencilAltIcon />} onClick={edit}>
                    Edit namespace
                  </Button>
                )}
                {edit && (
                  <Dropdown
                    isOpen={menu}
                    onOpenChange={setMenu}
                    popperProps={{ position: "end" }}
                    toggle={(ref) => (
                      <MenuToggle
                        ref={ref}
                        variant="plain"
                        className="glodrik-kebab"
                        aria-label="More actions"
                        isExpanded={menu}
                        onClick={() => setMenu((o) => !o)}
                      >
                        <EllipsisVIcon />
                      </MenuToggle>
                    )}
                  >
                    <DropdownList>
                      <DropdownItem
                        onClick={() => {
                          setMenu(false);
                          iconInput.current?.click();
                        }}
                      >
                        {ns.avatar_source === "upload" ? "Replace icon" : "Upload icon"}
                      </DropdownItem>
                      {ns.avatar_sha256 && (
                        <DropdownItem
                          onClick={() => {
                            setMenu(false);
                            void setIcon(null);
                          }}
                        >
                          Remove icon
                        </DropdownItem>
                      )}
                      <DropdownItem
                        isDanger
                        isAriaDisabled={count > 0}
                        tooltipProps={
                          count > 0
                            ? { content: "Only an empty namespace can be deleted" }
                            : undefined
                        }
                        onClick={() => {
                          setMenu(false);
                          setDeleting(true);
                        }}
                      >
                        Delete namespace
                      </DropdownItem>
                    </DropdownList>
                  </Dropdown>
                )}
                <input
                  ref={iconInput}
                  type="file"
                  accept="image/png,image/jpeg,image/gif,image/webp,image/svg+xml"
                  hidden
                  onChange={(e) => {
                    const file = e.target.files?.[0] ?? null;
                    e.target.value = "";
                    if (file) void setIcon(file);
                  }}
                />
              </Flex>
            </div>
          </Flex>
        )}
        {ns && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) =>
              setParams(k === "collections" ? {} : { tab: String(k) }, { replace: true })
            }
            aria-label="Namespace"
          >
            <Tab eventKey="collections" title={<TabTitleText>Collections</TabTitleText>} />
            <Tab eventKey="roles" title={<TabTitleText>Roles</TabTitleText>} />
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
            <Tab eventKey="notifications" title={<TabTitleText>Notifications</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      <PageSection isFilled>
        {ns && (tab === "collections" || tab === "roles") && (
          <div className="glodrik-project-details">
            <div className="glodrik-panel">
              <CollectionsTable
                kind={tab === "roles" ? "role" : "collection"}
                collections={(tab === "roles" ? roles.data : collections.data) ?? []}
                owners={owners}
                loaded={!!(tab === "roles" ? roles.data : collections.data)}
                onChange={() => {
                  loaded.reload();
                  (tab === "roles" ? roles : collections).reload();
                }}
                empty={
                  <EmptyState
                    titleText={tab === "roles" ? "No roles yet" : "No collections yet"}
                    headingLevel="h2"
                    variant="sm"
                    icon={tab === "roles" ? KIND_ICONS.role : KIND_ICONS.collection}
                  >
                    {!ns.synced && (
                      <EmptyStateBody>
                        {tab === "roles" ? (
                          "Upload one here."
                        ) : (
                          <>
                            Upload one here, or publish with ansible-galaxy (see{" "}
                            <Link to="/library/install">Use the Library</Link>).
                          </>
                        )}
                      </EmptyStateBody>
                    )}
                  </EmptyState>
                }
              />
            </div>
            <History
              title="Recent changes"
              owner="namespace"
              path={`/namespaces/${ns.id}/history`}
              auditLink={auditLink}
            />
          </div>
        )}
        {ns && tab === "permissions" && (
          <>
            <PermissionsView
              organizationName={owners.organizations.find((o) => o.id === ns.organization_id)?.name}
              scope={{
                type: "namespace",
                id: ns.id,
                name: ns.name,
                organizationId: ns.organization_id,
                ownerTeam: ns.team_id,
                canAdmin: can(ns, "admin"),
              }}
            />
            <History
              title="Recent changes"
              owner="namespace"
              path={`/namespaces/${ns.id}/history?topic=access`}
              auditLink={auditLink}
            />
          </>
        )}
        {ns && tab === "notifications" && (
          <NotificationsTab
            scope={{ type: "namespace", id: ns.id }}
            organizationId={ns.organization_id}
            ownerTeam={ns.team_id}
            canEdit={can(ns, "edit")}
            history={{ path: `/namespaces/${ns.id}/history`, owner: "namespace", auditLink }}
          />
        )}
      </PageSection>
      {deleting && ns && (
        <DeleteNamespaceModal
          ns={ns}
          onClose={() => setDeleting(false)}
          onDone={() => navigate("/library/namespaces")}
        />
      )}
      {uploading && ns && (
        <UploadModal
          namespace={ns}
          kind={uploading}
          onClose={() => setUploading(null)}
          onDone={(v) => navigate(contentPath(uploading, v.collection_id))}
        />
      )}
    </>
  );
}
