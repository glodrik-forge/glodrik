# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""python -m glodrik_api [--port 8000]: run the API for development.

python -m glodrik_api ensure-admin <username>: create that user as an admin, or
make an existing one an enabled admin, with the password from
GLODRIK_ADMIN_PASSWORD or asked for on the terminal. Changing an existing user
ends their sessions; an admin that's already set up this way stays untouched.
For the first admin, and to get back in when no admin can sign in.

python -m glodrik_api ensure-gateway <name> --address ADDRESS [--port 2222] [--organization Default] [--team TEAM]:
create that gateway, owned by the team or else the organization, or give an existing one of that name and owner
this address and port. For the installer, which registers the gateways it sets up.

python -m glodrik_api ensure-machines JSON: register the installation's machines ([{"name", "instance", "address",
"port", "services", …}], schemas.MachineIn), and forget the others. For the topology and updates from the UI
(updates.py); the installer runs it at the end of its run.

python -m glodrik_api ca-public-key: print the public key of the SSH user CA (GLODRIK_CA_KEY), which gateways
trust.

python -m glodrik_api check-update [NAME ...]: exit with an error naming the hosts that run a release older than
COMPATIBLE_FROM (versions.py), other than the ones named (the host being updated). For the installer, before it
updates a host of several.

python -m glodrik_api demo-data [--remove]: load the demo data (a credential, project, inventory and template)
into an organization and one of its teams ("Default" for both, or --organization and --team), or remove it
(demo.py).
"""

import argparse
import getpass
import sys
import uuid


def ensure_admin(username: str) -> None:
    from pydantic import TypeAdapter, ValidationError
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from . import auth
    from . import models as m
    from . import schemas as s
    from .settings import Settings, secret_env

    password = secret_env("GLODRIK_ADMIN_PASSWORD") or getpass.getpass(f"Password for {username}: ")
    try:
        username = TypeAdapter(s.Username).validate_python(username)
        TypeAdapter(s.Password).validate_python(password)
    except ValidationError as e:
        sys.exit(f"ensure-admin: {e.errors()[0]['msg']} (passwords need {s.MIN_PASSWORD} characters)")
    if password.lower() == username:
        sys.exit("ensure-admin: the password must not be the username")

    engine = create_engine(Settings.from_env().database_url)
    try:
        with Session(engine) as db:
            user = db.scalar(select(m.User).where(m.User.username == username))
            if user is None:
                user = m.User(id=uuid.uuid4(), username=username, name="", email="", password_hash="")
                db.add(user)
                print(f"created admin {username}")
            elif user.is_admin and not user.disabled and auth.check_password(user, password):
                db.commit()  # check_password may have upgraded the hash
                print(f"admin {username} is already set up")
                return
            else:
                auth.end_user_sessions(db, user.id)
                print(f"updated admin {username}")
            user.password_hash = auth.hash_password(password)
            user.is_admin, user.disabled = True, False
            db.commit()
    finally:
        engine.dispose()


def check_update(replaced: list[str]) -> None:
    from sqlalchemy import create_engine, inspect
    from sqlalchemy.orm import Session

    from . import versions
    from .settings import Settings

    engine = create_engine(Settings.from_env().database_url)
    try:
        # A new database, or one from before rolling updates: no other host to wait for.
        if not inspect(engine).has_table("api_hosts"):
            return
        with Session(engine) as db:
            behind = versions.incompatible(db, set(replaced))
    finally:
        engine.dispose()
    if behind:
        names = ", ".join(sorted({f"{h.name} ({h.version})" for h in behind}))
        sys.exit(
            f"check-update: Glodrik {versions.text(versions.own())} works beside {versions.COMPATIBLE_FROM} or newer "
            f"only, and {names} run older. Update them to {versions.COMPATIBLE_FROM} first, or remove the ones that "
            "are gone from the topology page."
        )


def ensure_gateway(name: str, address: str, port: int, organization: str, team: str | None) -> None:
    from pydantic import TypeAdapter, ValidationError
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from . import audit
    from . import models as m
    from . import schemas as s
    from .settings import Settings

    try:
        name = TypeAdapter(s.Name).validate_python(name)
        address = TypeAdapter(s.Address).validate_python(address)
        port = TypeAdapter(s.Port).validate_python(port)
    except ValidationError as e:
        sys.exit(f"ensure-gateway: {e.errors()[0]['msg']}")

    audit.install()
    engine = create_engine(Settings.from_env().database_url)
    try:
        with Session(engine) as db:
            db.info["reason"] = "installer"
            org = db.scalar(select(m.Organization).where(m.Organization.name == organization))
            if org is None:
                sys.exit(f"ensure-gateway: no organization {organization!r}")
            team_id = None
            if team:
                t = db.scalar(select(m.Team).where(m.Team.organization_id == org.id, m.Team.name == team))
                if t is None:
                    sys.exit(f"ensure-gateway: organization {organization!r} has no team {team!r}")
                team_id = t.id
            owner = m.Gateway.team_id.is_(None) if team_id is None else m.Gateway.team_id == team_id
            gw = db.scalar(select(m.Gateway).where(m.Gateway.organization_id == org.id, owner, m.Gateway.name == name))
            if gw is None:
                db.add(
                    m.Gateway(
                        id=uuid.uuid4(), organization_id=org.id, team_id=team_id, name=name, address=address, port=port
                    )
                )
                print(f"created gateway {name}")
            elif gw.kind == "group":
                sys.exit(f"ensure-gateway: {name} is a gateway group")
            elif (gw.address, gw.port) == (address, port):
                print(f"gateway {name} is already set up")
                return
            else:
                gw.address, gw.port = address, port
                print(f"updated gateway {name}")
            db.commit()
    finally:
        engine.dispose()


def ensure_machines(given: str) -> None:
    from pydantic import TypeAdapter, ValidationError
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from . import audit, updates
    from . import schemas as s
    from .settings import Settings

    try:
        machines = TypeAdapter(list[s.MachineIn]).validate_json(given)
    except ValidationError as e:
        where = ".".join(map(str, e.errors()[0]["loc"]))
        sys.exit(f"ensure-machines: {where}: {e.errors()[0]['msg']}")

    audit.install()
    engine = create_engine(Settings.from_env().database_url)
    try:
        with Session(engine) as db:
            db.info["reason"] = "installer"
            changed = updates.register(db, machines)
            db.commit()
    finally:
        engine.dispose()
    print(f"registered {len(machines)} machines" if changed else "the machines are already set up")


def main() -> None:
    p = argparse.ArgumentParser(prog="glodrik_api")
    sub = p.add_subparsers(dest="command")
    a = sub.add_parser("ensure-admin", help="create or reset an admin")
    a.add_argument("username")
    g = sub.add_parser("ensure-gateway", help="create a gateway, or update its address and port")
    g.add_argument("name")
    g.add_argument("--address", required=True)
    g.add_argument("--port", type=int, default=2222)
    g.add_argument("--organization", default="Default")
    g.add_argument("--team", help="the owning team; without it, the organization")
    e = sub.add_parser("ensure-machines", help="register the installation's machines")
    e.add_argument("machines", help="JSON: a list of machines")
    sub.add_parser("ca-public-key", help="print the gateway CA's public key")
    c = sub.add_parser("check-update", help="refuse an update while another host runs a release this one can't")
    c.add_argument("replaced", nargs="*", help="the names of the host being updated, its API's and its worker's")
    d = sub.add_parser("demo-data", help="load the demo data, or remove it")
    d.add_argument("--remove", action="store_true", help="remove the demo data and its jobs")
    d.add_argument("--organization", default="Default")
    d.add_argument("--team", default="Default", help="the demo template's team")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()
    if args.command == "ensure-admin":
        ensure_admin(args.username)
        return
    if args.command == "ensure-gateway":
        ensure_gateway(args.name, args.address, args.port, args.organization, args.team)
        return
    if args.command == "ensure-machines":
        ensure_machines(args.machines)
        return
    if args.command == "check-update":
        check_update(args.replaced)
        return
    if args.command == "ca-public-key":
        from . import certs
        from .settings import Settings

        ca = Settings.from_env().ca_key
        if ca is None:
            sys.exit("ca-public-key: GLODRIK_CA_KEY isn't set")
        print(certs.ca_public_key(ca))
        return
    if args.command == "demo-data":
        from . import demo

        demo.main(args.organization, args.team, args.remove)
        return
    from . import telemetry, topology

    telemetry.setup("glodrik-api", topology.version(), topology.INSTANCE)
    import uvicorn

    uvicorn.run("glodrik_api.app:create_app", factory=True, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
