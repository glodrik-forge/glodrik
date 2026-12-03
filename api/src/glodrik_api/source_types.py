# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inventory sources without a project (docs: design/inventory-sources.md): an inventory plugin's configuration made
from the source's options, with a credential of the source's type for the server and the login.

Only the plugin's options listed here are taken. None names a server, a login or a file: whoever may use a credential
must not be able to send its secret elsewhere."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

PROJECT = "project"
CONSTRUCTED = frozenset({"compose", "groups", "keyed_groups", "leading_separator", "strict"})


@dataclass(frozen=True)
class SourceType:
    plugin: str
    file: str  # the plugins check the name's end
    options: frozenset[str]
    defaults: dict[str, Any] = field(default_factory=dict)  # where they differ from the plugin's


# Keys: a source's kind, and its credential's.
TYPES: dict[str, SourceType] = {
    "netbox": SourceType(
        "netbox.netbox.nb_inventory",
        "netbox_inventory.yml",
        CONSTRUCTED
        | {
            "ansible_host_dns_name",
            "config_context",
            "device_query_filters",
            "dns_name",
            "fetch_all",
            "flatten_config_context",
            "flatten_custom_fields",
            "flatten_local_context_data",
            "group_by",
            "group_names_raw",
            "hostname_field",
            "interfaces",
            "max_uri_length",
            "oob_ip_as_primary_ip",
            "plurals",
            "prefixes",
            "query_filters",
            "racks",
            "rename_variables",
            "services",
            "site_data",
            "timeout",
            "validate_certs",
            "virtual_chassis_name",
            "virtual_disks",
            "vm_query_filters",
        },
    ),
    "foreman": SourceType(
        "theforeman.foreman.foreman",
        "foreman.yml",
        CONSTRUCTED
        | {
            "batch_size",
            "group_prefix",
            "host_filters",
            "hostnames",
            "legacy_hostvars",
            "max_timeout",
            "poll_interval",
            "use_reports_api",
            "validate_certs",
            "vars_prefix",
            "want_content_facet_attributes",
            "want_facts",
            "want_host_group",
            "want_hostcollections",
            "want_ipv4",
            "want_ipv6",
            "want_location",
            "want_organization",
            "want_params",
            "want_smart_proxies",
            "want_subnet",
            "want_subnet_v6",
        },
    ),
    "aws": SourceType(
        "amazon.aws.aws_ec2",
        "aws_ec2.yml",
        CONSTRUCTED
        | {
            "allow_duplicated_hosts",
            "assume_role_arn",
            "exclude_filters",
            "filters",
            "hostnames",
            "hostvars_prefix",
            "hostvars_suffix",
            "include_filters",
            "regions",
            "route53_enabled",
            "route53_excluded_zones",
            "route53_hostnames",
            "strict_permissions",
            "use_contrib_script_compatible_ec2_tag_keys",
            "use_contrib_script_compatible_sanitization",
            "use_deprecated_tags",
            "use_ssm_inventory",
        },
        {"use_deprecated_tags": False},  # the host variable "tags" is deprecated (ec2_tags), and reserved by Ansible
    ),
    "checkmk": SourceType(
        "checkmk.general.checkmk",
        "checkmk.yml",
        frozenset(
            {
                "domain_map",
                "exclude_tags",
                "folder",
                "groupsources",
                "lowercase_hosts",
                "recursive",
                "validate_certs",
                "want_ipv4",
            }
        ),
    ),
}
# The credential kinds whose variables and files go into a job's environment.
CREDENTIAL_KINDS = ("environment", *TYPES)


def refused(kind: str, options: dict[str, Any]) -> list[str]:
    """The options a source of the kind doesn't take."""
    return sorted(set(options) - TYPES[kind].options)


def plugin_file(kind: str, options: dict[str, Any]) -> dict[str, str]:
    """The plugin's configuration file, for the worker (JSON is YAML)."""
    t = TYPES[kind]
    return {"name": t.file, "content": json.dumps({**t.defaults, **options, "plugin": t.plugin}, indent=2)}


def checkmk_url(url: str) -> tuple[str, str]:
    """The server's address and the site of https://server/site."""
    server, _, site = url.rstrip("/").rpartition("/")
    return server, site


def variables(kind: str, url: str, username: str, password: str) -> dict[str, tuple[str, bool]]:
    """A credential's variables: name -> (value, secret). Server and user names aren't masked: a site "prod" would
    garble every host and group name with "prod" in it."""
    if kind == "netbox":
        return {"NETBOX_API": (url, True), "NETBOX_TOKEN": (password, True)}
    if kind == "foreman":
        return {
            "FOREMAN_SERVER": (url, False),
            "FOREMAN_USER": (username, False),
            "FOREMAN_PASSWORD": (password, True),
        }
    if kind == "aws":
        return {"AWS_ACCESS_KEY_ID": (username, True), "AWS_SECRET_ACCESS_KEY": (password, True)}
    if kind == "checkmk":
        server, site = checkmk_url(url)
        return {
            "CHECKMK_VAR_SERVER_URL": (server, False),
            "CHECKMK_VAR_SITE": (site, False),
            "CHECKMK_VAR_API_USER": (username, False),
            "CHECKMK_VAR_API_SECRET": (password, True),
        }
    return {}
