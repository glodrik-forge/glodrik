# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library (library.py, docs: design/library.md): namespaces owned by an organization or a team, with their
collections."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from conftest import sign_in
from glodrik_api import models as m
from glodrik_api.library_jobs import configured_store
from test_resources import api, uid  # noqa: F401 - fixtures
from test_users import PASSWORD, db, make_user  # noqa: F401 - fixtures


def name() -> str:
    return f"ns_{uid()}"


def namespace(api, expect=201, **kw):
    return api.post("/namespaces", {"name": name(), **kw}, expect=expect)


def test_namespaces(api, client, admin):
    ns = namespace(
        api, description="Linux team's roles", links=[{"name": "Repository", "url": "https://git.example.com/linux"}]
    )
    assert (ns["team_id"], ns["collection_count"], ns["latest_at"]) == (api.team["id"], 0, None)
    assert ns["links"] == [{"name": "Repository", "url": "https://git.example.com/linux"}]
    assert "edit" in ns["access"]
    assert any(x["id"] == ns["id"] for x in api.get(f"/namespaces?team={api.team['id']}"))
    for bad in ("Acme", "1acme", "a", "ac-me", "_acme", "ac me", "a" * 65):
        r = client.post("/api/namespaces", headers=admin, json={"name": bad, "team_id": api.team["id"]})
        assert r.status_code == 422, bad
    namespace(api, links=[{"name": "x", "url": "ftp://example.com"}], expect=422)
    # Unique per organization, whoever owns it: the organization's Library URL names it.
    r = client.post(
        "/api/namespaces", headers=admin, json={"name": ns["name"], "organization_id": api.team["organization_id"]}
    )
    assert r.status_code == 409 and "already exists" in r.json()["detail"]
    # The name can't change; the rest can, and the organization can take it over.
    api.patch(f"/namespaces/{ns['id']}", {"name": "other"}, expect=422)
    got = api.patch(f"/namespaces/{ns['id']}", {"description": "", "links": [], "team_id": None})
    assert (got["description"], got["links"], got["team_id"]) == ("", [], None)
    api.patch(f"/namespaces/{ns['id']}", {"links": None}, expect=422)
    history = api.get(f"/namespaces/{ns['id']}/history")
    assert [e["action"] for e in history["items"]][-1] == "namespace.created"
    api.delete(f"/namespaces/{ns['id']}")
    api.get(f"/namespaces/{ns['id']}", expect=404)


def test_only_an_empty_namespace_goes(api, db):  # noqa: F811
    ns = namespace(api)
    db.add(m.LibraryCollection(id=uuid.uuid4(), namespace_id=uuid.UUID(ns["id"]), name="tools"))
    db.commit()
    api.delete(f"/namespaces/{ns['id']}", expect=409)
    assert api.get(f"/namespaces/{ns['id']}")["collection_count"] == 1


def test_who_sees_and_publishes(api, client, make_user):  # noqa: F811
    org = api.team["organization_id"]
    other = api.post("/teams", {"organization_id": org, "name": f"other-{uid()}"})
    theirs = namespace(api, team_id=other["id"])
    ours = namespace(api, organization_id=org)  # the organization's: every member sees it
    user = make_user()
    api.post("/grants", {"user_id": user["id"], "role": "viewer", "scope_type": "team", "scope_id": api.team["id"]})
    headers = sign_in(client, user["username"], PASSWORD)
    assert client.get(f"/api/namespaces/{theirs['id']}", headers=headers).status_code == 404
    seen = client.get(f"/api/namespaces/{ours['id']}", headers=headers)
    assert seen.status_code == 200 and "edit" not in seen.json()["access"]
    assert client.patch(f"/api/namespaces/{ours['id']}", json={"description": "x"}, headers=headers).status_code == 403
    listed = [x["id"] for x in client.get(f"/api/namespaces?organization={org}", headers=headers).json()]
    assert ours["id"] in listed and theirs["id"] not in listed
    # Shared with the user's team, the other team's namespace shows; editing it still needs edit there.
    api.post(
        "/grants",
        {"grantee_team_id": api.team["id"], "role": "use", "scope_type": "namespace", "scope_id": theirs["id"]},
    )
    assert client.get(f"/api/namespaces/{theirs['id']}", headers=headers).status_code == 200
    # An editor on the namespace publishes there (edit), without any role on its team.
    api.post("/grants", {"user_id": user["id"], "role": "editor", "scope_type": "namespace", "scope_id": theirs["id"]})
    r = client.patch(f"/api/namespaces/{theirs['id']}", json={"description": "x"}, headers=headers)
    assert r.status_code == 200 and "edit" in r.json()["access"]
    # Creating one needs edit where it goes.
    r = client.post("/api/namespaces", json={"name": name(), "team_id": api.team["id"]}, headers=headers)
    assert r.status_code == 403
    access = api.get(f"/namespaces/{theirs['id']}/history?topic=access")
    assert len(access["items"]) == 2


# --- collections: publishing, importing, installing ---------------------------------------------------------


def tarball(ns: str, name: str, version: str, readme: bytes = b"# Tools\n", deps=None, tamper: bool = False) -> bytes:
    """A collection tarball as ansible-galaxy collection build makes it: MANIFEST.json, FILES.json, the files."""
    files = {"README.md": readme, "plugins/modules/ping.py": b"DOCUMENTATION = ''\n"}
    entries = [{"name": ".", "ftype": "dir", "chksum_type": None, "chksum_sha256": None, "format": 1}]
    for d in ("plugins", "plugins/modules"):
        entries.append({"name": d, "ftype": "dir", "chksum_type": None, "chksum_sha256": None, "format": 1})
    for path, data in files.items():
        entries.append(
            {"name": path, "ftype": "file", "chksum_type": "sha256", "chksum_sha256": sha(data), "format": 1}
        )
    files_json = json.dumps({"files": entries, "format": 1}).encode()
    manifest = {
        "collection_info": {
            "namespace": ns,
            "name": name,
            "version": version,
            "authors": ["Glodrik tests"],
            "readme": "README.md",
            "description": "Tools for tests",
            "tags": ["tools", "linux"],
            "license": ["GPL-3.0-or-later"],
            "dependencies": deps or {},
            "repository": "https://git.example.com/tools",
        },
        "file_manifest_file": {
            "name": "FILES.json",
            "ftype": "file",
            "chksum_type": "sha256",
            "chksum_sha256": sha(files_json),
            "format": 1,
        },
        "format": 1,
    }
    if tamper:
        files["README.md"] = b"changed after the build\n"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path, data in [
            ("MANIFEST.json", json.dumps(manifest).encode()),
            ("FILES.json", files_json),
            *files.items(),
        ]:
            info = tarfile.TarInfo(path)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


