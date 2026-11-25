import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import {
  Alert, Bullseye, Button, Divider, Dropdown, DropdownGroup, DropdownItem, DropdownList,
  Masthead, MastheadBrand, MastheadMain, MastheadToggle, MenuToggle, Nav, NavGroup, NavItem, Page,
  PageSidebar, PageSidebarBody, PageToggleButton, Spinner,
} from "@patternfly/react-core";
import BuildingIcon from "@patternfly/react-icons/dist/esm/icons/building-icon";
import FileAltIcon from "@patternfly/react-icons/dist/esm/icons/file-alt-icon";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import LayerGroupIcon from "@patternfly/react-icons/dist/esm/icons/layer-group-icon";
import PlayIcon from "@patternfly/react-icons/dist/esm/icons/play-icon";
import OutlinedClockIcon from "@patternfly/react-icons/dist/esm/icons/outlined-clock-icon";
import BellIcon from "@patternfly/react-icons/dist/esm/icons/bell-icon";
import HomeIcon from "@patternfly/react-icons/dist/esm/icons/home-icon";
import ServerIcon from "@patternfly/react-icons/dist/esm/icons/server-icon";
import CubeIcon from "@patternfly/react-icons/dist/esm/icons/cube-icon";
import HistoryIcon from "@patternfly/react-icons/dist/esm/icons/history-icon";
import TopologyIcon from "@patternfly/react-icons/dist/esm/icons/topology-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { LogoMark } from "./components/Logo";
import { useTheme, type ThemeChoice } from "./theme";
import { api, getToken, onTokenChange, signOut, type User } from "./api";
import { MeContext } from "./me";
import { OrgProvider, useOrg } from "./org";
import { NewOrganizationModal, OrganizationPage } from "./pages/Organization";
import { ChangePasswordModal, UsersPage } from "./pages/Users";
import { TopologyPage } from "./pages/Topology";
import { AuditLogPage } from "./pages/AuditLog";
import { SignInsModal } from "./components/SignIns";
import { ApiTokensModal } from "./components/ApiTokens";
import { Login } from "./pages/Login";
import { TemplatePage } from "./pages/Template";
import { TemplateFormPage } from "./pages/TemplateForm";
import { TemplatesPage } from "./pages/Templates";
import { JobsPage } from "./pages/Jobs";
import { OverviewPage } from "./pages/Overview";
import { NotificationsPage } from "./pages/Notifications";
import { ScheduleFormPage } from "./pages/ScheduleForm";
import { SchedulesPage } from "./pages/Schedules";
import { JobPage } from "./pages/Job";
import { InventoryPage } from "./pages/Inventories";
import { InventoryFormPage } from "./pages/InventoryForm";
import { SourceFormPage } from "./pages/SourceForm";
import { HostFormPage } from "./pages/HostForm";
import { GroupFormPage } from "./pages/GroupForm";
import { InventoriesPage } from "./pages/InventoryList";
import { HostPage } from "./pages/Host";
import { ProjectsPage } from "./pages/ProjectList";
import { ProjectPage } from "./pages/ProjectDetail";
import { ProjectFormPage } from "./pages/ProjectForm";
import { CredentialsPage } from "./pages/Credentials";
import { EnvironmentPage, EnvironmentsPage } from "./pages/Environments";

function useToken(): string | null {
  const [token, set] = useState(getToken);
  useEffect(() => onTokenChange(() => set(getToken())), []);
  return token;
}

/** The signed-in user; a 401 (expired session) clears the token, which shows the sign-in page. */
function useMe(token: string | null): { me: User | null; error: string | null } {
  const [me, setMe] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setMe(null);
    setError(null);
    if (!token) return;
    const ctl = new AbortController();
    api.get<User>("/me", ctl.signal).then(setMe, (e) => {
      if (!ctl.signal.aborted) setError(e instanceof Error ? e.message : String(e));
    });
    return () => ctl.abort();
  }, [token]);
  return { me, error };
}

type NavEntry = { to: string; label: string; icon: React.ReactNode; show?: boolean };

