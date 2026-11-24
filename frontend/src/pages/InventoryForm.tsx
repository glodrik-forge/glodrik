// Creating and editing an inventory: a page of its own, like the project form (AGENTS.md, "Page frame").
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Alert, Button, Form, FormGroup, PageSection, TextArea, TextInput, Title } from "@patternfly/react-core";
import ArrowLeftIcon from "@patternfly/react-icons/dist/esm/icons/arrow-left-icon";
import { api, type Inventory } from "../api";
import { Helper, Section } from "../components/FormCard";
import { OwnerSelect, ownerFields, ownerValue } from "../components/OwnerSelect";
import { useLoad } from "../components/useLoad";
import { useOwners, type Owners } from "../owners";

export function InventoryFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const inventory = useLoad((s) => (id ? api.get<Inventory>(`/inventories/${id}`, s) : Promise.resolve(undefined)), [id]);
  if (id && !inventory.data) {
    return (
      <PageSection>
        {inventory.error ? <Alert variant="danger" isInline title={inventory.error} /> : <span className="glodrik-muted">Loading…</span>}
      </PageSection>
    );
  }
  return <InventoryForm key={inventory.data?.id ?? "new"} inventory={inventory.data} owners={owners} />;
}

function InventoryForm({ inventory, owners }: { inventory?: Inventory; owners: Owners }) {
  const navigate = useNavigate();
  const [owner, setOwner] = useState(inventory ? ownerValue(inventory) : "");
  const [name, setName] = useState(inventory?.name ?? "");
  const [description, setDescription] = useState(inventory?.description ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const valid = !!name.trim() && !!owner;
  const back = inventory ? `/inventories/${inventory.id}` : "/inventories";

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = { name: name.trim(), description: description.trim(), ...ownerFields(owner) };
    setBusy(true);
    setError(null);
    try {
      let saved: Inventory;
      if (inventory) {
        delete body.organization_id;
        saved = await api.patch<Inventory>(`/inventories/${inventory.id}`, body);
      } else {
        saved = await api.post<Inventory>("/inventories", body);
      }
      navigate(`/inventories/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <Link to={back} className="glodrik-back"><ArrowLeftIcon /> {inventory ? inventory.name : "Inventories"}</Link>
        <Title headingLevel="h1">{inventory ? "Edit inventory" : "New inventory"}</Title>
        <p className="glodrik-muted">
          {inventory ? "Change its name, description or owner." : "Hosts and groups for templates to run against."}
        </p>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="inventory-form" onSubmit={save} className="glodrik-form-layout">
          <div className="glodrik-form-main">
            {error && <Alert variant="danger" isInline title={error} />}
            <Section title="General" aside={<>Required fields are marked <span className="glodrik-required">*</span></>}>
              <div className="glodrik-form-grid">
                <FormGroup label="Name" isRequired fieldId="i-name">
                  <TextInput id="i-name" value={name} onChange={(_e, v) => setName(v)} isRequired maxLength={63}
                    autoFocus={!inventory} />
                  <Helper>A recognizable name for the inventory.</Helper>
                </FormGroup>
                <FormGroup label="Owner" isRequired fieldId="i-owner">
                  <OwnerSelect id="i-owner" owners={owners} value={owner} onChange={setOwner} />
                  <Helper>The team (or the whole organization) it belongs to.</Helper>
                </FormGroup>
                <FormGroup label="Description" fieldId="i-description" className="glodrik-form-wide">
                  <TextArea id="i-description" value={description} onChange={(_e, v) => setDescription(v)} maxLength={500}
                    resizeOrientation="vertical" rows={2} placeholder="Which hosts it holds" />
                </FormGroup>
              </div>
            </Section>
          </div>
          <aside className="glodrik-form-side">
            <section className="glodrik-panel glodrik-form-card" aria-label={inventory ? "Hosts and groups" : "After creating"}>
              <Title headingLevel="h2" size="xl">{inventory ? "Hosts and groups" : "After creating"}</Title>
              <p className="glodrik-form-note">
                {inventory
                  ? `It holds ${inventory.host_count} host${inventory.host_count === 1 ? "" : "s"} in ${inventory.group_count} group${inventory.group_count === 1 ? "" : "s"}; they don't change here.`
                  : "Add hosts and groups through the API for now; inventory sources that fill it from a project come next."}
              </p>
            </section>
          </aside>
        </Form>
      </PageSection>
      <div className="glodrik-form-footer">
        <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>Cancel</Button>
        <Button type="submit" form="inventory-form" isLoading={busy} isDisabled={busy || !valid}>
          {inventory ? "Save changes" : "Create inventory"}
        </Button>
      </div>
    </>
  );
}