IMPORTED = {
    "ok": True,
    "requires_ansible": ">=2.15.0",
    "readme": "# Tools\n",
    "contents": [{"content_type": "module", "name": "ping", "description": "Try the connection"}],
    "docs": {"module": {"ping": {"doc": {"short_description": "Try the connection"}}}},
}


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def test_namespace_avatars(api, client, admin, worker):
    """An editor's icon: images only, by their content, at most 512 KB; served with its type, cached by its
    SHA-256 and sandboxed; on collections and in the Galaxy API's namespaces for another Glodrik."""
    ns = namespace(api)
    url = f"/api/namespaces/{ns['id']}/avatar"
    assert client.get(url, headers=admin).status_code == 404
    assert client.put(url, content=b"<html><script>", headers=admin).status_code == 422
    assert client.put(url, content=PNG + b"\x00" * 512 * 1024, headers=admin).status_code == 413
    svg = b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"><rect/></svg>'
    r = client.put(url, content=svg, headers=admin)
    assert r.status_code == 200 and r.json()["avatar_sha256"] == sha(svg) and r.json()["avatar_source"] == "upload"
    r = client.get(url, headers=admin)
    assert r.headers["content-type"] == "image/svg+xml" and "sandbox" in r.headers["content-security-policy"]
    assert client.get(url, headers={**admin, "If-None-Match": r.headers["etag"]}).status_code == 304
    assert client.put(url, content=PNG, headers=admin).json()["avatar_sha256"] == sha(PNG)
    assert client.get(url, headers=admin).headers["content-type"] == "image/png"
    v = upload(client, admin, ns["id"], tarball(ns["name"], "iconic", "1.0.0"))
    assert api.get(f"/collections/{v['collection_id']}")["namespace_avatar"] == sha(PNG)
    token = token_for(client, admin)
    found = galaxy(client, token, f"v3/namespaces/?name={ns['name']}")["data"]
    assert found[0]["avatar_sha256"] == sha(PNG) and found[0]["avatar_url"].endswith(f"/{ns['name']}/avatar/")
    assert galaxy(client, token, f"v3/namespaces/{ns['name']}/avatar/") == PNG
    changed = [
        e["changes"] for e in api.get(f"/namespaces/{ns['id']}/history")["items"] if e["action"] == "namespace.updated"
    ]
    assert changed[0]["avatar_sha256"]["new"] == sha(PNG) and "avatar" not in changed[0]
    r = client.delete(url, headers=admin)
    assert r.status_code == 200 and r.json()["avatar_sha256"] is None
    assert client.get(url, headers=admin).status_code == 404


def upload(client, headers, ns_id: str, data: bytes, expect=201, **params):
    r = client.post(
        f"/api/namespaces/{ns_id}/upload",
        params=params,
        content=data,
        headers={**headers, "Content-Type": "application/gzip"},
    )
    assert r.status_code == expect, r.text
    return r.json()


def run_import(client, worker, job_id: str, result: dict | None = None, status: str = "successful", error=None):
    """As the worker does: the spec, the tarball, start and finish."""
    spec = client.get(f"/api/internal/jobs/{job_id}/spec", headers=worker)
    assert spec.status_code == 200, spec.text
    artifact = client.get(f"/api/internal/jobs/{job_id}/library-artifact", headers=worker)
    assert artifact.status_code == 200
    assert client.post(f"/api/internal/jobs/{job_id}/start", json={"worker": "w"}, headers=worker).status_code == 200
    r = client.post(
        f"/api/internal/jobs/{job_id}/finish",
        json={"status": status, "rc": 0 if status == "successful" else 2, "library": result, "error": error},
        headers=worker,
    )
    assert r.status_code == 200, r.text
    return spec.json(), artifact.content, r.json()


