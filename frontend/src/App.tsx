import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import {
  Alert, Bullseye, Button, Dropdown, DropdownItem, DropdownList,
  Masthead, MastheadBrand, MastheadContent, MastheadMain, MenuToggle, Nav, NavItem, NavList, Page,
  PageSidebar, PageSidebarBody, Spinner, Toolbar, ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { api, getToken, onTokenChange, signOut, type User } from "./api";
import { MeContext } from "./me";
import { OrgProvider, useOrg } from "./org";
import { NewOrganizationModal, OrganizationPage } from "./pages/Organization";
import { ChangePasswordModal, UsersPage } from "./pages/Users";
import { TopologyPage } from "./pages/Topology";
import { DASHBOARDS, dashboardUrl } from "./grafana";
import { Login } from "./pages/Login";
import { TemplatesPage } from "./pages/Templates";
import { JobsPage } from "./pages/Jobs";
import { JobPage } from "./pages/Job";
import { InventoriesPage, InventoryPage } from "./pages/Inventories";
import { HostPage } from "./pages/Host";
import { ProjectPage, ProjectsPage } from "./pages/Projects";
import { CredentialsPage } from "./pages/Credentials";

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

const NAV = [
  { to: "/templates", label: "Templates" },
  { to: "/jobs", label: "Jobs" },
  { to: "/inventories", label: "Inventories" },
  { to: "/projects", label: "Projects" },
  { to: "/credentials", label: "Credentials" },
];

function UserMenu({ me }: { me: User }) {
  const [open, setOpen] = useState(false);
  const [changing, setChanging] = useState(false);
  return (
    <>
      <Dropdown isOpen={open} onOpenChange={setOpen} popperProps={{ position: "right" }}
        toggle={(ref) => (
          <MenuToggle ref={ref} variant="plain" isExpanded={open} onClick={() => setOpen(!open)} aria-label="Account">
            {me.name || me.username}
          </MenuToggle>
        )}>
        <DropdownList>
          <DropdownItem onClick={() => { setOpen(false); setChanging(true); }}>Change password</DropdownItem>
          <DropdownItem onClick={() => void signOut()}>Sign out</DropdownItem>
        </DropdownList>
      </Dropdown>
      {changing && <ChangePasswordModal onClose={() => setChanging(false)} />}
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
      <Dropdown isOpen={open} onOpenChange={setOpen}
        toggle={(ref) => (
          <MenuToggle ref={ref} variant="plainText" isExpanded={open} onClick={() => setOpen(!open)} aria-label="Organization">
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
  const { current } = useOrg();

  const masthead = (
    <Masthead>
      <MastheadMain>
        <MastheadBrand>
          <Link to="/" className="sindri-brand">
            <img src="/sindri.svg" alt="" width={28} height={28} />
            Sindri
          </Link>
        </MastheadBrand>
      </MastheadMain>
      <MastheadContent>
        <Toolbar isFullHeight>
          <ToolbarContent>
            <ToolbarItem align={{ default: "alignEnd" }}>
              <OrgSwitcher me={me} />
            </ToolbarItem>
            <ToolbarItem>
              <UserMenu me={me} />
            </ToolbarItem>
          </ToolbarContent>
        </Toolbar>
      </MastheadContent>
    </Masthead>
  );

  const sidebar = (
    <PageSidebar>
      <PageSidebarBody>
        <Nav aria-label="Main">
          <NavList>
            {NAV.map((n) => (
              <NavItem key={n.to} isActive={location.pathname.startsWith(n.to)}
                to={n.to} onClick={(e) => { e.preventDefault(); navigate(n.to); }}>
                {n.label}
              </NavItem>
            ))}
            {current && (
              <NavItem key="/organization" isActive={location.pathname.startsWith("/organization")}
                to="/organization" onClick={(e) => { e.preventDefault(); navigate("/organization"); }}>
                Organization
              </NavItem>
            )}
            {me.is_admin && (
              // Users are global: system admins manage them.
              <NavItem key="/users" isActive={location.pathname.startsWith("/users")}
                to="/users" onClick={(e) => { e.preventDefault(); navigate("/users"); }}>
                Users
              </NavItem>
            )}
            {me.is_admin && (
              // Infrastructure: system admins only.
              <NavItem key="/topology" isActive={location.pathname.startsWith("/topology")}
                to="/topology" onClick={(e) => { e.preventDefault(); navigate("/topology"); }}>
                Topology
              </NavItem>
            )}
            {current?.grafana_org_id && (
              <NavItem to={dashboardUrl(DASHBOARDS.overview, current.grafana_org_id)} target="_blank" rel="noopener">
                Statistics ↗
              </NavItem>
            )}
          </NavList>
        </Nav>
      </PageSidebarBody>
    </PageSidebar>
  );

  return (
    <Page masthead={masthead} sidebar={sidebar} isManagedSidebar>
      <Routes>
        <Route path="/" element={<Navigate to="/templates" replace />} />
        <Route path="/templates" element={<TemplatesPage />} />
        <Route path="/jobs" element={<JobsPage />} />
        <Route path="/jobs/:id" element={<JobPage />} />
        <Route path="/inventories" element={<InventoriesPage />} />
        <Route path="/inventories/:id" element={<InventoryPage />} />
        <Route path="/inventories/:inv/hosts/:id" element={<HostPage />} />
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/projects/:id" element={<ProjectPage />} />
        <Route path="/credentials" element={<CredentialsPage />} />
        <Route path="/organization" element={<OrganizationPage />} />
        {me.is_admin && <Route path="/users" element={<UsersPage />} />}
        {me.is_admin && <Route path="/topology" element={<TopologyPage />} />}
        <Route path="*" element={<Navigate to="/templates" replace />} />
      </Routes>
    </Page>
  );
}
