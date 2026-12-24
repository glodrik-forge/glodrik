// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Breadcrumb,
  BreadcrumbItem,
  Bullseye,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  Masthead,
  MastheadMain,
  MastheadToggle,
  MenuToggle,
  Modal,
  ModalBody,
  ModalHeader,
  Nav,
  NavExpandable,
  NavItem,
  NavList,
  Page,
  PageContext,
  PageFooter,
  PageSection,
  PageSidebar,
  PageSidebarBody,
  PageToggleButton,
  Spinner,
} from "@patternfly/react-core";
import CollapseIcon from "@patternfly/react-icons/dist/esm/icons/angle-double-left-icon";
import ChevronIcon from "@patternfly/react-icons/dist/esm/icons/angle-down-icon";
import SettingsIcon from "@patternfly/react-icons/dist/esm/icons/cog-icon";
import DownloadIcon from "@patternfly/react-icons/dist/esm/icons/download-icon";
import HistoryIcon from "@patternfly/react-icons/dist/esm/icons/history-icon";
import HomeIcon from "@patternfly/react-icons/dist/esm/icons/home-icon";
import MoonIcon from "@patternfly/react-icons/dist/esm/icons/moon-icon";
import BellIcon from "@patternfly/react-icons/dist/esm/icons/outlined-bell-icon";
import HelpIcon from "@patternfly/react-icons/dist/esm/icons/outlined-question-circle-icon";
import SunIcon from "@patternfly/react-icons/dist/esm/icons/rh-standard-sun-icon";
import SearchIcon from "@patternfly/react-icons/dist/esm/icons/search-icon";
import TopologyIcon from "@patternfly/react-icons/dist/esm/icons/topology-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import { type ComponentProps, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import {
  ApiError,
  type AuthState,
  api,
  authState,
  can,
  confirmSignedIn,
  onAuthChange,
  signOut,
  type User,
} from "./api";
import { useOtherApiVersion } from "./apiVersion";
import { BreadcrumbContext, type Crumb, type Tail, type Trail } from "./breadcrumb";
import { ApiTokensModal } from "./components/ApiTokens";
import { ErrorPage } from "./components/ErrorPage";
import { setDateFormat } from "./components/format";
import { Wordmark } from "./components/Logo";
import { SearchDialog } from "./components/SearchDialog";
import { SignInsModal } from "./components/SignIns";
import { errorPageCode } from "./errorPages";
import { KeysProvider, useKeyboardHelp } from "./keys";
import { KIND_ICONS, type KindTone, toneClass } from "./kindIcons";
import { DOCUMENTATION_URL, SOURCE_URL } from "./links";
import { MeContext } from "./me";
import { OrgProvider, useOrg } from "./org";
import { useOwners } from "./owners";
import { AboutPage } from "./pages/About";
import { AuditLogPage } from "./pages/AuditLog";
import { CollectionPage } from "./pages/Collection";
import { CollectionsPage } from "./pages/Collections";
import { ComparePage } from "./pages/Compare";
import { CredentialPage } from "./pages/Credential";
import { CredentialFormPage } from "./pages/CredentialForm";
import { CredentialsPage } from "./pages/Credentials";
import { EnvironmentPage } from "./pages/Environment";
import { EnvironmentFormPage } from "./pages/EnvironmentForm";
import { EnvironmentsPage } from "./pages/Environments";
import { GatewayFormPage } from "./pages/GatewayForm";
import { UserGroupPage } from "./pages/Group";
import { GroupFormPage } from "./pages/GroupForm";
import { HostPage } from "./pages/Host";
import { HostFormPage } from "./pages/HostForm";
import { InventoryPage } from "./pages/Inventories";
import { InventoryFormPage } from "./pages/InventoryForm";
import { InventoryGroupPage } from "./pages/InventoryGroup";
import { InventoriesPage } from "./pages/InventoryList";
import { JobPage } from "./pages/Job";
import { JobsPage } from "./pages/Jobs";
import { LibraryInstallPage } from "./pages/LibraryInstall";
import { Login } from "./pages/Login";
import { NamespacePage } from "./pages/Namespace";
import { NamespaceFormPage } from "./pages/NamespaceForm";
import { NamespacesPage } from "./pages/Namespaces";
import { NotificationsPage } from "./pages/Notifications";
import { NotifierPage } from "./pages/Notifier";
import { NotifierFormPage } from "./pages/NotifierForm";
import { OrganizationPage } from "./pages/Organization";
import {
  NewOrganizationPage,
  OrganizationFormPage,
  TeamFormPage,
  UserGroupFormPage,
} from "./pages/OrganizationForms";
import { OverviewPage } from "./pages/Overview";
import { ProjectPage } from "./pages/ProjectDetail";
import { ProjectFormPage } from "./pages/ProjectForm";
import { ProjectsPage } from "./pages/ProjectList";
import { RemoteSourcePage } from "./pages/RemoteSource";
import { RemoteSourceFormPage } from "./pages/RemoteSourceForm";
import { RemoteSourcesPage } from "./pages/RemoteSources";
import { ScheduleFormPage } from "./pages/ScheduleForm";
import { SchedulesPage } from "./pages/Schedules";
import { SettingsPage } from "./pages/Settings";
import { SourceFormPage } from "./pages/SourceForm";
import { TeamPage } from "./pages/Team";
import { TemplatePage } from "./pages/Template";
import { TemplateFormPage } from "./pages/TemplateForm";
import { TemplateSurveyEditPage } from "./pages/TemplateSurvey";
import { TemplatesPage } from "./pages/Templates";
import { TopologyPage } from "./pages/Topology";
import { ChangePasswordModal, UserFormPage, UsersPage } from "./pages/Users";
import { useTheme } from "./theme";

