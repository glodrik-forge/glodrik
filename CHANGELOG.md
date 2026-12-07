# Glodrik Release Notes

**Topics**

- <a href="#v0-1-0">v0\.1\.0</a>
    - <a href="#release-summary">Release Summary</a>
    - <a href="#minor-changes">Minor Changes</a>
    - <a href="#security-fixes">Security Fixes</a>
    - <a href="#bugfixes">Bugfixes</a>

<a id="v0-1-0"></a>
## v0\.1\.0

<a id="release-summary"></a>
### Release Summary

Glodrik is a self\-hosted automation platform for Ansible\. It syncs your playbooks from Git\, keeps inventories\, credentials and execution environments in one place\, and runs playbooks as repeatable jobs from templates\. You follow every run live and see afterwards what happened on each host\. 0\.1\.0 is the first release\. Documentation\: [https\://docs\.glodrik\.com/](https\://docs\.glodrik\.com/)

<strong>Run Ansible</strong>

- Projects sync playbooks\, roles and collections from Git\: on demand\, on a schedule\, before a launch or on a push \(webhooks from GitHub\, GitLab\, Gitea and Forgejo\)\. Branches\, tags and commits\, private repositories\, submodules\, Git LFS\, proxies and private certificate authorities are supported\. Requirements files are installed\, through your own Galaxy servers if you have them\.
- Templates save a launch\: project\, playbook\, inventory\, execution environment\, credentials\, limit and extra variables\, organized in folders\.
- Surveys ask for input at launch\. Pages\, questions and single choices can depend on earlier answers\. A map shows which answer leads where\, and a survey can be edited visually or as YAML and previewed without starting a job\.
- Jobs stream their output live\. Filter it by host or result\, see the summary per host and per task\, cancel a running job\, and relaunch with the same commit or the latest one\.
- Compare runs\: two runs side by side\, with results per host and task and a diff of the output\.
- Schedules launch templates and sync projects and inventory sources at set times\, in your time zone\, with a preview of the next runs\. Overlapping runs are skipped\, and runs that didn\'t start say why\.
- Notifications report job and sync results by e\-mail\, Microsoft Teams or Slack\, for a template\, project\, inventory or the whole organization\.

<strong>Inventories and credentials</strong>

- Inventories with hosts\, groups and variables\, managed by hand\, synced from Git \(files\, directories or inventory plugins\)\, or from the built\-in sources for NetBox\, Foreman/Red Hat Satellite\, Amazon EC2 and Checkmk\. Several sources can feed one inventory\, in an order you choose\.
- Variable views show where each value comes from\: per host and group in the inventory\, and per template as Ansible will see it\, including group\_vars\, host\_vars\, play and role variables and extra variables\.
- Credentials for Git\, SSH\, Ansible Vault\, container registries\, Galaxy servers\, inventory plugins and cloud playbooks\, stored encrypted\. Organizations and teams can set default machine and Vault credentials\. Menus show credentials you can\'t use greyed out\, with the reason\.
- The execution environment never sees SSH keys or passwords\. A connection broker holds them for the job and opens the SSH connections Ansible uses\.
- Known secrets are masked in job output\, plus built\-in and custom patterns for things that look like secrets\.
- SSH gateways reach hosts in other networks with short\-lived certificates per job\. Workers check the gateways every 15 seconds\; the topology shows which worker reaches which gateway\, and a job that can\'t reach its gateway doesn\'t start\.

<strong>Execution environments</strong>

- Each template or inventory source runs in the container image it needs\, from public or private registries\, with a pull policy per environment\. Glodrik inspects each image \(Ansible\, Python\, collections\, tools\) and shows which workers have it\. A built\-in management environment handles syncs\.

<strong>Beyond the web UI</strong>

- CLI\: <code>glodrik run</code> sends the playbook from your working copy\, uncommitted changes included\, to a Glodrik worker\. It runs against a real inventory and environment\, the output appears in your terminal\, and the run is kept as a test run\.
- The glodrik\.report collection\: a callback for your existing Ansible controllers and CI runners\. Runs started there show up in Glodrik next to its own jobs\, with tasks\, hosts and the recap\.
- REST API with personal tokens\, interactive documentation at <code>/api/docs</code> and an OpenAPI schema\, to launch and follow jobs from other systems\.

<strong>Overview and insight</strong>

- Overview\: active and recent jobs\, upcoming schedules\, success rate\, typical run times\, and the state of project and inventory sources\.
- Statistics for templates\, projects and inventories\.
- Search across templates\, projects\, inventories\, hosts\, credentials and jobs \(Ctrl K\)\.
- Topology\: API\, workers\, brokers and gateways\, and their state\.
- OpenTelemetry\: metrics\, traces and logs over OTLP for your own monitoring\.

<strong>Access and administration</strong>

- Organizations and teams own automation\. Roles \(Viewer\, Use\, Operator\, Tester\, Editor\, Admin\) are granted to users or groups on organizations\, teams\, folders or single resources\.
- Single sign\-on with OpenID Connect\, with provider groups mapped to Glodrik groups and administrators\.
- Audit log of changes\, sign\-ins and automation activity\, exportable and tamper\-evident\: each entry is chained to the previous one\.
- Settings in the web UI\, with retention for job events\, metrics and history\; settings from the environment take precedence and are locked\.
- Light and dark theme\.

<strong>Install</strong>

The installer runs Glodrik with rootless Podman on one Linux host\: web UI\, API\, worker\, PostgreSQL\, Valkey and an HTTPS proxy\, as systemd user services\. Images are on ghcr\.io/glodrik\-forge and are rebuilt every week with the base images\' security updates\. Before upgrading\, back up the database together with the configuration directory\: it holds the key to the stored credentials\. Going back to an older version means restoring that backup\.

<a id="minor-changes"></a>
### Minor Changes

* A job doesn\'t start when a gateway its hosts use can\'t be reached from its worker\; it ends with an error naming the gateway\. Jobs prefer workers that reach their inventory\'s gateways\.
* API \- <code>GLODRIK\_API\_NAME</code> sets the API\'s name in the topology \(default the hostname\)\.
* Demo data\, to see how Glodrik is set up \- <code>python \-m glodrik\_api demo\-data</code> creates a credential\, a project\, an inventory and two templates\, one of them with a survey whose questions depend on earlier answers\; <code>\-\-remove</code> deletes them again\.
* Gateways can be created\, edited and deleted on the topology\'s Gateways tab\. The gateway a gateway is reached through shows below its address\.
* GitHub now offers issue forms for bug reports\, feature requests\, questions\, and feedback\.
* Plainer texts without what every admin knows\. An unset machine credential reads \"None\"\, and a file that isn\'t read as an inventory is named without \"\(the output says why\)\"\. Notification mails no longer point to the job\'s output\. The sign\-ins card\, the reporting token and the new user\'s password no longer give advice\.
* The <code>glodrik\.report</code> collection moved to a repository of its own\, github\.com/glodrik\-forge/ansible\-collection\-glodrik\.report\. The API image serves the version it pins\, as before at <code>/api/external/collection</code>\; <code>GLODRIK\_COLLECTION\_DIR</code> has no default anymore\.
* The topology diagram links workers straight to the gateways\, coloured by their latest check\; a worker\'s brokers show below it\.
* Updated the backend\'s Python packages\: cryptography 51\.0\.0 → 51\.0\.1\, fastapi 0\.165\.0 → 0\.165\.1\, idna 3\.20 → 3\.21\.
* Updated the glodrik\.report collection the backend serves\: glodrik\.report 1\.0\.1 → 1\.0\.2\.
* Updated the management execution environment\'s Python packages\: ansible 15\.0\.0 → 15\.1\.0\.
* Updated the web UI\'s packages\: react\-router 8\.5\.1 → 8\.5\.3\.
* Updated the worker\'s Python packages\: idna 3\.20 → 3\.21\.
* Workers check every gateway they connect to directly every 15 seconds \(a TCP connection and the SSH greeting\)\. The topology shows each gateway\'s state from these checks\, with each worker\'s result in the badge\'s tooltip\, and the workers report them as the metrics <code>glodrik\.gateway\.up</code> and <code>glodrik\.gateway\.check\.duration</code>\.

<a id="security-fixes"></a>
### Security Fixes

* An inline vaulted value \(<code>\!vault</code>\) directly followed by a key that starts with the letters a to f\, such as <code>db\_user\:</code>\, wasn\'t decrypted for masking\, so a playbook could print it unmasked\; such values also counted as values that don\'t open with the vault credentials\.

<a id="bugfixes"></a>
### Bugfixes

* Jobs whose hosts come from an inventory source and connect through a gateway no longer fail with \"destinations not in the job\'s inventory\" when the certificate is requested\.
* Jobs whose playbooks use roles from collections installed by the project\'s requirements files no longer fail with \"could not list the play\'s hosts\" and \"the role \.\.\. was not found\"\.
* The Documentation links \(sign\-in page\, footer\, help menu\, About page\) open [https\://docs\.glodrik\.com/](https\://docs\.glodrik\.com/) instead of the repository\'s README\.
* The sign\-in artwork\'s connector lines stay aligned with the anvil whatever the window\'s size\.
* The topology\'s performance graphs show small percentages as they are \(0\.05 \%\) instead of 0\.0 \%\, on the axis and in the tooltip\.
* The warning about vaulted values that don\'t open with a job\'s or inventory sync\'s vault credentials names the files they\'re in\. It no longer counts examples outside YAML and JSON files \(such as a plugin\'s documentation\)\, nor the test data and docs of collections and roles installed from the requirements files\.
