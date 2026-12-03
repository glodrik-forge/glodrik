// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Button,
  Divider,
  Form,
  FormGroup,
  InputGroup,
  InputGroupItem,
  Spinner,
  TextInput,
} from "@patternfly/react-core";
import ArrowRightIcon from "@patternfly/react-icons/dist/esm/icons/arrow-right-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import EyeIcon from "@patternfly/react-icons/dist/esm/icons/eye-icon";
import EyeSlashIcon from "@patternfly/react-icons/dist/esm/icons/eye-slash-icon";
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { exchangeSsoCode, markSignedIn, type SsoInfo, signIn, ssoInfo, ssoLoginUrl } from "../api";
import { ForgeArt } from "../components/ForgeArt";
import { Logo } from "../components/Logo";
import "./login.css";

const DOCS_URL = "https://github.com/glodrik-forge/glodrik";
const SOURCE_URL = "https://github.com/glodrik-forge/glodrik";

/** Where to go once signed in: the page asked for, but never back to the login's own addresses. */
export function afterSignIn(path: string, search = ""): string {
  return path.startsWith("/login") ? "/" : `${path}${search}`;
}

/** Shown while signed out, at any address. Single sign-on comes back to /login/sso?code=…&next=… (the API's
 * one-time code, exchanged here for the session's token) or, if it failed, to /login?sso_error=…. */
export function Login() {
  const location = useLocation();
  const navigate = useNavigate();
  const params = new URLSearchParams(location.search);
  const ssoCode = location.pathname === "/login/sso" ? params.get("code") : null;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(params.get("sso_error"));
  const [busy, setBusy] = useState(false);
  const [sso, setSso] = useState<SsoInfo | null>(null);

  useEffect(() => {
    void ssoInfo().then(setSso);
  }, []);

  useEffect(() => {
    if (!ssoCode) return;
    const next = afterSignIn(new URLSearchParams(location.search).get("next") ?? "/");
    void exchangeSsoCode(ssoCode).then((r) => {
      if ("ok" in r) {
        navigate(next, { replace: true });
        markSignedIn();
      } else {
        setError(r.error);
        navigate("/login", { replace: true });
      }
    });
  }, [ssoCode, location.search, navigate]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const failed = await signIn(username.trim(), password);
    setBusy(false);
    if (failed) {
      setError(failed);
      setPassword("");
    } else if (location.pathname.startsWith("/login")) {
      navigate("/", { replace: true });
    }
  }

  const ssoOn = Boolean(sso?.enabled);

  return (
    <div className="glodrik-login">
      <section className="glodrik-login-hero" aria-label="Glodrik">
        <Logo />
        <div className="glodrik-login-claim">
          <h1>
            Great automation.
            <br />
            Forged together.
          </h1>
          <p>One place to run, manage, and scale your automation.</p>
        </div>
        <ForgeArt />
        <p className="glodrik-login-hero-foot">Built in the open. Ready for your infrastructure.</p>
      </section>

      <main className="glodrik-login-panel">
        <div className="glodrik-login-form">
          <div className="glodrik-login-compact-brand">
            <Logo />
          </div>
          <h2>Welcome to Glodrik</h2>
          <p className="glodrik-login-subtitle">Sign in to your workspace</p>
          {ssoCode && !error ? (
            <div className="glodrik-login-sso-wait">
              <Spinner size="lg" aria-label="Signing in" /> Signing in…
            </div>
          ) : (
            <>
              {error && (
                <Alert
                  variant="danger"
                  isInline
                  isPlain
                  title={error}
                  className="glodrik-login-error"
                />
              )}
              {ssoOn && (
                <>
                  <Button
                    component="a"
                    href={ssoLoginUrl(afterSignIn(location.pathname, location.search))}
                    variant="primary"
                    size="lg"
                    isBlock
                    icon={<ArrowRightIcon />}
                    iconPosition="end"
                    className="glodrik-login-sso"
                  >
                    Sign in with {sso?.name}
                  </Button>
                  <p className="glodrik-login-or">or with a Glodrik account</p>
                </>
              )}
              <Form onSubmit={submit}>
                <FormGroup label="Username" fieldId="username">
                  <TextInput
                    id="username"
                    value={username}
                    onChange={(_e, v) => setUsername(v)}
                    isRequired
                    autoComplete="username"
                    autoCapitalize="none"
                    spellCheck={false}
                    autoFocus
                  />
                </FormGroup>
                <FormGroup label="Password" fieldId="password">
                  <InputGroup className="glodrik-input-unit">
                    <InputGroupItem isFill>
                      <TextInput
                        id="password"
                        type={showPassword ? "text" : "password"}
                        value={password}
                        onChange={(_e, v) => setPassword(v)}
                        isRequired
                        autoComplete="current-password"
                      />
                    </InputGroupItem>
                    <InputGroupItem>
                      <Button
                        variant="control"
                        onClick={() => setShowPassword(!showPassword)}
                        aria-label={showPassword ? "Hide characters" : "Show characters"}
                        aria-pressed={showPassword}
                        icon={showPassword ? <EyeSlashIcon /> : <EyeIcon />}
                      />
                    </InputGroupItem>
                  </InputGroup>
                </FormGroup>
                <Button
                  type="submit"
                  variant={ssoOn ? "secondary" : "primary"}
                  size="lg"
                  isBlock
                  icon={<ArrowRightIcon />}
                  iconPosition="end"
                  isLoading={busy}
                  isDisabled={busy}
                >
                  Sign in
                </Button>
              </Form>
            </>
          )}
          <Divider className="glodrik-login-divider" />
          <p className="glodrik-login-help">Need access? Contact your administrator.</p>
        </div>
        <footer className="glodrik-login-foot">
          <span>Glodrik · Open source automation</span>
          <span className="glodrik-login-links">
            <a href={DOCS_URL} target="_blank" rel="noopener noreferrer">
              Documentation <ExternalLinkAltIcon />
            </a>
            <a href={SOURCE_URL} target="_blank" rel="noopener noreferrer">
              Source code <ExternalLinkAltIcon />
            </a>
          </span>
        </footer>
      </main>
    </div>
  );
}
