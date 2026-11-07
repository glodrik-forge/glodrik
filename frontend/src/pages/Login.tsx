import { useState } from "react";
import { ActionGroup, Alert, Button, Form, FormGroup, LoginPage, TextInput } from "@patternfly/react-core";
import { setToken, startSession } from "../api";

/** Until Sindri has users, sign in with the admin token (SINDRI_ADMIN_TOKEN). */
export function Login() {
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await fetch("/api/me", { headers: { Authorization: `Bearer ${value.trim()}` } });
      if (r.ok) {
        await startSession(value.trim());
        setToken(value.trim());
      }
      else if (r.status === 401) setError("This token isn't valid.");
      else if (r.status === 403) setError("This isn't the admin token.");
      else setError(`The API answered ${r.status}.`);
    } catch {
      setError("The API can't be reached.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <LoginPage loginTitle="Sign in to Sindri" loginSubtitle="There are no user accounts yet. Use the admin token.">
      <Form onSubmit={submit}>
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        <FormGroup label="Admin token" isRequired fieldId="token">
          <TextInput id="token" type="password" value={value} onChange={(_e, v) => setValue(v)} isRequired
            autoComplete="current-password" autoFocus />
        </FormGroup>
        <ActionGroup>
          <Button type="submit" variant="primary" isBlock isLoading={busy} isDisabled={!value.trim() || busy}>
            Sign in
          </Button>
        </ActionGroup>
      </Form>
    </LoginPage>
  );
}
