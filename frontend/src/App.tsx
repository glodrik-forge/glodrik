import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import {
  Button, Masthead, MastheadBrand, MastheadContent, MastheadMain, Nav, NavItem, NavList, Page, PageSidebar,
  PageSidebarBody, Toolbar, ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { getToken, onTokenChange, signOut, startSession } from "./api";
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
  // Renew the session cookie on load; it expires after a while, the token doesn't.
  useEffect(() => { if (token) void startSession(token); }, [token]);
  return token;
}

const NAV = [
  { to: "/templates", label: "Templates" },
  { to: "/jobs", label: "Jobs" },
  { to: "/inventories", label: "Inventories" },
];

export function App() {
  const token = useToken();
  const location = useLocation();
  const navigate = useNavigate();
  if (!token) return <Login />;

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
              <Button variant="plain" onClick={() => void signOut()}>Sign out</Button>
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
            <NavItem to={dashboardUrl(DASHBOARDS.overview)} target="_blank" rel="noopener">Statistics ↗</NavItem>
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
        <Route path="*" element={<Navigate to="/templates" replace />} />
      </Routes>
    </Page>
  );
}
