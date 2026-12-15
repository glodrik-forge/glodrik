// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A collection's or role's page (docs: design/library.md#a-collections-page): a version picker at the top switches
// Details, Contents and Dependencies to another version; Versions lists them all, Import log is the selected
// version's import job, Used by the projects whose last sync installed it, Permissions its namespace's. A role has
// no Contents (it would only be the role itself; its README is on Details), its Dependencies are the roles its
// meta/main.yml names.

import {
  Alert,
  Button,
  Divider,
  Dropdown,
  DropdownItem,
  DropdownList,
  EmptyState,
  Flex,
  MenuToggle,
  PageSection,
  SearchInput,
  Tab,
  Tabs,
  TabTitleText,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import DownloadIcon from "@patternfly/react-icons/dist/esm/icons/download-icon";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import UploadIcon from "@patternfly/react-icons/dist/esm/icons/upload-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  type Collection,
  type CollectionDetail,
  type CollectionUse,
  type CollectionVersion,
  type CollectionVersionDetail,
  can,
  type Dependent,
  download,
  type Job,
  type LibraryContent,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CopyButton } from "../components/CopyButton";
import { Card, KindLink, Row, SettingStatus } from "../components/DetailCard";
import { MenuSelect } from "../components/FormCard";
import { formatAgo, formatTime } from "../components/format";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { ContentDocs } from "../components/LibraryDocs";
import { UploadModal } from "../components/LibraryUpload";
import { LiveUpdates } from "../components/LiveUpdates";
import { Markdown } from "../components/Markdown";
import { avatarUrl } from "../components/NamespaceAvatar";
import { PermissionsView } from "../components/Permissions";
import { RowActions } from "../components/RowActions";
import { StatusLabel } from "../components/StatusLabel";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { KIND_ICONS, toneClass, tonedIcon } from "../kindIcons";
import {
  CONTENT_TYPES,
  contentCount,
  contentList,
  contentPath,
  defaultVersion,
  formatSize,
  installCommand,
  kindNoun,
  requirementsYml,
  STATE_LABELS,
  sourceText,
  versionOrder,
} from "../library";
import { useOwners } from "../owners";
import { Output } from "./Job";
import { FilledBy } from "./Namespaces";
import { TILE_ICONS } from "./ProjectContentCard";
import "./project-detail.css";
import "./library.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

const TABS = [
  "details",
  "contents",
  "dependencies",
  "versions",
  "import",
  "used-by",
  "permissions",
] as const;
type TabKey = (typeof TABS)[number];
const none = (text = "–") => <span className="glodrik-muted">{text}</span>;

/** A version's state as the job status badge it resembles. */
export function VersionState({ v }: { v: CollectionVersion }) {
  const status = v.state === "ok" ? "successful" : v.state === "failed" ? "failed" : "running";
  return <StatusLabel status={status} label={STATE_LABELS[v.state]} />;
}

