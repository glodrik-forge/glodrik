import { useState } from "react";
import {
  Alert, Button, Divider, Form, FormGroup, InputGroup, InputGroupItem, TextInput,
} from "@patternfly/react-core";
import EyeIcon from "@patternfly/react-icons/dist/esm/icons/eye-icon";
import EyeSlashIcon from "@patternfly/react-icons/dist/esm/icons/eye-slash-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import { signIn } from "../api";
import { ForgeArt } from "../components/ForgeArt";
import { Logo, LogoMark } from "../components/Logo";
import "./login.css";

const DOCS_URL = "https://github.com/glodrik-forge/glodrik";
const SOURCE_URL = "https://github.com/glodrik-forge/glodrik";

/** Angular knotwork in the dark panel's corners. */
function Knot({ className }: { className: string }) {
  return (
    <svg className={`sindri-knot ${className}`} viewBox="0 0 200 200" aria-hidden="true">
      <path d="M0 40L60 100 0 160M30 10l90 90-90 90M70 0l100 100L70 200" />
      <path d="M120 40l60 60-60 60M100 100l40-40 40 40-40 40z" />
    </svg>
  );
}

export function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const failed = await signIn(username.trim(), password);
    setBusy(false);
    if (failed) {
      setError(failed);
      setPassword("");
    }
  }

  return (
    <div className="sindri-login">
      <section className="sindri-login-hero" aria-label="Sindri">
        <Knot className="sindri-knot-top" />
        <Knot className="sindri-knot-bottom" />
        <Logo />
        <div className="sindri-login-claim">
          <h1>Great automation.<br />Forged together.</h1>
          <p>One place to run, manage, and scale your automation.</p>
        </div>
        <ForgeArt />
        <p className="sindri-login-hero-foot">Built in the open. Ready for your infrastructure.</p>
      </section>

      <main className="sindri-login-panel">
        <div className="sindri-login-form">
          <div className="sindri-login-compact-brand"><LogoMark size={40} /><span>sindri</span></div>
          <h2>Welcome to Sindri</h2>
          <p className="sindri-login-subtitle">Sign in to your account</p>
          <Form onSubmit={submit}>
            {error && <Alert variant="danger" isInline isPlain title={error} />}
            <FormGroup label="Username" fieldId="username">
              <TextInput id="username" value={username} onChange={(_e, v) => setUsername(v)} isRequired
                autoComplete="username" autoCapitalize="none" spellCheck={false} autoFocus />
            </FormGroup>
            <FormGroup label="Password" fieldId="password">
              <InputGroup>
                <InputGroupItem isFill>
                  <TextInput id="password" type={showPassword ? "text" : "password"} value={password}
                    onChange={(_e, v) => setPassword(v)} isRequired autoComplete="current-password" />
                </InputGroupItem>
                <InputGroupItem>
                  <Button variant="control" onClick={() => setShowPassword(!showPassword)}
                    aria-label={showPassword ? "Hide characters" : "Show characters"} aria-pressed={showPassword}
                    icon={showPassword ? <EyeSlashIcon /> : <EyeIcon />} />
                </InputGroupItem>
              </InputGroup>
            </FormGroup>
            <Button type="submit" variant="primary" size="lg" isBlock isLoading={busy} isDisabled={busy}>
              Sign in
            </Button>
          </Form>
          <Divider className="sindri-login-divider" />
          <p className="sindri-login-help">Need access? Contact your administrator.</p>
        </div>
        <footer className="sindri-login-foot">
          <span>Sindri · Open source automation</span>
          <span className="sindri-login-links">
            <a href={DOCS_URL} target="_blank" rel="noopener noreferrer">Documentation <ExternalLinkAltIcon /></a>
            <a href={SOURCE_URL} target="_blank" rel="noopener noreferrer">Source code <ExternalLinkAltIcon /></a>
          </span>
        </footer>
      </main>
    </div>
  );
}