function useAuth(): AuthState {
  const [state, set] = useState(authState);
  useEffect(() => onAuthChange(() => set(authState())), []);
  return state;
}

/** The signed-in user, asked for whenever the browser may be signed in (a new tab, another tab signed in); a 401
 * (no session or an expired one) marks it signed out, which shows the sign-in page. */
function useMe(auth: AuthState) {
  const [me, setMe] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<number | null>(null);
  const [tick, setTick] = useState(0);
  const signedOut = auth === "out";
  // biome-ignore lint/correctness/useExhaustiveDependencies: tick asks again
  useEffect(() => {
    setMe(null);
    setError(null);
    setStatus(null);
    if (signedOut) return;
    const ctl = new AbortController();
    api.get<User>("/me", ctl.signal).then(
      (u) => {
        setDateFormat(u.date_format);
        setMe(u);
        confirmSignedIn();
      },
      (e) => {
        if (ctl.signal.aborted || authState() === "out") return;
        setError(e instanceof Error ? e.message : String(e));
        setStatus(e instanceof ApiError ? e.status : null);
      },
    );
    return () => ctl.abort();
  }, [signedOut, tick]);
  const retry = useCallback(() => setTick((t) => t + 1), []);
  return { me, error, status, retry };
}

/** also: other paths that belong to the entry (the organization's teams and groups). */
type NavEntry = {
  to: string;
  label: string;
  icon: React.ReactNode;
  tone: KindTone;
  show?: boolean;
  also?: string[];
};

/** The masthead's help: the documentation and the About page (a help center later). */
function HelpMenu() {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  return (
    <Dropdown
      isOpen={open}
      onOpenChange={setOpen}
      popperProps={{ position: "end" }}
      toggle={(ref) => (
        <MenuToggle
          ref={ref}
          variant="plain"
          isExpanded={open}
          onClick={() => setOpen(!open)}
          aria-label="Help"
        >
          <HelpIcon />
        </MenuToggle>
      )}
    >
      <DropdownList>
        <DropdownItem to={DOCUMENTATION_URL} isExternalLink onClick={() => setOpen(false)}>
          Documentation
        </DropdownItem>
        <DropdownItem
          onClick={() => {
            setOpen(false);
            navigate("/about");
          }}
        >
          About Glodrik
        </DropdownItem>
      </DropdownList>
    </Dropdown>
  );
}

