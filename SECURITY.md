# Security policy

## Reporting a vulnerability

Please report security problems privately, never in a public issue, pull request or discussion.

Use GitHub's private reporting: open the **Security** tab of this repository and choose **Report a vulnerability**.
Only the maintainers see the report. Problems in the `glodrik.report` collection go to
[its repository](https://github.com/glodrik-forge/ansible-collection-glodrik.report/security) the same way.

Helpful details:

- the affected part (API, worker, gateway, frontend, broker, CLI, images or installation files) and the version
- the steps to reproduce it, or a proof of concept
- what an attacker could do with it

## What happens next

- We confirm your report within 7 days.
- We tell you whether we can reproduce it and how we plan to fix it.
- We release the fix and publish a security advisory. With your consent, it names you.

Please give us time to fix the problem before you talk about it publicly. We agree on a date with you, normally within
90 days of your report.

## Supported versions

Only the newest release gets security fixes. Every Monday, the images of the
newest release are built again with the base images' security updates; `latest` and the version tags always point to
that build.

## Known limitations

These are known and don't need a report:

- The worker uses the host's podman socket to run jobs. Whoever takes over the worker container can therefore control
  the host's containers. A worker without the socket is planned.
- `install/podman/setup.sh` creates a self-signed certificate. It's meant for trying Glodrik, not for production.