export function CollectionPage() {
  const { id = "" } = useParams();
  const owners = useOwners();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const loaded = useLoad((s) => api.get<CollectionDetail>(`/collections/${id}`, s), [id]);
  const c = loaded.data;
  const kind = c?.kind ?? "collection";
  const tab: TabKey =
    TABS.find((t) => t === params.get("tab") && !(t === "contents" && kind === "role")) ??
    "details";
  const noun = kindNoun(kind);
  const fqcn = c ? `${c.namespace}.${c.name}` : "";
  useBreadcrumb([{ label: fqcn || "…" }]);
  const auditLink = useAuditLink(c ? { ...c, name: fqcn } : null);
  const versions = useMemo(
    () => [...(c?.versions ?? [])].sort((a, b) => versionOrder(kind)(b.version, a.version)),
    [c?.versions, kind],
  );
  const chosen = params.get("version");
  const version = versions.find((v) => v.version === chosen) ?? defaultVersion(versions, kind);
  const detail = useLoad(
    (s) =>
      version
        ? api.get<CollectionVersionDetail>(`/collection-versions/${version.id}`, s)
        : Promise.resolve(undefined),
    [version?.id, version?.state],
  );
  const importing = versions.some((v) => v.state === "importing");
  // Live on the tabs that show its versions; on Used by and Permissions only during an import, for the header.
  const updating = Boolean(c) && (importing || !["used-by", "permissions"].includes(tab));
  const [paused, setPaused] = useState<string | null>(null);
  const live = paused !== id;
  const interval = importing ? SYNC_REFRESH_MS : LIVE_REFRESH_MS;
  useLiveRefresh(updating && live, interval, loaded.reload);
  const [menu, setMenu] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [deleting, setDeleting] = useState<CollectionVersion | null>(null);
  const [removing, setRemoving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mayEdit = !!c && can(c, "edit");

  const go = (next: Record<string, string | null>) =>
    setParams(
      (old) => {
        const p = new URLSearchParams(old);
        for (const [k, v] of Object.entries(next)) {
          if (v === null || (k === "tab" && v === "details")) p.delete(k);
          else p.set(k, v);
        }
        return p;
      },
      { replace: true },
    );

  async function deprecate(on: boolean) {
    setMenu(false);
    setError(null);
    try {
      await api.patch(`/collections/${id}`, { deprecated: on });
      loaded.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  async function save(v: CollectionVersion) {
    setError(null);
    try {
      await download(
        `/collection-versions/${v.id}/download`,
        `${c?.namespace}${kind === "role" ? "." : "-"}${c?.name}-${v.version}.tar.gz`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  const failed = failedLoad(loaded);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {(loaded.error || error) && (
          <Alert
            variant="danger"
            isInline
            title={loaded.error ?? error}
            className="pf-v6-u-my-sm"
          />
        )}
        {c && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle
                  kind={kind}
                  image={
                    c.namespace_avatar ? avatarUrl(c.namespace_id, c.namespace_avatar) : undefined
                  }
                >
                  {fqcn}
                </KindTitle>
                <FilledBy ns={c} />
                {c.deprecated && (
                  <span className="glodrik-badge glodrik-badge-neutral">Deprecated</span>
                )}
              </Flex>
              {c.description && <p className="glodrik-project-description">{c.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                Namespace: <Link to={`/library/namespaces/${c.namespace_id}`}>{c.namespace}</Link> ·
                Owner: {owners.ownerLabel(c)}
              </div>
            </div>
            <div className="glodrik-project-actions">
              <Flex
                gap={{ default: "gapSm" }}
                justifyContent={{ default: "justifyContentFlexEnd" }}
              >
                {updating && (
                  <LiveUpdates
                    active={live}
                    interval={interval}
                    onToggle={() => {
                      setPaused(live ? id : null);
                      if (!live) loaded.reload();
                    }}
                  />
                )}
                {versions.length > 0 && (
                  <div className="glodrik-version-pick">
                    <MenuSelect
                      id="collection-version"
                      value={version?.version ?? ""}
                      onChange={(v) => go({ version: v === versions[0]?.version ? null : v })}
                      options={versions.map((v) => ({
                        value: v.version,
                        label:
                          v.state === "ok"
                            ? `Version ${v.version}`
                            : `Version ${v.version} (${STATE_LABELS[v.state].toLowerCase()})`,
                      }))}
                    />
                  </div>
                )}
                {mayEdit && !c.synced && (
                  <Button icon={<UploadIcon />} onClick={() => setUploading(true)}>
                    Upload
                  </Button>
                )}
                {version?.state === "ok" && (
                  <Button
                    variant="secondary"
                    icon={<DownloadIcon />}
                    onClick={() => void save(version)}
                  >
                    Download
                  </Button>
                )}
                {mayEdit && (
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
                      <DropdownItem onClick={() => void deprecate(!c.deprecated)}>
                        {c.deprecated ? `Undeprecate ${noun}` : `Deprecate ${noun}`}
                      </DropdownItem>
                      <Divider component="li" />
                      <DropdownItem
                        isDanger
                        isAriaDisabled={importing}
                        description={
                          importing
                            ? "Can't be deleted while a version is being imported"
                            : undefined
                        }
                        onClick={() => {
                          setMenu(false);
                          setRemoving(true);
                        }}
                      >
                        Delete {noun}
                      </DropdownItem>
                    </DropdownList>
                  </Dropdown>
                )}
              </Flex>
              {version && (
                <div className="glodrik-muted glodrik-project-last">
                  {sourceText(version)}{" "}
                  <Tooltip content={formatTime(version.created_at)}>
                    <span tabIndex={0}>{formatAgo(version.created_at)}</span>
                  </Tooltip>
                </div>
              )}
            </div>
          </Flex>
        )}
        {c && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) => go({ tab: String(k) })}
            aria-label={kind === "role" ? "Role" : "Collection"}
          >
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            {kind === "collection" && (
              <Tab eventKey="contents" title={<TabTitleText>Contents</TabTitleText>} />
            )}
            <Tab eventKey="dependencies" title={<TabTitleText>Dependencies</TabTitleText>} />
            <Tab eventKey="versions" title={<TabTitleText>Versions</TabTitleText>} />
            <Tab eventKey="import" title={<TabTitleText>Import log</TabTitleText>} />
            <Tab eventKey="used-by" title={<TabTitleText>Used by</TabTitleText>} />
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      <PageSection isFilled>
        {c &&
          version?.state === "failed" &&
          ["details", "contents", "dependencies"].includes(tab) && (
            <Alert
              variant="danger"
              isInline
              title={`The import of ${version.version} failed`}
              className="pf-v6-u-mb-md"
              actionLinks={
                <Button variant="link" isInline onClick={() => go({ tab: "import" })}>
                  Open the import log
                </Button>
              }
            >
              {version.import_error}
            </Alert>
          )}
        {c &&
          version?.state === "importing" &&
          ["details", "contents", "dependencies"].includes(tab) && (
            <Alert
              variant="info"
              isInline
              title={`${version.version} is being imported; it can be installed once the import succeeded`}
              className="pf-v6-u-mb-md"
            />
          )}
        {c && !versions.length && tab !== "permissions" && tab !== "used-by" && (
          <EmptyState
            titleText="No versions"
            headingLevel="h2"
            variant="sm"
            icon={tonedIcon(kind)}
          />
        )}
        {c && version && tab === "details" && (
          <Details
            kind={kind}
            fqcn={fqcn}
            collectionId={c.id}
            version={version}
            detail={detail.data}
            tags={c.tags}
            auditLink={auditLink}
          />
        )}
        {c && version && tab === "contents" && (
          <Contents
            key={version.id}
            fqcn={fqcn}
            versionId={version.id}
            contents={detail.data?.contents ?? []}
            selected={params.get("content")}
            onSelect={(content) => go({ content })}
          />
        )}
        {c && version && tab === "dependencies" && (
          <Dependencies id={c.id} kind={kind} detail={detail.data} />
        )}
        {c && tab === "versions" && versions.length > 0 && (
          <Versions
            versions={versions}
            mayEdit={mayEdit}
            onOpen={(v) => go({ version: v.version, tab: "details" })}
            onDownload={(v) => void save(v)}
            onDelete={setDeleting}
          />
        )}
        {c && version && tab === "import" && (
          <ImportLog version={version} live={live || !updating} />
        )}
        {c && tab === "used-by" && <UsedBy id={c.id} />}
        {c && tab === "permissions" && (
          <>
            <Alert
              variant="info"
              isInline
              isPlain
              title={
                <>
                  A {noun} has its namespace's permissions:{" "}
                  <Link to={`/library/namespaces/${c.namespace_id}?tab=permissions`}>
                    {c.namespace}
                  </Link>
                </>
              }
              className="pf-v6-u-mb-md"
            />
            <PermissionsView
              organizationName={owners.organizations.find((o) => o.id === c.organization_id)?.name}
              scope={{
                type: "namespace",
                id: c.namespace_id,
                name: c.namespace,
                organizationId: c.organization_id,
                ownerTeam: c.team_id,
                canAdmin: can(c, "admin"),
              }}
            />
          </>
        )}
      </PageSection>
      {uploading && c && (
        <UploadModal
          namespace={{ id: c.namespace_id, name: c.namespace }}
          collection={c}
          kind={kind}
          onClose={() => setUploading(false)}
          onDone={(v) => {
            setUploading(false);
            go({ version: v.version, tab: "import" });
            loaded.reload();
          }}
        />
      )}
      {deleting && c && (
        <DeleteVersionModal
          kind={kind}
          fqcn={fqcn}
          collectionId={c.id}
          version={deleting}
          onClose={() => setDeleting(null)}
          onDone={() => {
            setDeleting(null);
            go({ version: null });
            loaded.reload();
          }}
        />
      )}
      {removing && c && (
        <DeleteCollectionModal
          c={c}
          onClose={() => setRemoving(false)}
          onDone={() => navigate(contentList(kind))}
        />
      )}
    </>
  );
}

function Details({
  kind,
  fqcn,
  collectionId,
  version,
  detail,
  tags,
  auditLink,
}: {
  kind: Collection["kind"];
  fqcn: string;
  collectionId: string;
  version: CollectionVersion;
  detail?: CollectionVersionDetail;
  tags: string[];
  auditLink: string | null;
}) {
  const role = kind === "role";
  const info = (detail?.manifest ?? {}) as Record<string, unknown>;
  const list = (v: unknown): string[] =>
    Array.isArray(v) ? v.map(String) : v === undefined || v === null || v === "" ? [] : [String(v)];
  const license = [
    ...list(info.license),
    ...(info.license_file ? [`see ${String(info.license_file)}`] : []),
  ];
  // A collection's MANIFEST.json says authors, a role's galaxy_info author and company.
  const authors = [...list(info.authors), ...list(info.author), ...list(info.company)];
  const platforms = Array.isArray(info.platforms)
    ? (info.platforms as { name?: unknown; versions?: unknown }[])
        .map(
          (p) =>
            `${String(p.name ?? "")}${Array.isArray(p.versions) ? ` ${p.versions.join(", ")}` : ""}`,
        )
        .filter((p) => p.trim())
    : [];
  const links = (
    [
      ["Repository", info.repository],
      ["Documentation", info.documentation],
      ["Homepage", info.homepage],
      ["Issues", info.issues ?? info.issue_tracker_url],
    ] as [string, unknown][]
  ).filter(([, url]) => typeof url === "string" && /^https?:\/\//.test(url));
  const install = installCommand(kind, fqcn, version.version);
  const requirements = requirementsYml([{ name: fqcn, version: version.version }], kind);
  return (
    <div className="glodrik-project-details">
      <div className="glodrik-card-grid glodrik-card-grid-even">
        <div className="glodrik-card-column">
          <Card title="Version">
            <Row term="Version">
              <span className="glodrik-mono">{version.version}</span> <VersionState v={version} />
            </Row>
            <Row term="Source">
              {sourceText(version)}, {formatTime(version.created_at)}
            </Row>
            <Row term={role ? "Minimum Ansible version" : "Requires Ansible"}>
              {role && info.min_ansible_version ? (
                <span className="glodrik-mono">{String(info.min_ansible_version)}</span>
              ) : !role && version.requires_ansible ? (
                <span className="glodrik-mono">{version.requires_ansible}</span>
              ) : (
                none("Not given")
              )}
            </Row>
            <Row term="License">{license.length ? license.join(", ") : none()}</Row>
            <Row term="Authors">{authors.length ? authors.join(", ") : none()}</Row>
            {role && <Row term="Platforms">{platforms.length ? platforms.join("; ") : none()}</Row>}
            <Row term="Size">{formatSize(version.size)}</Row>
            <Row term="SHA-256">
              <span className="glodrik-mono glodrik-break">{version.sha256}</span>
            </Row>
          </Card>
        </div>
        <div className="glodrik-card-column">
          {version.state === "ok" && (
            <Card title="Install">
              <Row term="Command">
                <span className="glodrik-copy-line">
                  <code className="glodrik-mono glodrik-break">{install}</code>
                  <CopyButton text={install} label="the install command" />
                </span>
              </Row>
              <Row term="requirements.yml">
                <span className="glodrik-copy-line">
                  <pre className="glodrik-docs-code">{requirements}</pre>
                  <CopyButton text={requirements} label="requirements.yml" />
                </span>
              </Row>
              <Row term="Server">
                <Link to="/library/install">The Library's URL and ansible.cfg</Link>
              </Row>
            </Card>
          )}
          <Card title="About">
            <Row term="Links">
              {links.length ? (
                <Flex gap={{ default: "gapMd" }}>
                  {links.map(([name, url]) => (
                    <a
                      key={name}
                      href={String(url)}
                      target="_blank"
                      rel="noopener noreferrer nofollow"
                    >
                      {name} <ExternalLinkAltIcon aria-hidden />
                    </a>
                  ))}
                </Flex>
              ) : (
                none()
              )}
            </Row>
            <Row term="Tags">
              {tags.length ? (
                <span className="glodrik-tags">
                  {tags.map((t) => (
                    <span key={t} className="glodrik-chip">
                      {t}
                    </span>
                  ))}
                </span>
              ) : (
                none()
              )}
            </Row>
          </Card>
        </div>
      </div>
      <section className="glodrik-panel glodrik-card" aria-label="README">
        <header className="glodrik-card-head">
          <h2 className="pf-v6-c-title pf-m-lg">README</h2>
        </header>
        <div className="glodrik-readme">
          {detail ? (
            detail.readme ? (
              <Markdown text={detail.readme} />
            ) : (
              none("No README")
            )
          ) : (
            none("Loading…")
          )}
        </div>
      </section>
      <History
        title="Recent changes"
        owner={kind}
        path={`/collections/${collectionId}/history`}
        auditLink={auditLink}
      />
    </div>
  );
}

const contentKey = (item: LibraryContent) => `${item.content_type}/${item.name}`;

function Contents({
  fqcn,
  versionId,
  contents,
  selected,
  onSelect,
}: {
  fqcn: string;
  versionId: string;
  contents: LibraryContent[];
  selected: string | null;
  onSelect: (content: string | null) => void;
}) {
  const [search, setSearch] = useState("");
  const docsPanel = useRef<HTMLDivElement>(null);
  useListKeys({ table: 'table[aria-label="Contents"]', search: "#library-content-search" });
  const open = contents.find((item) => contentKey(item) === selected);
  const openKey = open ? contentKey(open) : null;
  const q = search.trim().toLowerCase();
  const order = Object.keys(CONTENT_TYPES);
  const shown = contents
    .filter(
      (x) => !q || x.name.toLowerCase().includes(q) || x.description.toLowerCase().includes(q),
    )
    .sort(
      (a, b) =>
        ((order.indexOf(a.content_type) + 100) % 100) -
          ((order.indexOf(b.content_type) + 100) % 100) || a.name.localeCompare(b.name),
    );
  const { shown: pageRows, footer } = usePaging(shown, q);
  const selectedIndex = shown.findIndex((item) => contentKey(item) === openKey);
  const { onPage, perPage } = footer;
  useEffect(() => {
    if (selectedIndex >= 0) onPage(Math.floor(selectedIndex / perPage) + 1);
  }, [selectedIndex, perPage, onPage]);
  useEffect(() => {
    if (selected && openKey && window.matchMedia("(max-width: 1150px)").matches) {
      docsPanel.current?.focus({ preventScroll: true });
      docsPanel.current?.scrollIntoView({ block: "start" });
    }
  }, [selected, openKey]);
  const counts = order
    .map((t) => [t, contents.filter((x) => x.content_type === t).length] as const)
    .filter(([, n]) => n > 0);
  return (
    <div className={open ? "glodrik-details-split glodrik-details-wide" : undefined}>
      <div>
        <div className="glodrik-panel">
          <Toolbar>
            <ToolbarContent>
              <ToolbarItem>
                <SearchInput
                  id="library-content-search"
                  aria-label="Find a module or plugin"
                  placeholder="Find a module, plugin or role…"
                  value={search}
                  onChange={(_e, v) => setSearch(v)}
                  onClear={() => setSearch("")}
                />
              </ToolbarItem>
              <ToolbarItem className="glodrik-muted glodrik-split-hide">
                {counts.map(([t, n]) => contentCount(t, n)).join(" · ")}
              </ToolbarItem>
            </ToolbarContent>
          </Toolbar>
          <Table aria-label="Contents" variant="compact">
            <Thead>
              <Tr>
                <Th>Name</Th>
                <Th>Type</Th>
                <Th className="glodrik-split-hide">Description</Th>
                <Th screenReaderText="Open documentation" />
              </Tr>
            </Thead>
            <Tbody>
              {pageRows.map((x) => {
                const itemKey = contentKey(x);
                const isOpen = openKey === itemKey;
                const toggle = () => onSelect(isOpen ? null : itemKey);
                const Icon =
                  x.content_type === "role"
                    ? TILE_ICONS.roles
                    : x.content_type === "playbook"
                      ? TILE_ICONS.playbooks
                      : KIND_ICONS.collection;
                return (
                  <Tr
                    key={itemKey}
                    isClickable
                    isRowSelected={isOpen}
                    onRowClick={toggle}
                    className={isOpen ? "glodrik-row-chosen" : undefined}
                  >
                    <Td dataLabel="Name" className="glodrik-mono" modifier="breakWord">
                      <span className="glodrik-content-name">
                        <Icon className={`glodrik-file-icon ${toneClass("library")}`} aria-hidden />
                        <button
                          type="button"
                          className="glodrik-row-button"
                          data-row-focus
                          aria-pressed={isOpen}
                          onClick={(e) => {
                            e.stopPropagation();
                            toggle();
                          }}
                        >
                          {x.name}
                        </button>
                      </span>
                    </Td>
                    <Td dataLabel="Type" modifier="nowrap">
                      {(CONTENT_TYPES[x.content_type] ?? x.content_type).replace(/s$/, "")}
                    </Td>
                    <Td dataLabel="Description" className="glodrik-split-hide">
                      {x.description || none()}
                    </Td>
                    <Td isActionCell>
                      <AngleRightIcon className="glodrik-row-chevron" aria-hidden />
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
          {!shown.length && (
            <EmptyState
              titleText={contents.length ? "Nothing matches" : "No modules, plugins or roles"}
              headingLevel="h2"
              variant="sm"
            />
          )}
        </div>
        {footer.total > 0 && <TableFooter {...footer} />}
      </div>
      {open && (
        <div ref={docsPanel} tabIndex={-1} role="group" aria-label="Selected content">
          <ContentDocs
            key={openKey}
            versionId={versionId}
            fqcn={fqcn}
            item={open}
            onClose={() => onSelect(null)}
          />
        </div>
      )}
    </div>
  );
}

function Dependencies({
  id,
  kind,
  detail,
}: {
  id: string;
  kind: Collection["kind"];
  detail?: CollectionVersionDetail;
}) {
  const dependents = useLoad((s) => api.get<Dependent[]>(`/collections/${id}/dependents`, s), [id]);
  const deps = detail?.dependencies ?? [];
  const label = kind === "role" ? "Role" : "Collection";
  return (
    <div className="glodrik-project-details">
      <Card
        title="Requires"
        subtitle="What this version needs installed besides it"
        after={
          deps.length > 0 && (
            <Table aria-label="Requires" variant="compact">
              <Thead>
                <Tr>
                  <Th>{label}</Th>
                  <Th>Versions</Th>
                  <Th>In the Library</Th>
                </Tr>
              </Thead>
              <Tbody>
                {deps.map((d) => (
                  <Tr key={d.name}>
                    <Td dataLabel={label} className="glodrik-mono">
                      {d.collection_id ? (
                        <KindLink kind={kind} to={contentPath(kind, d.collection_id)}>
                          {d.name}
                        </KindLink>
                      ) : (
                        d.name
                      )}
                    </Td>
                    <Td dataLabel="Versions" className="glodrik-mono">
                      {d.version}
                    </Td>
                    <Td dataLabel="In the Library">
                      <SettingStatus enabled={d.satisfied}>
                        {d.satisfied
                          ? "A fitting version"
                          : d.collection_id
                            ? "No fitting version: installs need another server"
                            : "Missing: installs need another server"}
                      </SettingStatus>
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )
        }
      >
        {detail && !deps.length ? <Row term="Requires">{none("Nothing")}</Row> : undefined}
      </Card>
      <Card
        title="Required by"
        subtitle={`${label}s in the Library whose latest version depends on it`}
        after={
          (dependents.data?.length ?? 0) > 0 && (
            <Table aria-label="Required by" variant="compact">
              <Thead>
                <Tr>
                  <Th>{label}</Th>
                  <Th>Its version</Th>
                  <Th>Requires</Th>
                </Tr>
              </Thead>
              <Tbody>
                {dependents.data?.map((d) => (
                  <Tr key={d.collection_id}>
                    <Td dataLabel={label} className="glodrik-mono">
                      <KindLink kind={kind} to={contentPath(kind, d.collection_id)}>
                        {d.name}
                      </KindLink>
                    </Td>
                    <Td dataLabel="Its version" className="glodrik-mono">
                      {d.version}
                    </Td>
                    <Td dataLabel="Requires" className="glodrik-mono">
                      {d.requires}
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )
        }
      >
        {dependents.data && !dependents.data.length ? (
          <Row term={`${label}s`}>{none("None")}</Row>
        ) : undefined}
      </Card>
      {dependents.error && <Alert variant="danger" isInline isPlain title={dependents.error} />}
    </div>
  );
}

function Versions({
  versions,
  mayEdit,
  onOpen,
  onDownload,
  onDelete,
}: {
  versions: CollectionVersion[];
  mayEdit: boolean;
  onOpen: (v: CollectionVersion) => void;
  onDownload: (v: CollectionVersion) => void;
  onDelete: (v: CollectionVersion) => void;
}) {
  // The caller supplies semantic version order (including prereleases).
  const rank = new Map(versions.map((v, index) => [v.id, -index]));
  const { sorted, th } = useSort(versions, {
    version: (v) => rank.get(v.id),
    created: (v) => v.created_at,
    source: sourceText,
    state: (v) => STATE_LABELS[v.state],
    requiresAnsible: (v) => v.requires_ansible,
    size: (v) => v.size,
  });
  const paging = usePaging(sorted);
  useListKeys({ table: 'table[aria-label="Versions"]' });
  return (
    <>
      <div className="glodrik-panel">
        <Table aria-label="Versions" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("version")}>Version</Th>
              <Th sort={th("created")}>Added</Th>
              <Th sort={th("source")}>Source</Th>
              <Th sort={th("state")}>State</Th>
              <Th sort={th("requiresAnsible")}>Requires Ansible</Th>
              <Th sort={th("size")}>Size</Th>
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((v) => (
              <Tr key={v.id}>
                <Td dataLabel="Version" className="glodrik-mono">
                  <Button variant="link" isInline onClick={() => onOpen(v)}>
                    {v.version}
                  </Button>
                </Td>
                <Td dataLabel="Added" modifier="nowrap">
                  <Tooltip content={formatTime(v.created_at)}>
                    <span tabIndex={0}>{formatAgo(v.created_at)}</span>
                  </Tooltip>
                </Td>
                <Td dataLabel="Source">
                  {v.source === "sync" && v.remote_source_id ? (
                    <>
                      Synced from{" "}
                      <KindLink
                        kind="remote_source"
                        to={`/library/remote-sources/${v.remote_source_id}`}
                      >
                        {v.remote_source_name ?? "?"}
                      </KindLink>
                    </>
                  ) : (
                    sourceText(v)
                  )}
                </Td>
                <Td dataLabel="State">
                  <VersionState v={v} />
                </Td>
                <Td dataLabel="Requires Ansible" className="glodrik-mono">
                  {v.requires_ansible ?? none()}
                </Td>
                <Td dataLabel="Size" modifier="nowrap">
                  {formatSize(v.size)}
                </Td>
                <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                  <RowActions
                    name={v.version}
                    main={
                      v.state === "ok" && {
                        label: "Download",
                        icon: <DownloadIcon />,
                        onClick: () => onDownload(v),
                      }
                    }
                    remove={
                      mayEdit &&
                      (v.state === "importing"
                        ? { disabled: "Can't be deleted while it's being imported" }
                        : () => onDelete(v))
                    }
                  />
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
      <TableFooter {...paging.footer} />
    </>
  );
}

function ImportLog({ version, live }: { version: CollectionVersion; live: boolean }) {
  const job = useLoad(
    (s) =>
      version.import_job_id
        ? api.get<Job>(`/jobs/${version.import_job_id}`, s)
        : Promise.resolve(null),
    [version.import_job_id, version.state],
  );
  const j = job.data;
  if (!version.import_job_id)
    return <EmptyState titleText="Its import job was deleted" headingLevel="h2" variant="sm" />;
  if (job.error) return <Alert variant="danger" isInline title={job.error} />;
  if (!j) return none("Loading…");
  const finished = !["pending", "waiting", "running"].includes(j.status);
  return (
    <div className="glodrik-project-details">
      <Flex gap={{ default: "gapMd" }} alignItems={{ default: "alignItemsCenter" }}>
        <StatusLabel status={j.status} />
        <KindLink kind="job" to={`/jobs/${j.id}`}>
          Job {j.id.slice(0, 8)}
        </KindLink>
        {j.worker && <span className="glodrik-muted">on {j.worker}</span>}
        {j.finished_at && <span className="glodrik-muted">{formatTime(j.finished_at)}</span>}
      </Flex>
      <Output
        jobId={j.id}
        filter={{}}
        finished={finished}
        deleted={!!j.output_deleted_at}
        live={live}
        follow={!finished}
        onEnd={() => {
          if (live) job.reload();
        }}
      />
    </div>
  );
}

function UsedBy({ id }: { id: string }) {
  const uses = useLoad((s) => api.get<CollectionUse[]>(`/collections/${id}/used-by`, s), [id]);
  const { sorted, th } = useSort(
    uses.data ?? [],
    {
      project: (u) => u.project_name,
      version: (u) => u.version,
      synced: (u) => u.synced_at,
    },
    { key: "project", dir: "asc" },
  );
  return (
    <Card
      title="Used by"
      subtitle="Projects whose last sync installed it"
      after={
        sorted.length > 0 && (
          <Table aria-label="Used by" variant="compact">
            <Thead>
              <Tr>
                <Th sort={th("project")}>Project</Th>
                <Th sort={th("version")}>Version</Th>
                <Th sort={th("synced")}>Synced</Th>
              </Tr>
            </Thead>
            <Tbody>
              {sorted.map((u) => (
                <Tr key={u.project_id}>
                  <Td dataLabel="Project">
                    <KindLink kind="project" to={`/projects/${u.project_id}?tab=content`}>
                      {u.project_name}
                    </KindLink>
                  </Td>
                  <Td dataLabel="Version" className="glodrik-mono">
                    {u.version ?? none()}
                  </Td>
                  <Td dataLabel="Synced">{u.synced_at ? formatAgo(u.synced_at) : none()}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )
      }
    >
      {uses.error ? (
        <Row term="Projects">
          <span className="glodrik-danger-text">{uses.error}</span>
        </Row>
      ) : uses.data && !uses.data.length ? (
        <Row term="Projects">{none("No project you can see has installed it")}</Row>
      ) : undefined}
    </Card>
  );
}

/** Deleting a collection or role with all its versions, naming the projects whose last sync installed it: their
 * next sync fails. */
export function DeleteCollectionModal({
  c,
  onClose,
  onDone,
}: {
  c: Collection;
  onClose: () => void;
  onDone: () => void;
}) {
  const uses = useLoad((s) => api.get<CollectionUse[]>(`/collections/${c.id}/used-by`, s), [c.id]);
  const noun = kindNoun(c.kind);
  const using = uses.data ?? [];
  return (
    <ConfirmModal
      title={`Delete ${noun}?`}
      confirm={`Delete ${noun}`}
      icon={<TrashIcon />}
      disabled={!uses.data && !uses.error}
      action={() => api.delete(`/collections/${c.id}`)}
      onClose={onClose}
      onDone={onDone}
    >
      <DialogObject
        kind={c.kind}
        label={c.kind === "role" ? "Role" : "Collection"}
        name={`${c.namespace}.${c.name}`}
        chip={`${c.version_count} ${c.version_count === 1 ? "version" : "versions"}`}
      />
      {using.length > 0 && (
        <>
          <p>
            {using.length === 1 ? "This project's" : `These ${using.length} projects'`} last sync
            installed it; their next sync fails:
          </p>
          <ul className="glodrik-panel glodrik-dialog-list" aria-label="Installed by">
            {using.map((u) => (
              <li key={u.project_id}>
                <span className="glodrik-strong glodrik-break">{u.project_name}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </ConfirmModal>
  );
}

/** Deleting a version, naming the projects whose last sync installed it: their next sync needs another. */
function DeleteVersionModal({
  kind,
  fqcn,
  collectionId,
  version,
  onClose,
  onDone,
}: {
  kind: Collection["kind"];
  fqcn: string;
  collectionId: string;
  version: CollectionVersion;
  onClose: () => void;
  onDone: () => void;
}) {
  const uses = useLoad(
    (s) => api.get<CollectionUse[]>(`/collections/${collectionId}/used-by`, s),
    [collectionId],
  );
  const using = (uses.data ?? []).filter((u) => u.version === version.version);
  return (
    <ConfirmModal
      title="Delete version?"
      confirm="Delete version"
      icon={<TrashIcon />}
      disabled={!uses.data && !uses.error}
      action={() => api.delete(`/collection-versions/${version.id}`)}
      onClose={onClose}
      onDone={onDone}
    >
      <DialogObject kind={kind} label="Version" name={fqcn} detail={version.version} />
      {using.length > 0 ? (
        <>
          <p>
            {using.length === 1 ? "This project's" : `These ${using.length} projects'`} last sync
            installed it; their next sync installs another version or fails:
          </p>
          <ul className="glodrik-panel glodrik-dialog-list" aria-label="Installed by">
            {using.map((u) => (
              <li key={u.project_id}>
                <span className="glodrik-strong glodrik-break">{u.project_name}</span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p>Installs that ask for exactly this version fail afterwards.</p>
      )}
    </ConfirmModal>
  );
}
