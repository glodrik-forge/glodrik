# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stored secrets that don't decrypt (saved with another GLODRIK_SECRET_KEY, or with Sindri's associated data
before the rename): a job says which credential, instead of the worker getting a 500; saving the credential's
secrets again repairs it."""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import update

from glodrik_api import crypto
from glodrik_api import models as m
from glodrik_api import webhooks
from test_resources import KEY, api, setup  # noqa: F401 - fixtures


def spoil(client, model, id, blob) -> None:
    with client.app.state.sessions() as session:
        session.execute(update(model).where(model.id == uuid.UUID(id)).values(secret=blob))
        session.commit()


def test_decrypt_error():
    key, other, id = os.urandom(32), os.urandom(32), uuid.uuid4()
    blob = crypto.encrypt(key, id, {"password": "pw"})
    assert crypto.decrypt(key, id, blob) == {"password": "pw"}
    for k, i, b in ((other, id, blob), (key, uuid.uuid4(), blob), (key, id, b"\x02" + blob[1:])):
        with pytest.raises(crypto.DecryptError):
            crypto.decrypt(k, i, b)
    with pytest.raises(crypto.DecryptError):
        webhooks.decrypt(other, id, webhooks.encrypt(key, id, "s"))


def test_a_credential_saved_with_another_key(api, setup, client, worker):
    deploy = setup["deploy"]
    spoil(
        client,
        m.Credential,
        deploy["id"],
        crypto.encrypt(os.urandom(32), uuid.UUID(deploy["id"]), {"ssh_private_key": KEY}),
    )
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    r = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == (
        f"credential {deploy['name']}: its secrets don't decrypt with this GLODRIK_SECRET_KEY "
        "(saved with another key, or changed): save them again"
    )
    # Changing something else can't keep secrets it can't read; setting them again repairs it.
    api.patch(f"/credentials/{deploy['id']}", {"username": "deploy2"}, expect=409)
    api.patch(f"/credentials/{deploy['id']}", {"ssh_private_key": KEY})
    again = api.post(f"/templates/{setup['template']['id']}/launch", {})
    spec = client.get(f"/api/internal/jobs/{again['id']}/spec", headers=worker)
    assert spec.status_code == 200, spec.text
