# glodrik.report

Reports `ansible-playbook` runs on your own controllers to [Glodrik](https://github.com/glodrik-forge/glodrik). Each run shows up in Glodrik as an **external run** of a team: its full output, host results and tasks, failures in notifications, and where it ran (machine, user, directory, git commit and uncommitted changes).

## Install

From your Glodrik, which serves the collection:

```sh
ansible-galaxy collection install https://glodrik.example.com/api/external/collection
```

or in `requirements.yml`:

```yaml
collections:
  - name: https://glodrik.example.com/api/external/collection
    type: url
```

It needs ansible-core 2.15 or later and nothing else (only Python's standard library).

## Set up

A team admin creates a **reporting token** in Glodrik (Organization → External runs). It can only report runs, into its team. Then, on the controller:

```sh
export GLODRIK_REPORT_URL=https://glodrik.example.com
export GLODRIK_REPORT_TOKEN=glodrik_rt_...
export ANSIBLE_CALLBACKS_ENABLED=glodrik.report.report
```

Or in `ansible.cfg` (the token stays in the environment, out of files and version control):

```ini
[defaults]
callbacks_enabled = glodrik.report.report

[callback_glodrik_report]
url = https://glodrik.example.com
# ca_file = /etc/pki/glodrik-ca.pem
```

| Option | Environment | ansible.cfg `[callback_glodrik_report]` | Default |
|---|---|---|---|
| Glodrik's address | `GLODRIK_REPORT_URL` | `url` | – |
| Reporting token | `GLODRIK_REPORT_TOKEN` | – | – |
| CA certificate (PEM) | `GLODRIK_REPORT_CA_FILE` | `ca_file` | the system's |
| Check the certificate | `GLODRIK_REPORT_VALIDATE_CERTS` | `validate_certs` | true |
| Seconds per request | `GLODRIK_REPORT_TIMEOUT` | `timeout` | 10 |
| Seconds the end waits for the last events | `GLODRIK_REPORT_FLUSH_TIMEOUT` | `flush_timeout` | 60 |

At the end of the run it says where to find it: `Glodrik: reported as external run #1852: https://glodrik.example.com/jobs/…`.

## What it sends

- The run: the playbook's path, the machine, the user, the directory, ansible-core's version, check and diff mode, limit, tags, the inventory sources' names, and, if the playbook is in a git repository, its commit, branch, remote (without a login in its URL) and whether it has uncommitted changes.
- Every event as Ansible shows it: plays, tasks, each host's result, the play recap.
- **Not:** variables, gathered facts, module arguments (`invocation`), and results of `no_log` tasks (they're censored, as Ansible censors them for every callback).

## In Glodrik's own jobs

A project's `ansible.cfg` can enable the plugin for the runs on your controllers: Glodrik ignores it in the jobs it runs itself. Its worker takes `glodrik.report.report` out of the callbacks `ansible.cfg` enables (the others stay), and the plugin does nothing when the worker's `GLODRIK_JOB` is set.

## It never breaks the playbook

Events are buffered and sent in the background, in batches. If Glodrik is slow or down, the playbook runs on; requests are retried, and at the end it waits at most `flush_timeout` seconds, then warns that the run wasn't fully reported. A wrong token, or anything else Glodrik refuses for good, stops reporting with a warning. A run interrupted with Ctrl-C ends in Glodrik as an error right away; one whose controller vanishes ends after ten minutes without word.