function UserMenu({ me }: { me: User }) {
  const [open, setOpen] = useState(false);
  const [changing, setChanging] = useState(false);
  const [signIns, setSignIns] = useState(false);
  const [tokens, setTokens] = useState(false);
  const { choice, choose } = useTheme();
  const name = me.name || me.username;
  const initials = name.split(/[\s._-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("");
  return (
    <>
      <Dropdown isOpen={open} onOpenChange={setOpen} popperProps={{ position: "start", direction: "up" }}
        toggle={(ref) => (
          <MenuToggle ref={ref} variant="plain" isExpanded={open} onClick={() => setOpen(!open)} aria-label="Account"
            className="glodrik-user" isFullWidth>
            <span className="glodrik-avatar" aria-hidden="true">{initials}</span>
            <span className="glodrik-user-text">
              <span className="glodrik-user-name">{name}</span>
              <span className="glodrik-user-role">{me.is_admin ? "System admin" : me.username}</span>
            </span>
          </MenuToggle>
        )}>
        <DropdownGroup label="Theme">
          <DropdownList>
            {(["dark", "light", "system"] as ThemeChoice[]).map((c) => (
              <DropdownItem key={c} isSelected={choice === c} onClick={() => choose(c)}>
                {c === "dark" ? "Dark" : c === "light" ? "Light" : "Like the system"}
              </DropdownItem>
            ))}
          </DropdownList>
        </DropdownGroup>
        <Divider component="li" />
        <DropdownList>
          <DropdownItem onClick={() => { setOpen(false); setSignIns(true); }}>Recent sign-ins</DropdownItem>
          <DropdownItem onClick={() => { setOpen(false); setTokens(true); }}>API tokens</DropdownItem>
          {!me.sso && <DropdownItem onClick={() => { setOpen(false); setChanging(true); }}>Change password</DropdownItem>}
          <DropdownItem onClick={() => void signOut()}>Sign out</DropdownItem>
        </DropdownList>
      </Dropdown>
      {changing && <ChangePasswordModal onClose={() => setChanging(false)} />}
      {signIns && <SignInsModal onClose={() => setSignIns(false)} />}
      {tokens && <ApiTokensModal onClose={() => setTokens(false)} />}
    </>
  );
}

/** Organizations are isolated, so the UI shows one at a time; system admins can create more here. */
function OrgSwitcher({ me }: { me: User }) {
  const { orgs, current, select, reload } = useOrg();
  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const navigate = useNavigate();
  if (!current && !me.is_admin) return null;
  return (
    <>
      <Dropdown isOpen={open} onOpenChange={setOpen} popperProps={{ width: "trigger" }}
        toggle={(ref) => (
          <MenuToggle ref={ref} isExpanded={open} onClick={() => setOpen(!open)} aria-label="Organization"
            icon={<BuildingIcon />} isFullWidth className="glodrik-org-toggle">
            {current?.name ?? "No organization"}
          </MenuToggle>
        )}>
        <DropdownList>
          {orgs.map((o) => (
            <DropdownItem key={o.id} isSelected={o.id === current?.id}
              onClick={() => { select(o.id); setOpen(false); navigate("/templates"); }}>{o.name}</DropdownItem>
          ))}
          {me.is_admin && (
            <DropdownItem key="new" onClick={() => { setOpen(false); setCreating(true); }}>New organization…</DropdownItem>
          )}
        </DropdownList>
      </Dropdown>
      {creating && (
        <NewOrganizationModal onClose={() => setCreating(false)}
          onDone={(o) => { reload(); select(o.id); setCreating(false); navigate("/organization"); }} />
      )}
    </>
  );
}

export function App() {
  const token = useToken();
  const { me, error } = useMe(token);
  if (!token) return <Login />;
  if (!me) {
    return (
      <Bullseye>
        {error
          ? <Alert variant="danger" title={error} actionLinks={<Button variant="link" isInline onClick={() => void signOut()}>Sign out</Button>} />
          : <Spinner aria-label="Loading" />}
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

function Shell({ me }: { me: User }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { current, orgs, loaded } = useOrg();
  const mayAudit = me.is_admin || orgs.some((o) => o.access.includes("admin"));

  // Only what exists; the mockups' overview and execution environments come with those features.
  const groups: { title: string; entries: NavEntry[] }[] = [
    { title: "Workspace", entries: [
      { to: "/overview", label: "Overview", icon: <HomeIcon /> },
      { to: "/projects", label: "Projects", icon: <LayerGroupIcon /> },
      { to: "/templates", label: "Templates", icon: <FileAltIcon /> },
      { to: "/jobs", label: "Jobs", icon: <PlayIcon /> },
      { to: "/schedules", label: "Schedules", icon: <OutlinedClockIcon /> },
    ] },
    { title: "Infrastructure", entries: [
      { to: "/inventories", label: "Inventories", icon: <ServerIcon /> },
      { to: "/credentials", label: "Credentials", icon: <KeyIcon /> },
      { to: "/environments", label: "Environments", icon: <CubeIcon /> },
      { to: "/notifications", label: "Notifications", icon: <BellIcon /> },
    ] },
    { title: "Administration", entries: [
      { to: "/organization", label: "Organization", icon: <BuildingIcon />, show: Boolean(current) },
      // Users are global, the infrastructure only for system admins.
      { to: "/users", label: "Users", icon: <UsersIcon />, show: me.is_admin },
      { to: "/topology", label: "Topology", icon: <TopologyIcon />, show: me.is_admin },
      // System admins see everything, organization admins their organizations' entries.
      { to: "/audit", label: "Audit log", icon: <HistoryIcon />, show: mayAudit },
    ] },
  ];

  const brand = (
    <Link to="/" className="glodrik-brand">
      <LogoMark size={30} />
      <span>Glodrik</span>
    </Link>
  );

  // The masthead only holds the menu button and the brand on small screens; on wide ones the sidebar has both.
  const masthead = (
    <Masthead className="glodrik-masthead">
      <MastheadMain>
        <MastheadToggle>
          <PageToggleButton isHamburgerButton aria-label="Navigation" />
        </MastheadToggle>
        <MastheadBrand>{brand}</MastheadBrand>
      </MastheadMain>
    </Masthead>
  );

  const sidebar = (
    <PageSidebar className="glodrik-sidebar">
      <PageSidebarBody className="glodrik-sidebar-top">
        <div className="glodrik-sidebar-brand">{brand}</div>
        <OrgSwitcher me={me} />
      </PageSidebarBody>
      <PageSidebarBody isFilled>
        <Nav aria-label="Main">
          {groups.map((g) => {
            const entries = g.entries.filter((n) => n.show !== false);
            if (!entries.length) return null;
            return (
              <NavGroup key={g.title} title={g.title}>
                {entries.map((n) => (
                  <NavItem key={n.to} isActive={location.pathname.startsWith(n.to)} icon={n.icon}
                    to={n.to} onClick={(e) => { e.preventDefault(); navigate(n.to); }}>
                    {n.label}
                  </NavItem>
                ))}
              </NavGroup>
            );
          })}
        </Nav>
      </PageSidebarBody>
      <PageSidebarBody className="glodrik-sidebar-bottom">
        <UserMenu me={me} />
      </PageSidebarBody>
    </PageSidebar>
  );

  return (
    <Page masthead={masthead} sidebar={sidebar} isManagedSidebar className="glodrik-page">
      <Routes>
        <Route path="/" element={<Navigate to="/overview" replace />} />
        <Route path="/overview" element={<OverviewPage />} />
        <Route path="/templates" element={<TemplatesPage />} />
        <Route path="/templates/new" element={<TemplateFormPage />} />
        <Route path="/templates/:id" element={<TemplatePage />} />
        <Route path="/templates/:id/edit" element={<TemplateFormPage />} />
        <Route path="/jobs" element={<JobsPage />} />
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
        <Route path="/inventories/:inv/sources/new" element={<SourceFormPage />} />
        <Route path="/inventories/:inv/sources/:id/edit" element={<SourceFormPage />} />
        <Route path="/inventories/:inv/hosts/:id" element={<HostPage />} />
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/projects/new" element={<ProjectFormPage />} />
        <Route path="/projects/:id" element={<ProjectPage />} />
        <Route path="/projects/:id/edit" element={<ProjectFormPage />} />
        <Route path="/credentials" element={<CredentialsPage />} />
        <Route path="/environments" element={<EnvironmentsPage />} />
        <Route path="/environments/:id" element={<EnvironmentPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/organization" element={<OrganizationPage />} />
        {me.is_admin && <Route path="/users" element={<UsersPage />} />}
        {me.is_admin && <Route path="/topology" element={<TopologyPage />} />}
        {(mayAudit || !loaded) && <Route path="/audit" element={<AuditLogPage me={me} />} />}
        <Route path="*" element={<Navigate to="/overview" replace />} />
      </Routes>
    </Page>
  );
}