def token_for(client, headers) -> str:
    r = client.post("/api/me/tokens", json={"name": f"galaxy-{uid()}"}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["token"]


def galaxy(client, token: str, path: str, org="Default", expect=200, scheme="Token"):
    r = client.get(f"/api/library/{org}/{path}", headers={"Authorization": f"{scheme} {token}"})
    assert r.status_code == expect, r.text
    return r.json() if r.headers.get("content-type", "").startswith("application/json") else r.content


def test_upload_import_install(api, client, admin, worker, settings):
    ns = namespace(api)
    data = tarball(ns["name"], "tools", "1.2.0")
    v = upload(client, admin, ns["id"], data)
    assert (v["state"], v["source"], v["published_by"], v["sha256"]) == ("importing", "upload", "admin", sha(data))
    job = api.get(f"/jobs/{v['import_job_id']}")
    assert (job["kind"], job["template_name"]) == ("library_import", f"{ns['name']}.tools 1.2.0")
    token = token_for(client, admin)
    # Not installable while it's imported.
    galaxy(client, token, f"v3/collections/{ns['name']}/tools/", expect=404)
    spec, artifact, _ = run_import(client, worker, v["import_job_id"], IMPORTED)
    assert spec["kind"] == "library_import" and artifact == data
    assert spec["collection"] == {
        "kind": "collection",
        "namespace": ns["name"],
        "name": "tools",
        "version": "1.2.0",
        "sha256": sha(data),
    }

    c = api.get(f"/collections/{v['collection_id']}")
    assert (c["latest_version"], c["description"], c["tags"]) == ("1.2.0", "Tools for tests", ["tools", "linux"])
    assert c["versions"][0]["state"] == "ok" and c["versions"][0]["requires_ansible"] == ">=2.15.0"
    detail = api.get(f"/collection-versions/{v['id']}")
    assert detail["readme"] == "# Tools\n" and detail["contents"][0]["name"] == "ping"
    assert api.get(f"/collection-versions/{v['id']}/docs/module/ping")["doc"]["short_description"]
    assert api.get(f"/namespaces/{ns['id']}")["collection_count"] == 1
    assert any(x["id"] == c["id"] for x in api.get("/collections?q=ping"))  # by a module's name
    assert not any(x["id"] == c["id"] for x in api.get("/collections?q=nothing-like-it"))

    # ansible-galaxy's view, with a personal API token (Token or Bearer), at the URL with or without api/.
    assert galaxy(client, token, "")["available_versions"] == {"v1": "v1/", "v3": "v3/"}
    assert galaxy(client, token, "api/", scheme="Bearer")["available_versions"] == {"v1": "v1/", "v3": "v3/"}
    listed = galaxy(client, token, f"v3/collections/{ns['name']}/tools/versions/")
    assert [x["version"] for x in listed["data"]] == ["1.2.0"] and listed["links"]["next"] is None
    got = galaxy(client, token, f"api/v3/collections/{ns['name']}/tools/versions/1.2.0/")
    assert got["artifact"]["sha256"] == sha(data) and got["metadata"]["dependencies"] == {}
    assert got["href"].startswith("/api/library/Default/api/v3/")
    assert galaxy(client, token, got["download_url"].removeprefix("/api/library/Default/")) == data
    assert galaxy(client, token, f"v3/collections/?namespace={ns['name']}")["meta"]["count"] == 1

    # The same file again changes nothing; other content under the same version is refused.
    again = upload(client, admin, ns["id"], data, expect=200)
    assert again["id"] == v["id"] and again["import_job_id"] == v["import_job_id"]
    other = upload(client, admin, ns["id"], tarball(ns["name"], "tools", "1.2.0", readme=b"other"), expect=409)
    assert "Version already exists" in other["detail"]
    wrong = upload(client, admin, ns["id"], tarball("elsewhere", "tools", "1.0.0"), expect=422)
    assert "Namespace doesn't match" in wrong["detail"]
    upload(client, admin, ns["id"], b"not a tarball", expect=422)

    # Deprecated: ansible-galaxy hears of it; the audit log too.
    assert api.patch(f"/collections/{c['id']}", {"deprecated": True})["deprecated"] is True
    assert galaxy(client, token, f"v3/collections/{ns['name']}/tools/")["deprecated"] is True
    history = api.get(f"/namespaces/{ns['id']}/history")
    actions = [e["action"] for e in history["items"]]
    assert "collection.deprecated" in actions and "collection.published" in actions

    # Another collection depending on it: its Dependencies resolve, and it's listed as depending on this one.
    dep = upload(client, admin, ns["id"], tarball(ns["name"], "app", "0.1.0", deps={f"{ns['name']}.tools": ">=1.0.0"}))
    run_import(client, worker, dep["import_job_id"], IMPORTED)
    detail = api.get(f"/collection-versions/{dep['id']}")
    assert detail["dependencies"] == [
        {"name": f"{ns['name']}.tools", "version": ">=1.0.0", "collection_id": c["id"], "satisfied": True}
    ]
    assert api.get(f"/collections/{c['id']}/dependents") == [
        {"collection_id": dep["collection_id"], "name": f"{ns['name']}.app", "version": "0.1.0", "requires": ">=1.0.0"}
    ]
    api.delete(f"/collection-versions/{dep['id']}")

    # Deleting the last version deletes its file, not the collection: ansible-galaxy doesn't find it any more,
    # and the namespace still holds it.
    api.delete(f"/collection-versions/{v['id']}")
    assert not configured_store(settings).exists(v["sha256"])
    left = api.get(f"/collections/{c['id']}")
    assert (left["versions"], left["latest_version"], left["version_count"]) == ([], None, 0)
    galaxy(client, token, f"v3/collections/{ns['name']}/tools/", expect=404)
    api.delete(f"/namespaces/{ns['id']}", expect=409)

    # Deleting a collection deletes it with its versions and their files; not while one is being imported.
    again = upload(client, admin, ns["id"], tarball(ns["name"], "tools", "1.0.0"))
    assert again["collection_id"] == c["id"]
    api.delete(f"/collections/{c['id']}", expect=409)
    run_import(client, worker, again["import_job_id"], IMPORTED)
    api.delete(f"/collections/{c['id']}")
    api.get(f"/collections/{c['id']}", expect=404)
    assert not configured_store(settings).exists(again["sha256"])
    assert api.get(f"/namespaces/{ns['id']}/history")["items"][0]["action"] == "collection.deleted"
    api.delete(f"/collections/{dep['collection_id']}")
    api.delete(f"/namespaces/{ns['id']}")


def test_publish_with_ansible_galaxy_form(api, client, admin, worker):
    """ansible-galaxy collection publish: a multipart form, then the import task until it's done."""
    ns = namespace(api)
    token = token_for(client, admin)
    data = tarball(ns["name"], "broken", "0.1.0", tamper=True)
    boundary = "glodrik-test-boundary"
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="sha256"\r\n\r\n{sha(data)}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="x.tar.gz"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
        + data
        + f"\r\n--{boundary}--\r\n".encode()
    )
    r = client.post(
        "/api/library/Default/api/v3/artifacts/collections/",
        content=body,
        headers={"Authorization": f"Token {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    assert r.status_code == 202, r.text
    task = r.json()["task"]
    assert galaxy(client, token, task.removeprefix("/api/library/Default/"))["state"] == "waiting"
    job_id = task.rstrip("/").rsplit("/", 1)[1]
    run_import(
        client,
        worker,
        job_id,
        {"ok": False, "error": "Manifest doesn't match the files: README.md was changed"},
        status="failed",
    )
    done = galaxy(client, token, task.removeprefix("/api/library/Default/"))
    assert done["state"] == "failed" and done["finished_at"]
    assert "README.md was changed" in done["error"]["description"]
    job = api.get(f"/jobs/{job_id}")
    assert job["status"] == "failed" and "README.md was changed" in job["error"]
    # As ansible-galaxy sends it: the file first, its Content-Type before the disposition, the sha256 after.
    good = tarball(ns["name"], "good", "0.1.0")
    boundary = "----AnsibleFormBoundary0123"
    form = (
        (
            f"--{boundary}\r\nContent-Type: application/octet-stream\r\n"
            f'Content-Disposition: form-data; name="file"; filename="good.tar.gz"\r\n\r\n'
        ).encode()
        + good
        + (
            f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="sha256"\r\n\r\n{sha(good)}\r\n'
            f"--{boundary}--\r\n"
        ).encode()
    )
    r = client.post(
        "/api/library/Default/api/v3/artifacts/collections/",
        content=form,
        headers={"Authorization": f"Token {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    assert r.status_code == 202, r.text  # the sha256 matched: the file was cut out byte for byte
    # Without the file, or empty: refused.
    for empty in (f"--{boundary}--\r\n".encode(), b""):
        r = client.post(
            "/api/library/Default/api/v3/artifacts/collections/",
            content=empty,
            headers={"Authorization": f"Token {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        assert r.status_code == 400, r.text
    boundary = "glodrik-test-boundary"
    # A file that doesn't match the sha256 it came with is refused.
    bad = body.replace(sha(data).encode(), b"0" * 64)
    r = client.post(
        "/api/library/Default/v3/artifacts/collections/",
        content=bad,
        headers={"Authorization": f"Token {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    assert r.status_code == 400 and r.json()["errors"][0]["status"] == "400"


def test_galaxy_tokens(api, client, admin, make_user, settings, db):  # noqa: F811
    from glodrik_api import jobspec
    from glodrik_api.galaxy import library_token

    org = api.team["organization_id"]
    other = api.post("/teams", {"organization_id": org, "name": f"other-{uid()}"})
    ours, theirs = namespace(api), namespace(api, team_id=other["id"])
    for ns in (ours, theirs):
        v = upload(client, admin, ns["id"], tarball(ns["name"], "tools", "1.0.0"))
    # Without a token, with a wrong one: 401 in Galaxy's format.
    r = client.get("/api/library/Default/")
    assert r.status_code == 401 and r.json()["errors"][0]["code"] == "not_authenticated"
    galaxy(client, "nope", "", expect=401)
    # A user who sees nothing in the organization: no such Library.
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    galaxy(client, token_for(client, headers), "", expect=404)
    # A job's token sees what its team may use, while the job runs.
    job = db.get(m.Job, uuid.UUID(v["import_job_id"]))  # the import of "theirs": the other team's job
    token = library_token(settings.secret_key, job.id)
    galaxy(client, token, f"v3/collections/?namespace={theirs['name']}")
    team_job = m.Job(
        id=uuid.uuid4(),
        kind="project_sync",
        template_name="x",
        organization_id=uuid.UUID(org),
        team_id=uuid.UUID(api.team["id"]),
        status="running",
    )
    db.add(team_job)
    db.commit()
    token = library_token(settings.secret_key, team_job.id)
    assert galaxy(client, token, f"v3/collections/?namespace={theirs['name']}")["meta"]["count"] == 0
    galaxy(client, token, f"v3/collections/{theirs['name']}/tools/", expect=404)
    galaxy(client, token, "", org=str(uuid.uuid4()), expect=404)
    team_job.status = "successful"
    db.commit()
    galaxy(client, token, "", expect=401)
    # The organization's Galaxy servers start with its Library, with the job's token.
    servers = jobspec.galaxy_servers(db, team_job, settings.secret_key, set(), "https://glodrik.example.com")
    assert servers[0] == {
        "url": "https://glodrik.example.com/api/library/Default/",
        "auth_url": None,
        "token": token,
    }
    assert jobspec.galaxy_servers(db, team_job, settings.secret_key, set(), None) == []
    db.delete(team_job)
    db.commit()


def test_galaxy_server_list(api, client, admin):
    """The Library is an entry of the organization's Galaxy servers: first in a new organization, movable."""
    org = api.post("/organizations", {"name": f"Org {uid()}"})
    assert org["galaxy_credential_ids"] == ["library"]
    assert api.patch(f"/organizations/{org['id']}", {"galaxy_credential_ids": []})["galaxy_credential_ids"] == []
    assert api.patch(f"/organizations/{org['id']}", {"galaxy_credential_ids": ["library"]})["galaxy_credential_ids"]
    api.patch(f"/organizations/{org['id']}", {"galaxy_credential_ids": ["library", "library"]}, expect=422)
    api.delete(f"/organizations/{org['id']}")


# --- remote sources --------------------------------------------------------------------------------------------


def test_remote_sources(api, client, admin, worker, settings):
    galaxy_cred = api.post(
        "/credentials", {"name": f"hub-{uid()}", "kind": "galaxy", "url": "https://hub.example.com/", "password": "t0k"}
    )
    ssh = api.post("/credentials", {"name": f"ssh-{uid()}", "username": "x", "password": "y"})
    body = {
        "name": f"Galaxy {uid()}",
        "credential_id": galaxy_cred["id"],
        "collections": [{"name": "community.general", "version": ">=8.0,<10"}, {"name": "acme"}],
        "latest_count": 3,
        "ansible_version": "2.16",
    }
    for bad in ({"collections": [{"name": "Not Valid"}]}, {"version_regex": "("}, {"url": "ftp://x"}):
        api.post("/remote-sources", {**body, **bad}, expect=422)
    api.post("/remote-sources", {**body, "credential_id": ssh["id"]}, expect=422)
    # With a credential, its server: the token goes nowhere else.
    api.post("/remote-sources", {**body, "url": "https://elsewhere.example.com/"}, expect=422)
    api.post("/remote-sources", {**body, "credential_id": None}, expect=422)  # neither a URL nor a credential
    src = api.post("/remote-sources", body)
    assert (src["team_id"], src["dependencies"], src["prereleases"]) == (api.team["id"], True, False)
    assert (src["url"], src["server_url"]) == ("", "https://hub.example.com/")
    assert api.patch(f"/remote-sources/{src['id']}", {"prereleases": True})["prereleases"] is True
    api.patch(f"/remote-sources/{src['id']}", {"url": "https://elsewhere.example.com/"}, expect=422)
    api.patch(f"/remote-sources/{src['id']}", {"credential_id": None}, expect=422)
    anonymous = api.patch(f"/remote-sources/{src['id']}", {"credential_id": None, "url": "https://galaxy.example.com/"})
    assert (anonymous["url"], anonymous["server_url"]) == ("https://galaxy.example.com/", "https://galaxy.example.com/")
    api.patch(f"/remote-sources/{src['id']}", {"credential_id": galaxy_cred["id"]}, expect=422)
    src = api.patch(f"/remote-sources/{src['id']}", {"credential_id": galaxy_cred["id"], "url": ""})
    assert src["server_url"] == "https://hub.example.com/"

    # A published namespace of the same name refuses synced content.
    published = namespace(api, name="acme_published_" + uid().replace("-", "_")[:8])
    job = api.post(f"/remote-sources/{src['id']}/sync", {})
    assert job["kind"] == "library_sync" and api.get(f"/remote-sources/{src['id']}")["sync_status"] == "pending"
    api.post(f"/remote-sources/{src['id']}/sync", {}, expect=409)
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["source"]["token"] == "t0k" and spec["source"]["latest_count"] == 3
    assert spec["source"]["url"] == "https://hub.example.com/"
    assert spec["source"]["collections"][0] == {"name": "community.general", "version": ">=8.0,<10"}
    assert client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker).status_code == 200
    data = tarball("community", "general", "9.0.0")
    r = client.put(f"/api/internal/jobs/{job['id']}/library-artifacts/{sha(data)}", content=data, headers=worker)
    assert r.status_code == 204, r.text
    r = client.put(f"/api/internal/jobs/{job['id']}/library-artifacts/{'0' * 64}", content=data, headers=worker)
    assert r.status_code == 422
    other = tarball(published["name"], "x", "1.0.0")
    client.put(f"/api/internal/jobs/{job['id']}/library-artifacts/{sha(other)}", content=other, headers=worker)
    result = {
        "versions": [
            {
                "name": "community.general",
                "version": "9.0.0",
                "sha256": sha(data),
                "size": len(data),
                "manifest": {"description": "General", "dependencies": {}},
                "import": IMPORTED,
            },
            {
                "name": f"{published['name']}.x",
                "version": "1.0.0",
                "sha256": sha(other),
                "size": len(other),
                "manifest": {},
                "import": IMPORTED,
            },
            {"name": "community.missing", "version": "1.0.0", "sha256": "1" * 64, "size": 1, "import": IMPORTED},
        ],
        "warnings": [],
    }
    # The worker reports each version as it goes: filed while the sync runs; the rest comes with the end.
    reported, result["versions"] = result["versions"][:2], result["versions"][2:]
    for v in reported:
        r = client.post(f"/api/internal/jobs/{job['id']}/library-versions", json={"versions": [v]}, headers=worker)
        assert r.status_code == 204, r.text
    running = api.get(f"/jobs/{job['id']}")
    assert running["status"] == "running" and running["library_result"]["imported"] == 1
    assert running["library_result"]["collections"] == ["community.general"] and len(running["warnings"]) == 1
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        json={"status": "successful", "rc": 0, "library": result},
        headers=worker,
    )
    assert r.status_code == 200, r.text
    r = client.post(f"/api/internal/jobs/{job['id']}/library-versions", json={"versions": []}, headers=worker)
    assert r.status_code == 409  # not running any more
    done = api.get(f"/jobs/{job['id']}")
    assert done["status"] == "successful" and len(done["warnings"]) == 2
    assert (done["library_result"]["imported"], done["library_result"]["refused"]) == (1, 2)
    src = api.get(f"/remote-sources/{src['id']}")
    assert src["sync_status"] == "successful" and src["synced_at"]
    community = next(n for n in api.get("/namespaces") if n["name"] == "community")
    assert community["synced"] is True and community["team_id"] == api.team["id"]
    general = next(c for c in api.get(f"/collections?namespace={community['id']}") if c["name"] == "general")
    v = api.get(f"/collections/{general['id']}")["versions"][0]
    assert (v["source"], v["state"], v["remote_source_name"]) == ("sync", "ok", src["name"])
    actions = [e["action"] for e in api.get(f"/remote-sources/{src['id']}/history")["items"]]
    assert "remote_source.synced" in actions and "remote_source.created" in actions
    assert api.get(f"/collections/{general['id']}/history")["items"][0]["action"] == "collection.published"
    # Nothing can be published into a namespace that syncs fill.
    r = upload(client, admin, community["id"], tarball("community", "general", "9.0.1"), expect=409)
    assert "filled by syncs" in r["detail"]
    # A second sync knows what's there and what this source brought.
    job = api.post(f"/remote-sources/{src['id']}/sync", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert "9.0.0" in spec["have"]["community.general"]
    assert spec["synced"] == {"community.general": {"9.0.0": ">=2.15.0"}} and spec["synced_roles"] == {}
    assert "community" in spec["avatars"] and published["name"] not in spec["avatars"]
    # What it names as no longer picked goes, if this source brought it; a failed sync removes nothing.
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    gone = {
        "versions": [],
        "remove": [
            {"kind": "collection", "name": "community.general", "version": "9.0.0"},
            {"kind": "collection", "name": f"{published['name']}.xx", "version": "1.0.0"},
        ],
        "warnings": [],
    }
    mine = upload(client, admin, published["id"], tarball(published["name"], "xx", "1.0.0"))
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish", json={"status": "failed", "rc": 2, "library": gone}, headers=worker
    )
    assert r.status_code == 200 and api.get(f"/collections/{general['id']}")["versions"]
    assert configured_store(settings).exists(sha(data))
    job = api.post(f"/remote-sources/{src['id']}/sync", {})
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    # The namespace's icon comes with it, unless one was uploaded.
    icon = PNG + b"synced"
    client.put(f"/api/internal/jobs/{job['id']}/library-artifacts/{sha(icon)}", content=icon, headers=worker)
    gone["avatars"] = [{"namespace": "community", "sha256": sha(icon), "size": len(icon)}]
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        json={"status": "successful", "rc": 0, "library": gone},
        headers=worker,
    )
    assert r.status_code == 200, r.text
    assert api.get(f"/jobs/{job['id']}")["library_result"]["removed"] == 1
    ns = api.get(f"/namespaces/{community['id']}")
    assert (ns["avatar_sha256"], ns["avatar_source"]) == (sha(icon), "sync")
    assert client.get(f"/api/namespaces/{community['id']}/avatar", headers=admin).content == icon
    assert not configured_store(settings).exists(sha(icon))
    mine_icon = PNG + b"mine"
    client.put(f"/api/namespaces/{community['id']}/avatar", content=mine_icon, headers=admin)
    job = api.post(f"/remote-sources/{src['id']}/sync", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert "community" not in spec["avatars"]
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    client.put(f"/api/internal/jobs/{job['id']}/library-artifacts/{sha(icon)}", content=icon, headers=worker)
    body = {"versions": [], "avatars": [{"namespace": "community", "sha256": sha(icon)}], "warnings": []}
    client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        json={"status": "successful", "rc": 0, "library": body},
        headers=worker,
    )
    assert api.get(f"/namespaces/{community['id']}")["avatar_sha256"] == sha(mine_icon)
    client.delete(f"/api/namespaces/{community['id']}/avatar", headers=admin)
    api.get(f"/collections/{general['id']}", expect=404)  # its last version went
    assert not configured_store(settings).exists(sha(data))
    assert api.get(f"/collections/{mine['collection_id']}")["versions"]
    deleted = api.get(f"/namespaces/{community['id']}/history")["items"]
    assert any(e["action"] == "collection.version_deleted" and e["changes"].get("how") == "sync" for e in deleted)
    api.delete(f"/remote-sources/{src['id']}")


# --- roles ---------------------------------------------------------------------------------------------------


def role_tarball(
    top: str = "nginx-1.0.0", meta: bytes = b"galaxy_info:\n  description: Web\n", cache: bool = False
) -> bytes:
    """A role as git archive and GitHub make it: everything in one top directory; with cache, ansible's .ansible
    directory, as a role's directory has it after ansible-lint, with its link to an absolute path."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path, data in (("meta/main.yml", meta), ("tasks/main.yml", b"- debug: msg=hi\n"), ("README.md", b"# R\n")):
            info = tarfile.TarInfo(f"{top}/{path}" if top else path)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        if cache:
            for path in (".ansible", ".ansible/roles"):
                info = tarfile.TarInfo(f"{top}/{path}")
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            info = tarfile.TarInfo(f"{top}/.ansible/roles/acme.nginx")
            info.type, info.linkname = tarfile.SYMTYPE, "/home/someone/nginx"
            tar.addfile(info)
    return buf.getvalue()


ROLE_IMPORTED = {
    "ok": True,
    "manifest": {"description": "Web server", "galaxy_tags": ["web"], "min_ansible_version": "2.15"},
    "dependencies": {"acme.common": "*"},
    "requires_ansible": ">=2.15",
    "readme": "# Nginx\n",
    "contents": [{"content_type": "role", "name": "nginx", "description": "Web server"}],
    "docs": {"role": {"nginx": {"argument_specs": {"main": {"short_description": "Install"}}}}},
}


def upload_role(client, headers, ns_id: str, data: bytes, name="nginx", version="1.0.0", expect=201):
    r = client.post(
        f"/api/namespaces/{ns_id}/roles",
        params={"name": name, "version": version},
        content=data,
        headers={**headers, "Content-Type": "application/gzip"},
    )
    assert r.status_code == expect, r.text
    return r.json()


def test_roles_upload_import_install(api, client, admin, worker, settings):
    ns = namespace(api)
    data = role_tarball()
    for bad, params in (
        (data, {"name": "bad name"}),
        (data, {"version": "-1"}),
        (tarball(ns["name"], "tools", "1.0.0"), {}),  # a collection isn't a role
    ):
        upload_role(client, admin, ns["id"], bad, **params, expect=422)
    v = upload_role(client, admin, ns["id"], data)
    assert (v["state"], v["source"]) == ("importing", "upload")
    # A collection of the same name is another thing.
    coll = upload(client, admin, ns["id"], tarball(ns["name"], "nginx", "1.0.0"))
    assert coll["collection_id"] != v["collection_id"]
    spec, artifact, _ = run_import(client, worker, v["import_job_id"], ROLE_IMPORTED)
    assert artifact == data
    assert spec["collection"] == {
        "kind": "role",
        "namespace": ns["name"],
        "name": "nginx",
        "version": "1.0.0",
        "sha256": sha(data),
    }
    role = api.get(f"/collections/{v['collection_id']}")
    assert (role["kind"], role["latest_version"], role["description"], role["tags"]) == (
        "role",
        "1.0.0",
        "Web server",
        ["web"],
    )
    detail = api.get(f"/collection-versions/{v['id']}")
    assert detail["manifest"]["min_ansible_version"] == "2.15" and detail["requires_ansible"] == ">=2.15"
    assert detail["dependencies"] == [
        {"name": "acme.common", "version": "*", "collection_id": None, "satisfied": False}
    ]
    assert [x["name"] for x in api.get(f"/collections?kind=role&namespace={ns['id']}")] == ["nginx"]
    assert [x["kind"] for x in api.get(f"/collections?namespace={ns['id']}")] == ["collection"]
    assert next(n for n in api.get("/namespaces") if n["id"] == ns["id"])["role_count"] == 1
    assert api.get(f"/collections/{v['collection_id']}/history")["items"][0]["action"] == "role.published"
    hits = api.get(f"/search?q={ns['name']}")
    assert any(g["kind"] == "role" for g in hits["groups"])

    # A newer tag, as ansible-galaxy orders them.
    v2 = upload_role(client, admin, ns["id"], role_tarball("nginx-1.10.0"), version="v1.10.0")
    run_import(client, worker, v2["import_job_id"], ROLE_IMPORTED)
    assert api.get(f"/collections/{v['collection_id']}")["latest_version"] == "v1.10.0"
    upload_role(client, admin, ns["id"], data, expect=200)  # the same file again
    upload_role(client, admin, ns["id"], role_tarball(top=""), expect=409)  # other content, same version

    # ansible-galaxy role install: the role by namespace and name, its versions, the download without a token.
    token = token_for(client, admin)
    found = galaxy(client, token, f"api/v1/roles/?owner__username={ns['name']}&name=nginx")
    assert found["count"] == 1 and found["results"][0]["id"] == v["collection_id"]
    assert found["results"][0]["summary_fields"]["dependencies"] == ["acme.common"]
    assert "github_user" not in found["results"][0]
    assert galaxy(client, token, f"v1/roles/?owner__username={ns['name']}&name=tools")["count"] == 0
    versions = galaxy(client, token, f"v1/roles/{v['collection_id']}/versions/?page_size=50")
    assert [x["name"] for x in versions["results"]] == ["v1.10.0", "1.0.0"] and versions["next_link"] is None
    url = versions["results"][1]["download_url"]
    assert url.startswith("http") and url.endswith(f"/{ns['name']}.nginx-1.0.0.tar.gz")
    path = "/" + url.split("/", 3)[3]
    r = client.get(path)
    assert r.status_code == 200 and r.content == data
    signed = path.split("/")[-2]
    vid, expires, mac = signed.split(".")
    for wrong in (f"{vid}.{expires}.{'0' * 64}", f"{vid}.{int(expires) + 1}.{mac}", f"{vid}.1.{mac}"):
        assert client.get(path.replace(signed, wrong)).status_code == 404
    galaxy(client, token, f"v1/roles/{coll['collection_id']}/", expect=404)  # a collection isn't a role
    assert galaxy(client, token, f"v1/roles/{v['collection_id']}/")["name"] == "nginx"
    # v3 doesn't list roles (and the collection nginx isn't imported).
    assert galaxy(client, token, f"v3/collections/?namespace={ns['name']}")["meta"]["count"] == 0
    galaxy(client, token, f"v3/collections/{ns['name']}/nginx/", expect=404)
    # A user who doesn't see the namespace doesn't find the role.
    galaxy(client, "nope", f"v1/roles/{v['collection_id']}/", expect=401)

    # ansible's local cache (.ansible) is left out: what's stored and served is the role without it, the same
    # each time.
    cached = role_tarball("nginx-2.0.0", cache=True)
    v3 = upload_role(client, admin, ns["id"], cached, version="2.0.0")
    assert v3["sha256"] != sha(cached)
    assert upload_role(client, admin, ns["id"], cached, version="2.0.0", expect=200)["id"] == v3["id"]
    _, stored, _ = run_import(client, worker, v3["import_job_id"], ROLE_IMPORTED)
    assert (v3["size"], v3["sha256"]) == (len(stored), sha(stored))
    with tarfile.open(fileobj=io.BytesIO(stored)) as tar:
        assert tar.getnames() == ["nginx-2.0.0/meta/main.yml", "nginx-2.0.0/tasks/main.yml", "nginx-2.0.0/README.md"]

    api.delete(f"/collection-versions/{v3['id']}")
    api.delete(f"/collection-versions/{v2['id']}")
    api.delete(f"/collection-versions/{v['id']}")
    assert [x["version_count"] for x in api.get(f"/collections?kind=role&namespace={ns['id']}")] == [0]
    api.delete(f"/collections/{v['collection_id']}")
    run_import(client, worker, coll["import_job_id"], IMPORTED)
    api.delete(f"/collections/{coll['collection_id']}")
    assert api.get(f"/collections?kind=role&namespace={ns['id']}") == []


def test_remote_sources_sync_activity(api, client):
    """The remote sources list's sync activity, as the projects list's, and when each source's latest sync started."""
    src = api.post(
        "/remote-sources",
        {"name": f"Galaxy {uid()}", "url": "https://galaxy.example.com/", "collections": [{"name": "acme"}]},
    )
    job = api.post(f"/remote-sources/{src['id']}/sync", {})
    with client.app.state.sessions() as s:
        s.get(m.Job, uuid.UUID(job["id"])).status = "failed"
        s.commit()
    org = src["organization_id"]
    listed = next(x for x in api.get(f"/remote-sources?organization={org}") if x["id"] == src["id"])
    assert listed["sync_started_at"] is not None

    now = datetime.now(UTC)
    period = {"start": (now - timedelta(days=1)).isoformat(), "end": (now + timedelta(minutes=1)).isoformat()}
    days = api.get(f"/remote-sources/sync-activity?{urlencode({**period, 'organization': org})}")
    assert sum(d["failed"] for d in days) >= 1 and all(d["object_id"] is None for d in days)
    rows = api.get(f"/remote-sources/sync-activity?{urlencode({**period, 'organization': org, 'by_source': 'true'})}")
    assert [(r["runs"], r["failed"]) for r in rows if r["object_id"] == src["id"]] == [(1, 1)]
    assert api.get(f"/remote-sources/sync-activity?{urlencode({**period, 'organization': str(uuid.uuid4())})}") == []
    api.get(f"/remote-sources/sync-activity?{urlencode({**period, 'tz': 'Nowhere/Else'})}", expect=422)


def test_remote_source_roles(api, client, admin, worker):
    body = {"name": f"Roles {uid()}", "url": "https://galaxy.example.com/", "roles": [{"name": "geerlingguy.docker"}]}
    for bad in ({"roles": [{"name": "a.b.c"}]}, {"roles": [{"name": "ok.role", "version": ">=1.0"}]}):
        api.post("/remote-sources", {**body, **bad}, expect=422)
    src = api.post(
        "/remote-sources",
        {**body, "roles": [{"name": "geerlingguy.docker", "version": "7.4.1"}, {"name": "linux-system-roles"}]},
    )
    assert src["roles"][1] == {"name": "linux-system-roles", "version": None, "path": None}
    assert src["collections"] == []
    job = api.post(f"/remote-sources/{src['id']}/sync", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["source"]["roles"][0] == {"name": "geerlingguy.docker", "version": "7.4.1"}
    assert "geerlingguy.docker" not in spec["have_roles"]
    assert client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker).status_code == 200
    data = role_tarball("ansible-role-docker-7.4.1")
    assert (
        client.put(
            f"/api/internal/jobs/{job['id']}/library-artifacts/{sha(data)}", content=data, headers=worker
        ).status_code
        == 204
    )
    result = {
        "versions": [
            {
                "kind": "role",
                "name": "geerlingguy.docker",
                "version": "7.4.1",
                "sha256": sha(data),
                "size": len(data),
                "manifest": {"description": "Docker"},
                "import": {**ROLE_IMPORTED, "contents": [], "docs": {}},
            }
        ],
        "warnings": [],
    }
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        json={"status": "successful", "rc": 0, "library": result},
        headers=worker,
    )
    assert r.status_code == 200, r.text
    done = api.get(f"/jobs/{job['id']}")
    assert done["status"] == "successful" and done["library_result"]["roles"] == ["geerlingguy.docker"]
    ns = next(n for n in api.get("/namespaces") if n["name"] == "geerlingguy")
    assert ns["synced"] is True and ns["role_count"] == 1
    role = api.get(f"/collections?kind=role&namespace={ns['id']}")[0]
    assert (role["name"], role["latest_version"]) == ("docker", "7.4.1")
    job = api.post(f"/remote-sources/{src['id']}/sync", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["have_roles"]["geerlingguy.docker"] == ["7.4.1"] and "geerlingguy.docker" not in spec["have"]
    api.post(f"/jobs/{job['id']}/cancel", {}, expect=200)
    v = api.get(f"/collections/{role['id']}")["versions"][0]
    api.delete(f"/collection-versions/{v['id']}")
    api.delete(f"/remote-sources/{src['id']}")


def test_git_sources(api, client, worker, db):  # noqa: F811
    """A git repository's roles, its tags or a branch's commits the versions: with its own URL and credential, or
    a project's. The roles go in namespaces that take publications, as uploads would. What a sync found at each
    version is kept for the next, until the repository or the roles change."""
    scm = api.post("/credentials", {"name": f"git-{uid()}", "kind": "scm", "username": "bot", "password": "t0ken"})
    hub = api.post(
        "/credentials", {"name": f"hub-{uid()}", "kind": "galaxy", "url": "https://hub.example.com/", "password": "t"}
    )
    role = [{"name": f"{name()}.firewall", "version": None}]
    body = {"name": f"Firewall {uid()}", "kind": "git", "url": "git@git.example.com:infra/firewall.git", "roles": role}
    for bad in (
        {"url": ""},  # neither a URL nor a project
        {"url": "ftp://git.example.com/x"},
        {"roles": []},
        {"roles": [{"name": role[0]["name"], "version": "v1.0"}]},  # the tag is the source's
        {"roles": [{"name": role[0]["name"], "path": "../x"}]},
        {"collections": [{"name": "community.general", "version": None}]},
        {"credential_id": hub["id"]},  # a Galaxy credential
        {"kind": "svn"},
        {"git_mode": "head"},
        {"git_branch": "main"},  # branch: only for git_mode branch
        {"git_mode": "branch", "git_tag": "v1.0"},
        {"git_mode": "branch", "version_regex": "^v"},
        {"git_mode": "branch", "git_branch": "-x"},
    ):
        api.post("/remote-sources", {**body, **bad}, expect=422)
    for bad in (
        {"roles": role, "credential_id": scm["id"]},
        {"git_tag": "v1.0"},
        {"roles": [{**role[0], "path": "x"}]},
    ):
        api.post("/remote-sources", {**body, "kind": "galaxy", "url": "https://galaxy.example.com/", **bad}, expect=422)
    own = api.post(
        "/remote-sources",
        {**body, "credential_id": scm["id"], "version_regex": r"^v\d", "roles": [*role, {"name": f"{name()}"}]},
    )
    assert (own["kind"], own["project_id"], own["dependencies"], own["git_mode"]) == ("git", None, True, "tags")
    assert own["roles"][1] == {"name": own["roles"][1]["name"], "version": None, "path": None}
    job = api.post(f"/remote-sources/{own['id']}/sync", {})
    raw = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    spec = raw["source"]
    assert (spec["kind"], spec["url"], spec["token"], spec["git_mode"]) == ("git", body["url"], None, "tags")
    assert spec["git_credential"] == {"kind": "scm", "username": "bot", "password": "t0ken"}
    assert raw["git_seen"] == {}
    assert client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker).status_code == 200
    data = role_tarball("firewall")
    put = client.put(f"/api/internal/jobs/{job['id']}/library-artifacts/{sha(data)}", content=data, headers=worker)
    assert put.status_code == 204
    entry = {
        "kind": "role",
        "name": role[0]["name"],
        "version": "v1.0.0",
        "sha256": sha(data),
        "size": len(data),
        "manifest": {},
        "import": {**ROLE_IMPORTED, "contents": [], "docs": {}},
    }
    seen = {"v1.0.0": {"commit": "a" * 40, "roles": [role[0]["name"]]}, "../bad": {"roles": []}}
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        json={
            "status": "successful",
            "rc": 0,
            "warnings": ["role acme.gone: not in roles/gone"],
            "library": {"versions": [entry], "warnings": ["role acme.gone: not in roles/gone"], "seen": seen},
        },
        headers=worker,
    )
    assert r.status_code == 200, r.text
    assert api.get(f"/jobs/{job['id']}")["warnings"] == ["role acme.gone: not in roles/gone"]  # once
    ns = next(n for n in api.get("/namespaces") if n["name"] == role[0]["name"].split(".")[0])
    assert (ns["synced"], ns["role_count"], ns["team_id"]) == (False, 1, api.team["id"])  # takes uploads too
    job = api.post(f"/remote-sources/{own['id']}/sync", {})
    assert client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()["git_seen"] == {
        "v1.0.0": seen["v1.0.0"]
    }
    api.post(f"/jobs/{job['id']}/cancel", {}, expect=200)
    # Other settings keep what it saw; other roles look at every version again.
    api.patch(f"/remote-sources/{own['id']}", {"git_tag": "v1.0.0"})
    assert db.get(m.LibraryRemoteSource, uuid.UUID(own["id"])).git_seen != {}
    db.expire_all()
    api.patch(f"/remote-sources/{own['id']}", {"roles": [{**role[0], "path": "roles/fw"}]})
    db.expire_all()
    assert db.get(m.LibraryRemoteSource, uuid.UUID(own["id"])).git_seen == {}
    branch = api.patch(
        f"/remote-sources/{own['id']}",
        {"git_mode": "branch", "git_tag": None, "version_regex": None, "git_branch": "release/1.x"},
    )
    assert (branch["git_mode"], branch["git_branch"]) == ("branch", "release/1.x")
    # A namespace filled by Galaxy syncs takes no git roles.
    galaxy = namespace(api)
    db.get(m.LibraryNamespace, uuid.UUID(galaxy["id"])).synced = True
    db.commit()
    api.post(
        "/remote-sources",
        {**body, "name": f"x {uid()}", "roles": [{"name": f"{galaxy['name']}.firewall", "version": None}]},
        expect=422,
    )

    local = api.post("/projects", {"name": f"local-{uid()}", "path": "/tmp"})
    project = api.post(
        "/projects",
        {
            "name": f"git-{uid()}",
            "url": "https://git.example.com/infra/firewall.git",
            "branch": "main",
            "credential_id": scm["id"],
            "skip_tls_verify": True,
        },
    )
    on = {**body, "name": f"Firewall {uid()}", "url": "", "project_id": project["id"]}
    api.post("/remote-sources", {**on, "project_id": local["id"]}, expect=422)  # not a git project
    api.post("/remote-sources", {**on, "url": body["url"]}, expect=422)  # the project's URL, not its own
    api.post("/remote-sources", {**on, "credential_id": scm["id"]}, expect=422)
    api.post("/remote-sources", {**on, "kind": "galaxy"}, expect=422)
    src = api.post("/remote-sources", on)
    assert (src["project_id"], src["url"], src["server_url"]) == (project["id"], "", project["url"])
    job = api.post(f"/remote-sources/{src['id']}/sync", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()["source"]
    assert (spec["url"], spec["skip_tls_verify"]) == (project["url"], True)
    assert spec["git_credential"]["password"] == "t0ken"
    assert (spec["git_mode"], spec["git_branch"]) == ("tags", None)
    api.post(f"/jobs/{job['id']}/cancel", {}, expect=200)
    # A branch's commits: the project's branch unless the source names one.
    api.patch(f"/remote-sources/{src['id']}", {"git_mode": "branch", "version_regex": None})
    job = api.post(f"/remote-sources/{src['id']}/sync", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()["source"]
    assert (spec["git_mode"], spec["git_branch"]) == ("branch", "main")
    api.post(f"/jobs/{job['id']}/cancel", {}, expect=200)
    # Used by the source: on the project's Used by tab, and the project stays while it is.
    uses = api.get(f"/projects/{project['id']}/usage")["uses"]
    assert {
        "id": src["id"],
        "name": src["name"],
        "kind": "remote_source",
        "path": role[0]["name"],
        "inventory_id": None,
    } in uses
    api.delete(f"/projects/{project['id']}", expect=409)
    # Switched to its own URL: no project then.
    moved = api.patch(f"/remote-sources/{src['id']}", {"project_id": None, "url": body["url"]})
    assert (moved["project_id"], moved["url"]) == (None, body["url"])
    api.patch(
        f"/remote-sources/{src['id']}", {"collections": [{"name": "community.general", "version": None}]}, expect=422
    )
    api.delete(f"/projects/{project['id']}")
    for x in (src, own):
        api.delete(f"/remote-sources/{x['id']}")
    c = api.get(f"/collections?kind=role&namespace={ns['id']}")[0]
    api.delete(f"/collections/{c['id']}")


def test_collection_roles(api, client, admin, worker):
    """The Roles page lists the roles in collections' latest versions beside the standalone ones."""
    ns = namespace(api)
    imported = {
        **IMPORTED,
        "contents": [
            {"content_type": "module", "name": "ping", "description": "Try the connection"},
            {"content_type": "role", "name": "hardening", "description": "Harden the host"},
            {"content_type": "role", "name": "web", "description": ""},
        ],
    }
    old = upload(client, admin, ns["id"], tarball(ns["name"], "linux", "1.0.0"))
    run_import(client, worker, old["import_job_id"], {**imported, "contents": imported["contents"][:2]})
    v = upload(client, admin, ns["id"], tarball(ns["name"], "linux", "2.0.0"))
    run_import(client, worker, v["import_job_id"], imported)
    mine = [r for r in api.get("/collection-roles") if r["collection_id"] == v["collection_id"]]
    assert [(r["name"], r["description"], r["latest_version"], r["version_count"]) for r in mine] == [
        ("hardening", "Harden the host", "2.0.0", 2),
        ("web", "", "2.0.0", 2),
    ]
    assert (mine[0]["namespace"], mine[0]["collection"], mine[0]["kind"]) == (ns["name"], "linux", "collection")
    assert [r["name"] for r in api.get("/collection-roles?q=harden") if r["collection_id"] == v["collection_id"]] == [
        "hardening"
    ]
    assert [r["name"] for r in api.get(f"/collection-roles?q={ns['name']}.linux.web")] == ["web"]


def test_a_scheduled_git_sync_publishes_for_its_owner(api, db):  # noqa: F811
    """A schedule's sync has no user: it publishes a git source's roles only into namespaces of the source's owner."""
    from glodrik_api.library_jobs import _git_namespace

    ours = namespace(api)
    theirs = namespace(api, organization_id=api.team["organization_id"], team_id=None)
    body = {"name": f"Fw {uid()}", "kind": "git", "url": "git@git.example.com:infra/fw.git"}
    src = api.post("/remote-sources", {**body, "roles": [{"name": f"{ours['name']}.fw", "version": None}]})
    source = db.get(m.LibraryRemoteSource, uuid.UUID(src["id"]))
    job = m.Job(launched_by_id=None, launched_by="schedule (Nightly)", trigger="schedule")
    assert _git_namespace(db, source, ours["name"], job) == (db.get(m.LibraryNamespace, uuid.UUID(ours["id"])), "")
    found, why = _git_namespace(db, source, theirs["name"], job)
    assert found is None and "a schedule may not publish there" in why
    db.rollback()
