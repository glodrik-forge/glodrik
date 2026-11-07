import { useState } from "react";
import { ActionGroup, Alert, Button, Form, FormGroup, LoginPage, TextInput } from "@patternfly/react-core";
import { signIn } from "../api";

export function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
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
    <LoginPage loginTitle="Sign in to Sindri">
      <Form onSubmit={submit}>
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        <FormGroup label="Username" isRequired fieldId="username">
          <TextInput id="username" value={username} onChange={(_e, v) => setUsername(v)} isRequired
            autoComplete="username" autoCapitalize="none" spellCheck={false} autoFocus />
        </FormGroup>
        <FormGroup label="Password" isRequired fieldId="password">
          <TextInput id="password" type="password" value={password} onChange={(_e, v) => setPassword(v)} isRequired
            autoComplete="current-password" />
        </FormGroup>
        <ActionGroup>
          <Button type="submit" variant="primary" isBlock isLoading={busy}
            isDisabled={!username.trim() || !password || busy}>
            Sign in
          </Button>
        </ActionGroup>
      </Form>
    </LoginPage>
  );
}
