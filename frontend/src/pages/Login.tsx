import { useState } from "react";
import {
  Alert, Button, Divider, Form, FormGroup, InputGroup, InputGroupItem, TextInput,
} from "@patternfly/react-core";
import ArrowRightIcon from "@patternfly/react-icons/dist/esm/icons/arrow-right-icon";
import EyeIcon from "@patternfly/react-icons/dist/esm/icons/eye-icon";
import EyeSlashIcon from "@patternfly/react-icons/dist/esm/icons/eye-slash-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import { signIn } from "../api";
import { ForgeArt } from "../components/ForgeArt";
import { Logo } from "../components/Logo";
import "./login.css";

const DOCS_URL = "https://github.com/glodrik-forge/glodrik";
const SOURCE_URL = "https://github.com/glodrik-forge/glodrik";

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
    <div className="glodrik-login">
      <section className="glodrik-login-hero" aria-label="Glodrik">
        <Logo />
        <div className="glodrik-login-claim">
          <h1>Great automation.<br />Forged together.</h1>
          <p>One place to run, manage, and scale your automation.</p>
        </div>
        <ForgeArt />
        <p className="glodrik-login-hero-foot">Built in the open. Ready for your infrastructure.</p>
      </section>

      <main className="glodrik-login-panel">
        <div className="glodrik-login-form">
          <div className="glodrik-login-compact-brand"><Logo /></div>
          <h2>Welcome to Glodrik</h2>
          <p className="glodrik-login-subtitle">Sign in to your workspace</p>
          <Form onSubmit={submit}>
            {error && <Alert variant="danger" isInline isPlain title={error} />}
            <FormGroup label="Username" fieldId="username">
              <TextInput id="username" value={username} onChange={(_e, v) => setUsername(v)} isRequired
                autoComplete="username" autoCapitalize="none" spellCheck={false} autoFocus />
            </FormGroup>
            <FormGroup label="Password" fieldId="password">
              <InputGroup className="glodrik-input-unit">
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
            <Button type="submit" variant="primary" size="lg" isBlock icon={<ArrowRightIcon />} iconPosition="end" isLoading={busy} isDisabled={busy}>
              Sign in
            </Button>
          </Form>
          <Divider className="glodrik-login-divider" />
          <p className="glodrik-login-help">Need access? Contact your administrator.</p>
        </div>
        <footer className="glodrik-login-foot">
          <span>Glodrik · Open source automation</span>
          <span className="glodrik-login-links">
            <a href={DOCS_URL} target="_blank" rel="noopener noreferrer">Documentation <ExternalLinkAltIcon /></a>
            <a href={SOURCE_URL} target="_blank" rel="noopener noreferrer">Source code <ExternalLinkAltIcon /></a>
          </span>
        </footer>
      </main>
    </div>
  );
}
