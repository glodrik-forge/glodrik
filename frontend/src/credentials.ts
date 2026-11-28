// Credential kinds by what they're used for.
import type { CredentialKind } from "./api";

/** The credential kinds whose variables and files go into a job's environment: an inventory source's
 * credentials, a template's application credentials. */
export const ENVIRONMENT_KINDS: CredentialKind[] = ["netbox", "environment"];
