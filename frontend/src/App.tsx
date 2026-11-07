import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import {
  Alert, Bullseye, Button, Dropdown, DropdownItem, DropdownList, EmptyState, EmptyStateBody, EmptyStateFooter,
  Masthead, MastheadBrand, MastheadContent, MastheadMain, MenuToggle, Nav, NavItem, NavList, Page, PageSection,
  PageSidebar, PageSidebarBody, Spinner, Toolbar, ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { api, getToken, onTokenChange, signOut, type User } from "./api";
import { MeContext } from "./me";
import { ChangePasswordModal, UsersPage } from "./pages/Users";
import { DASHBOARDS, dashboardUrl } from "./grafana";
import { Login } from "./pages/Login";
import { TemplatesPage } from "./pages/Templates";
import { JobsPage } from "./pages/Jobs";
import { JobPage } from "./pages/Job";
import { InventoriesPage, InventoryPage } from "./pages/Inventories";
import { HostPage } from "./pages/Host";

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

export function App() {
  const token = useToken();
  const { me, error } = useMe(token);
  const location = useLocation();
  const navigate = useNavigate();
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
              <UserMenu me={me} />
            </ToolbarItem>
          </ToolbarContent>
        </Toolbar>
      </MastheadContent>
    </Masthead>
  );

  if (!me.is_admin) {
    // No permissions yet: only admins can use Sindri (see the API's auth.py).
    return (
      <MeContext.Provider value={me}>
        <Page masthead={masthead}>
          <PageSection isFilled>
            <EmptyState titleText="No access yet" headingLevel="h1">
              <EmptyStateBody>
                You're signed in as {me.username}, but only admins can use Sindri until permissions exist.
                Ask an admin for access.
              </EmptyStateBody>
              <EmptyStateFooter><Button variant="link" onClick={() => void signOut()}>Sign out</Button></EmptyStateFooter>
            </EmptyState>
          </PageSection>
        </Page>
      </MeContext.Provider>
    );
  }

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
            <NavItem key="/users" isActive={location.pathname.startsWith("/users")}
              to="/users" onClick={(e) => { e.preventDefault(); navigate("/users"); }}>
              Users
            </NavItem>
            <NavItem to={dashboardUrl(DASHBOARDS.overview)} target="_blank" rel="noopener">Statistics ↗</NavItem>
          </NavList>
        </Nav>
      </PageSidebarBody>
    </PageSidebar>
  );

  return (
    <MeContext.Provider value={me}>
    <Page masthead={masthead} sidebar={sidebar} isManagedSidebar>
      <Routes>
        <Route path="/" element={<Navigate to="/templates" replace />} />
        <Route path="/templates" element={<TemplatesPage />} />
        <Route path="/jobs" element={<JobsPage />} />
        <Route path="/jobs/:id" element={<JobPage />} />
        <Route path="/inventories" element={<InventoriesPage />} />
        <Route path="/inventories/:id" element={<InventoryPage />} />
        <Route path="/inventories/:inv/hosts/:id" element={<HostPage />} />
        <Route path="/users" element={<UsersPage />} />
        <Route path="*" element={<Navigate to="/templates" replace />} />
      </Routes>
    </Page>
    </MeContext.Provider>
  );
}