function UserMenu({ me }: { me: User }) {
  const [open, setOpen] = useState(false);
  const [changing, setChanging] = useState(false);
  const [signIns, setSignIns] = useState(false);
  const [tokens, setTokens] = useState(false);
  const name = me.name || me.username;
  const initials = name
    .split(/[\s._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("");
  return (
    <>
      <Dropdown
        isOpen={open}
        onOpenChange={setOpen}
        popperProps={{ position: "end" }}
        toggle={(ref) => (
          <MenuToggle
            ref={ref}
            variant="plain"
            isExpanded={open}
            onClick={() => setOpen(!open)}
            aria-label="Account"
            className="glodrik-user"
          >
            <span className="glodrik-avatar" aria-hidden="true">
              {initials}
            </span>
            <span className="glodrik-user-name">{name}</span>
            <ChevronIcon className="glodrik-user-chevron" aria-hidden="true" />
          </MenuToggle>
        )}
      >
        <DropdownList>
          <DropdownItem
            onClick={() => {
              setOpen(false);
              setSignIns(true);
            }}
          >
            Recent sign-ins
          </DropdownItem>
          <DropdownItem
            onClick={() => {
              setOpen(false);
              setTokens(true);
            }}
          >
            API tokens
          </DropdownItem>
          {!me.sso && (
            <DropdownItem
              onClick={() => {
                setOpen(false);
                setChanging(true);
              }}
            >
              Change password
            </DropdownItem>
          )}
          <DropdownItem onClick={() => void signOut()}>Sign out</DropdownItem>
        </DropdownList>
      </Dropdown>
      {changing && <ChangePasswordModal onClose={() => setChanging(false)} />}
      {signIns && <SignInsModal onClose={() => setSignIns(false)} />}
      {tokens && <ApiTokensModal onClose={() => setTokens(false)} />}
    </>
  );
}

/** Organizations are isolated, so the UI shows one at a time. */
function OrgSwitcher({ compact = false }: { compact?: boolean }) {
  const { orgs, current, select } = useOrg();
  const { isSidebarOpen } = useContext(PageContext);
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  if (isSidebarOpen === compact || !current) return null;
  const name = current.name;
  return (
    <>
      <Dropdown
        isOpen={open}
        onOpenChange={setOpen}
        popperProps={compact ? undefined : { width: "trigger" }}
        toggle={(ref) => (
          <MenuToggle
            ref={ref}
            isExpanded={open}
            onClick={() => setOpen(!open)}
            aria-label={compact ? `Organization: ${name}` : "Organization"}
            title={compact ? `Organization: ${name}` : undefined}
            icon={<KIND_ICONS.organization />}
            isFullWidth={!compact}
            className={compact ? "glodrik-org-compact" : "glodrik-org-toggle"}
          >
            {name}
          </MenuToggle>
        )}
      >
        <DropdownList>
          {orgs.map((o) => (
            <DropdownItem
              key={o.id}
              isSelected={o.id === current.id}
              onClick={() => {
                select(o.id);
                setOpen(false);
                navigate("/templates");
              }}
            >
              {o.name}
            </DropdownItem>
          ))}
        </DropdownList>
      </Dropdown>
      <TeamSwitcher compact={compact} />
    </>
  );
}

/** The team new objects belong to (optional): pre-filled as their owner, still changeable in the form. Only teams
 * the user may create in are offered. */
function TeamSwitcher({ compact }: { compact: boolean }) {
  const { team, selectTeam } = useOrg();
  const owners = useOwners();
  const [open, setOpen] = useState(false);
  const teams = owners.teams.filter((t) => can(t, "edit"));
  if (!teams.length) return null;
  const name = owners.chosenTeam ? owners.teamLabel(owners.chosenTeam) : "All teams";
  return (
    <Dropdown
      isOpen={open}
      onOpenChange={setOpen}
      popperProps={compact ? undefined : { width: "trigger" }}
      toggle={(ref) => (
        <MenuToggle
          ref={ref}
          isExpanded={open}
          onClick={() => setOpen(!open)}
          aria-label={compact ? `Team: ${name}` : "Team"}
          title={compact ? `Team: ${name}` : undefined}
          icon={<KIND_ICONS.team />}
          isFullWidth={!compact}
          className={compact ? "glodrik-org-compact" : "glodrik-org-toggle"}
        >
          {name}
        </MenuToggle>
      )}
    >
      <DropdownList>
        <DropdownItem
          isSelected={!owners.chosenTeam}
          onClick={() => {
            selectTeam(null);
            setOpen(false);
          }}
        >
          All teams
        </DropdownItem>
        {teams.map((t) => (
          <DropdownItem
            key={t.id}
            isSelected={t.id === team}
            onClick={() => {
              selectTeam(t.id);
              setOpen(false);
            }}
          >
            {owners.teamLabel(t.id)}
          </DropdownItem>
        ))}
      </DropdownList>
    </Dropdown>
  );
}

export function App() {
  const auth = useAuth();
  const { me, error, status, retry } = useMe(auth);
  if (auth === "out") return <Login />;
  const failed = errorPageCode(status, error);
  if (!me && failed) return <ErrorPage code={failed} retry={retry} />;
  if (!me) {
    return (
      <Bullseye>
        {error ? (
          <Alert
            variant="danger"
            title={error}
            actionLinks={
              <Button variant="link" isInline onClick={() => void signOut()}>
                Sign out
              </Button>
            }
          />
        ) : (
          <Spinner aria-label="Loading" />
        )}
      </Bullseye>
    );
  }
  return (
    <MeContext.Provider value={me}>
      <OrgProvider key={me.id}>
        <Shell me={me} />
      </OrgProvider>
    </MeContext.Provider>
  );
}

/** The API answers with another version than this page's: after an update, or on another host during a rolling
 * update. */
function NewVersion() {
  const version = useOtherApiVersion();
  if (!version) return null;
  return (
    <PageSection padding={{ default: "noPadding" }}>
      <Alert
        variant="info"
        isInline
        title={`Glodrik is now version ${version}. Reload the page to use it.`}
        actionLinks={
          <Button variant="link" isInline onClick={() => window.location.reload()}>
            Reload
          </Button>
        }
      />
    </PageSection>
  );
}

/** PatternFly supplies the destination as href; React Router's Link takes to. */
function ShellNavLink({ href, onClick, ...props }: ComponentProps<"a">) {
  const { isMobile, isSidebarOpen, onSidebarToggle } = useContext(PageContext);
  return (
    <Link
      to={href ?? "/"}
      {...props}
      onClick={(event) => {
        onClick?.(event);
        if (
          isMobile &&
          isSidebarOpen &&
          !event.defaultPrevented &&
          event.button === 0 &&
          !event.ctrlKey &&
          !event.metaKey &&
          !event.shiftKey &&
          !event.altKey
        ) {
          onSidebarToggle();
        }
      }}
    />
  );
}

const SHELL_PANELS = {
  notifications: {
    title: "Notification inbox",
    message: "The in-app notification inbox is planned.",
  },
};
type ShellPanel = keyof typeof SHELL_PANELS | "search";

function ShellDialog({
  panel,
  onClose,
}: {
  panel: Exclude<ShellPanel, "search">;
  onClose: () => void;
}) {
  const { title, message } = SHELL_PANELS[panel];
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="glodrik-shell-dialog-title">
      <ModalHeader title={title} labelId="glodrik-shell-dialog-title" />
      <ModalBody>
        <p>{message}</p>
        {panel === "notifications" && (
          <Link to="/notifications" onClick={onClose}>
            Notification configuration
          </Link>
        )}
      </ModalBody>
    </Modal>
  );
}

/** The footer's "Keyboard shortcuts": the app's keyboard help, with the current page's keys (keys.tsx). */
function ShortcutsButton() {
  const openHelp = useKeyboardHelp();
  return (
    <Button variant="link" isInline onClick={openHelp}>
      Keyboard shortcuts
    </Button>
  );
}

function Shell({ me }: { me: User }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [trail, setTrail] = useState<Trail | null>(null);
  const [tail, setTail] = useState<Tail | null>(null);
  const breadcrumb = useMemo(() => ({ setTrail, setTail }), []);
  const { current, orgs, loaded } = useOrg();
  const mayAudit = me.is_admin || orgs.some((o) => o.access.includes("admin"));

  const { theme, toggle } = useTheme();
  const [panel, setPanel] = useState<ShellPanel | null>(null);
  useEffect(() => {
    function openSearch(event: KeyboardEvent) {
      if (
        (event.ctrlKey || event.metaKey) &&
        event.key.toLowerCase() === "k" &&
        !document.querySelector('[role="dialog"]')
      ) {
        event.preventDefault();
        setPanel("search");
      }
    }
    window.addEventListener("keydown", openSearch);
    return () => window.removeEventListener("keydown", openSearch);
  }, []);
  const groups: { title: string; entries: NavEntry[] }[] = [
    {
      title: "Workspace",
      entries: [
        { to: "/overview", label: "Overview", icon: <HomeIcon />, tone: "automation" },
        { to: "/projects", label: "Projects", icon: <KIND_ICONS.project />, tone: "automation" },
        { to: "/templates", label: "Templates", icon: <KIND_ICONS.template />, tone: "automation" },
        { to: "/jobs", label: "Jobs", icon: <KIND_ICONS.job />, tone: "automation" },
        { to: "/schedules", label: "Schedules", icon: <KIND_ICONS.schedule />, tone: "automation" },
      ],
    },
    {
      title: "Infrastructure",
      entries: [
        { to: "/inventories", label: "Inventories", icon: <KIND_ICONS.inventory />, tone: "infra" },
        {
          to: "/credentials",
          label: "Credentials",
          icon: <KIND_ICONS.credential />,
          tone: "infra",
        },
        {
          to: "/environments",
          label: "Environments",
          icon: <KIND_ICONS.execution_environment />,
          tone: "infra",
        },
        {
          to: "/notifications",
          label: "Notifications",
          icon: <KIND_ICONS.notifier />,
          tone: "infra",
        },
      ],
    },
    {
      title: "Library",
      entries: [
        {
          to: "/library/namespaces",
          label: "Namespaces",
          icon: <KIND_ICONS.namespace />,
          tone: "library",
        },
        {
          to: "/library/collections",
          label: "Collections",
          icon: <KIND_ICONS.collection />,
          tone: "library",
        },
        {
          to: "/library/roles",
          label: "Roles",
          icon: <KIND_ICONS.role />,
          tone: "library",
        },
        {
          to: "/library/remote-sources",
          label: "Remote sources",
          icon: <KIND_ICONS.remote_source />,
          tone: "library",
        },
        {
          to: "/library/install",
          label: "Use the Library",
          icon: <DownloadIcon />,
          tone: "library",
        },
      ],
    },
    {
      title: "Administration",
      entries: [
        {
          to: "/organization",
          label: "Organization",
          icon: <KIND_ICONS.organization />,
          tone: "admin",
          show: Boolean(current),
          also: ["/teams", "/groups"],
        },
        // Users are global, the infrastructure only for system admins.
        { to: "/users", label: "Users", icon: <UserIcon />, tone: "admin", show: me.is_admin },
        {
          to: "/topology",
          label: "Topology",
          icon: <TopologyIcon />,
          tone: "admin",
          show: me.is_admin,
        },
        // System admins see everything, organization admins their organizations' entries.
        { to: "/audit", label: "Audit log", icon: <HistoryIcon />, tone: "admin", show: mayAudit },
      ],
    },
  ];

  // An entry's icon in its kind's tone (kindIcons.ts), in the navigation and the search dialog's pages.
  const toned = (entry: NavEntry) => <span className={toneClass(entry.tone)}>{entry.icon}</span>;
  const pages = groups
    .flatMap(({ entries }) => entries.filter((entry) => entry.show !== false))
    .map((entry) => ({ to: entry.to, label: entry.label, icon: toned(entry) }));
  const active = groups
    .flatMap(({ title, entries }) =>
      entries.filter((entry) => entry.show !== false).map((entry) => ({ ...entry, group: title })),
    )
    .find((entry) =>
      [entry.to, ...(entry.also ?? [])].some(
        (to) => location.pathname === to || location.pathname.startsWith(to + "/"),
      ),
    );

  // An object or form page's way there (breadcrumb.ts): its section, then its steps, a view inside it last.
  const steps: Crumb[] | null = (() => {
    if (trail?.pathname !== location.pathname) return null;
    const section = trail.section ?? (active ? { label: active.label, to: active.to } : null);
    const items = [...(section ? [section] : []), ...trail.items];
    if (tail?.pathname === location.pathname && items.length) {
      items[items.length - 1] = { label: items[items.length - 1]!.label, onClick: tail.onBack };
      items.push({ label: tail.label });
    }
    return items.length > 1 ? items : null;
  })();

  const masthead = (
    <Masthead className="glodrik-masthead" display={{ default: "inline" }}>
      <MastheadMain>
        <MastheadToggle>
          <PageToggleButton
            isHamburgerButton
            aria-label="Navigation"
            aria-controls="glodrik-sidebar"
          />
        </MastheadToggle>
      </MastheadMain>
      <OrgSwitcher compact />
      <Breadcrumb
        className={`glodrik-shell-crumb${steps ? " glodrik-shell-crumb-trail" : ""}`}
        aria-label="Current section"
      >
        {/* The navigation group names where a list is; on an object page its steps need the room. */}
        {active && !steps && <BreadcrumbItem>{active.group}</BreadcrumbItem>}
        {steps ? (
          steps.map((c, i) =>
            i < steps.length - 1 ? (
              // The step before the current page stays on narrow screens: the way back.
              <BreadcrumbItem
                key={i}
                className={i === steps.length - 2 ? "glodrik-shell-crumb-back" : undefined}
                render={({ className }) => (
                  // A view inside the page (onClick) goes back without leaving it; still a link, like every step.
                  <Link
                    to={c.to ?? `${location.pathname}${location.search}`}
                    className={className}
                    title={c.label}
                    onClick={
                      c.onClick &&
                      ((e) => {
                        e.preventDefault();
                        c.onClick!();
                      })
                    }
                  >
                    {c.label}
                  </Link>
                )}
              />
            ) : (
              <BreadcrumbItem key={i} className="glodrik-shell-crumb-current" aria-current="page">
                <span title={c.label}>{c.label}</span>
              </BreadcrumbItem>
            ),
          )
        ) : (
          <BreadcrumbItem aria-current="page">
            {/* A page outside the navigation (Settings, About) names itself. */}
            {active?.label ??
              (trail?.pathname === location.pathname ? trail.items[0]?.label : undefined) ??
              "Glodrik"}
          </BreadcrumbItem>
        )}
      </Breadcrumb>
      <div className="glodrik-masthead-tools">
        <Button
          variant="secondary"
          className="glodrik-shell-search"
          icon={<SearchIcon />}
          aria-label="Search Glodrik"
          onClick={() => setPanel("search")}
        >
          <span>Search Glodrik…</span>
          <kbd>Ctrl K</kbd>
        </Button>
        <div className="glodrik-masthead-actions">
          <Button
            variant="plain"
            icon={theme === "dark" ? <MoonIcon /> : <SunIcon noDefaultStyle />}
            aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
            title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
            onClick={toggle}
          />
          <Button
            variant="plain"
            icon={<BellIcon />}
            aria-label="Notification inbox"
            onClick={() => setPanel("notifications")}
          />
          <HelpMenu />
        </div>
        <UserMenu me={me} />
      </div>
    </Masthead>
  );

  const sidebar = (
    <PageSidebar className="glodrik-sidebar" id="glodrik-sidebar">
      <PageSidebarBody className="glodrik-sidebar-top">
        <Link to="/" className="glodrik-brand">
          <Wordmark />
        </Link>
        {current && (
          <div className="glodrik-sidebar-org">
            <p className="glodrik-sidebar-label">Organization</p>
            <OrgSwitcher />
          </div>
        )}
      </PageSidebarBody>
      <PageSidebarBody isFilled>
        <Nav aria-label="Main">
          {groups.map((group) => {
            const entries = group.entries.filter((entry) => entry.show !== false);
            if (!entries.length) return null;
            const items = entries.map((entry) => (
              <NavItem
                key={entry.to}
                isActive={active?.to === entry.to}
                icon={toned(entry)}
                to={entry.to}
                component={ShellNavLink}
              >
                {entry.label}
              </NavItem>
            ));
            return (
              <NavList key={group.title}>
                <NavExpandable title={group.title} className="glodrik-nav-group" isExpanded>
                  {items}
                </NavExpandable>
              </NavList>
            );
          })}
        </Nav>
      </PageSidebarBody>
      <PageSidebarBody className="glodrik-sidebar-bottom">
        {me.is_admin && (
          <Button
            variant="plain"
            icon={<SettingsIcon />}
            onClick={() => navigate("/settings")}
            className={location.pathname.startsWith("/settings") ? "glodrik-current" : undefined}
          >
            Settings
          </Button>
        )}
        <PageToggleButton
          id="glodrik-sidebar-collapse"
          aria-label="Collapse sidebar"
          aria-controls="glodrik-sidebar"
          icon={<CollapseIcon />}
        >
          Collapse sidebar
        </PageToggleButton>
      </PageSidebarBody>
    </PageSidebar>
  );

  const footer = (
    <PageFooter className="glodrik-shell-footer">
      <span>Glodrik{import.meta.env.DEV && " · Development build"}</span>
      <nav aria-label="Footer" className="glodrik-footer-links">
        <a href={DOCUMENTATION_URL} target="_blank" rel="noopener noreferrer">
          Documentation
        </a>
        <a href={SOURCE_URL} target="_blank" rel="noopener noreferrer">
          Source code
        </a>
        <ShortcutsButton />
      </nav>
    </PageFooter>
  );

  return (
    <KeysProvider>
      <BreadcrumbContext.Provider value={breadcrumb}>
        <Page
          masthead={masthead}
          sidebar={sidebar}
          footer={footer}
          isManagedSidebar
          className="glodrik-page"
        >
          <NewVersion />
          <Routes>
            <Route path="/" element={<Navigate to="/overview" replace />} />
            <Route path="/overview" element={<OverviewPage />} />
            <Route path="/templates" element={<TemplatesPage />} />
            <Route path="/templates/new" element={<TemplateFormPage />} />
            <Route path="/templates/:id" element={<TemplatePage />} />
            <Route path="/templates/:id/edit" element={<TemplateFormPage />} />
            <Route path="/templates/:id/survey/edit" element={<TemplateSurveyEditPage />} />
            <Route path="/jobs" element={<JobsPage />} />
            <Route path="/jobs/compare" element={<ComparePage />} />
            <Route path="/jobs/:id" element={<JobPage />} />
            <Route path="/schedules" element={<SchedulesPage />} />
            <Route path="/schedules/new" element={<ScheduleFormPage />} />
            <Route path="/schedules/:id/edit" element={<ScheduleFormPage />} />
            <Route path="/inventories" element={<InventoriesPage />} />
            <Route path="/inventories/new" element={<InventoryFormPage />} />
            <Route path="/inventories/:id/edit" element={<InventoryFormPage />} />
            <Route path="/inventories/:id" element={<InventoryPage />} />
            <Route path="/inventories/:inv/hosts/new" element={<HostFormPage />} />
            <Route path="/inventories/:inv/hosts/:id/edit" element={<HostFormPage />} />
            <Route path="/inventories/:inv/groups/new" element={<GroupFormPage />} />
            <Route path="/inventories/:inv/groups/:id/edit" element={<GroupFormPage />} />
            <Route path="/inventories/:inv/groups/:id" element={<InventoryGroupPage />} />
            <Route path="/inventories/:inv/sources/new" element={<SourceFormPage />} />
            <Route path="/inventories/:inv/sources/:id/edit" element={<SourceFormPage />} />
            <Route path="/inventories/:inv/hosts/:id" element={<HostPage />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/projects/new" element={<ProjectFormPage />} />
            <Route path="/projects/:id" element={<ProjectPage />} />
            <Route path="/projects/:id/edit" element={<ProjectFormPage />} />
            <Route path="/credentials" element={<CredentialsPage />} />
            <Route path="/credentials/new" element={<CredentialFormPage />} />
            <Route path="/credentials/:id" element={<CredentialPage />} />
            <Route path="/credentials/:id/edit" element={<CredentialFormPage />} />
            <Route path="/environments" element={<EnvironmentsPage />} />
            <Route path="/environments/new" element={<EnvironmentFormPage />} />
            <Route path="/environments/:id" element={<EnvironmentPage />} />
            <Route path="/environments/:id/edit" element={<EnvironmentFormPage />} />
            <Route path="/library/namespaces" element={<NamespacesPage />} />
            <Route path="/library/namespaces/new" element={<NamespaceFormPage />} />
            <Route path="/library/namespaces/:id" element={<NamespacePage />} />
            <Route path="/library/namespaces/:id/edit" element={<NamespaceFormPage />} />
            <Route path="/library/collections" element={<CollectionsPage />} />
            <Route path="/library/collections/:id" element={<CollectionPage />} />
            <Route path="/library/roles" element={<CollectionsPage kind="role" />} />
            <Route path="/library/roles/:id" element={<CollectionPage />} />
            <Route path="/library/remote-sources" element={<RemoteSourcesPage />} />
            <Route path="/library/remote-sources/new" element={<RemoteSourceFormPage />} />
            <Route path="/library/remote-sources/:id" element={<RemoteSourcePage />} />
            <Route path="/library/remote-sources/:id/edit" element={<RemoteSourceFormPage />} />
            <Route path="/library/install" element={<LibraryInstallPage />} />
            <Route path="/notifications" element={<NotificationsPage />} />
            <Route path="/notifications/new" element={<NotifierFormPage />} />
            <Route path="/notifications/:id" element={<NotifierPage />} />
            <Route path="/notifications/:id/edit" element={<NotifierFormPage />} />
            <Route path="/organization" element={<OrganizationPage />} />
            <Route path="/organization/edit" element={<OrganizationFormPage />} />
            <Route path="/organization/new" element={<NewOrganizationPage />} />
            <Route path="/teams/new" element={<TeamFormPage />} />
            <Route path="/teams/:id" element={<TeamPage />} />
            <Route path="/teams/:id/edit" element={<TeamFormPage />} />
            <Route path="/groups/new" element={<UserGroupFormPage />} />
            <Route path="/groups/:id" element={<UserGroupPage />} />
            <Route path="/groups/:id/edit" element={<UserGroupFormPage />} />
            {me.is_admin && <Route path="/users" element={<UsersPage />} />}
            {me.is_admin && <Route path="/settings" element={<SettingsPage />} />}
            <Route path="/about" element={<AboutPage me={me} />} />
            {me.is_admin && <Route path="/users/new" element={<UserFormPage />} />}
            {me.is_admin && <Route path="/users/:id/edit" element={<UserFormPage />} />}
            {me.is_admin && <Route path="/topology" element={<TopologyPage />} />}
            {me.is_admin && <Route path="/topology/gateways/new" element={<GatewayFormPage />} />}
            {me.is_admin && (
              <Route path="/topology/gateways/:id/edit" element={<GatewayFormPage />} />
            )}
            {(mayAudit || !loaded) && <Route path="/audit" element={<AuditLogPage me={me} />} />}
            <Route path="*" element={<ErrorPage code="404" />} />
          </Routes>
          {panel === "search" && <SearchDialog pages={pages} onClose={() => setPanel(null)} />}
          {panel && panel !== "search" && (
            <ShellDialog panel={panel} onClose={() => setPanel(null)} />
          )}
        </Page>
      </BreadcrumbContext.Provider>
    </KeysProvider>
  );
}
