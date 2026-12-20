# Glodrik Release Notes

**Topics**

- <a href="#v0-2-2">v0\.2\.2</a>
    - <a href="#major-changes">Major Changes</a>
    - <a href="#minor-changes">Minor Changes</a>
    - <a href="#bugfixes">Bugfixes</a>
- <a href="#v0-2-1">v0\.2\.1</a>
    - <a href="#release-summary">Release Summary</a>
    - <a href="#major-changes-1">Major Changes</a>
    - <a href="#minor-changes-1">Minor Changes</a>
    - <a href="#bugfixes-1">Bugfixes</a>
- <a href="#v0-2-0">v0\.2\.0</a>
    - <a href="#release-summary-1">Release Summary</a>
    - <a href="#major-changes-2">Major Changes</a>
    - <a href="#minor-changes-2">Minor Changes</a>
    - <a href="#breaking-changes--porting-guide">Breaking Changes / Porting Guide</a>
    - <a href="#security-fixes">Security Fixes</a>
    - <a href="#bugfixes-2">Bugfixes</a>
- <a href="#v0-1-0">v0\.1\.0</a>
    - <a href="#release-summary-2">Release Summary</a>
    - <a href="#minor-changes-3">Minor Changes</a>
    - <a href="#security-fixes-1">Security Fixes</a>
    - <a href="#bugfixes-3">Bugfixes</a>

<a id="v0-2-2"></a>
## v0\.2\.2

<a id="major-changes"></a>
### Major Changes

* Kubernetes and OpenShift\: a Helm chart \(<code>install/helm/glodrik</code>\) installs Glodrik into its namespace and the workers with their jobs\' pods into a second one\, with a Route or an Ingress\, network policies\, and PostgreSQL and Valkey of its own or external ones\, and the Library on a volume or in an S3 bucket\. Several API\, frontend\, proxy and worker replicas can run at once\.
* Worker\: runs jobs\, syncs and inspections as Kubernetes or OpenShift pods with <code>GLODRIK\_RUNTIME\=kubernetes</code>\, through <code>kubectl</code>\. A playbook job is one pod with the connection broker and the execution environment\, which also reads the vaulted content and the hosts in scope before the playbook\. Secrets never go into a pod\'s definition\. The node pulls the execution environment with its pull policy and registry login\. With a volume claim per worker \(<code>GLODRIK\_KUBE\_CACHE\_CLAIM</code>\)\, the pods mount the project clones from it\; a worker removes the pods it left behind when it starts again\. The worker image has <code>kubectl</code>\.

<a id="minor-changes"></a>
### Minor Changes

* API\: database migrations run one at a time when several API instances start together\.
* API\: the gateways\' SSH CA key may also be in PEM format\; <code>python \-m glodrik\_api ca\-public\-key</code> prints its public key\.
* Gateway groups\: a gateway group has gateways as members and can be used wherever a gateway can\. Each job gets one member its worker reaches\, the one with the fewest running jobs\. If no member is reachable\, the job doesn\'t start and its error names each member\. A gateway that goes down during a run isn\'t replaced\: launch the job again\.
* Helm chart\: each GitHub release also has the chart\'s package \(<code>glodrik\-VERSION\.tgz</code>\) and the list of the images it uses \(<code>glodrik\-helm\-images\-VERSION\.txt</code>\)\, for installations without access to the internet\.
* Helm chart\: each release publishes it as <code>oci\://ghcr\.io/glodrik\-forge/charts/glodrik</code>\, with the release\'s version \(pre\-releases as SemVer\, such as <code>0\.3\.0\-rc\.1</code>\)\.
* Installer\: behind a load balancer\, <code>glodrik\_proxy\_trusted</code> lists the load balancers whose <code>X\-Forwarded\-For</code> the proxy takes the users\' addresses from\, and <code>glodrik\_proxy\_protocol</code> takes them from the PROXY protocol\.
* Installer\: the Library can keep its collections in an S3\-compatible bucket instead of the volume <code>glodrik\-library</code> \(<code>glodrik\_library\_s3\_bucket</code> and the settings next to it\)\, with Podman and Docker\.
* Inventories have a gateway of their own for hosts that get none from themselves or their groups\.
* Library\: its collection tarballs can be stored in an S3\-compatible bucket \(<code>GLODRIK\_LIBRARY\_S3\_\*</code>\)\, which several API instances share without a shared directory\. The names in the bucket are those in the directory\, so an installation\'s files can be copied over as they are\.
* Updated the backend\'s Python packages\: boto3 1\.45\.0 \(new\)\, botocore 1\.45\.0 \(new\)\, jmespath 1\.1\.0 \(new\)\, python\-dateutil 4\.0\.0 \(new\)\, s3transfer 0\.19\.4 \(new\)\, tzdata 2026\.6 \(new\)\.
* Workers get jobs\, syncs and inspections only from an API of their own version\. During an update\, jobs wait for an updated worker and say why\; <strong>Topology</strong> shows a worker of another version as <strong>other version</strong>\, and the worker logs a warning\.

<a id="bugfixes"></a>
### Bugfixes

* Installer\: the signing key for gateway access is always readable by its account only\. Where the home directory hands down a default ACL\, it was readable by others\, and the next run of the installer failed with \"Unable to read the key\"\.
* Kubernetes\: project and Library syncs no longer fail with \"object is being deleted\: pods \"glodrik\-job\-…\" already exists\"\. Steps of one job reuse a pod name\, and the next step started while the last one\'s pod was still being deleted\; the worker now waits until a removed pod and its pull secret are gone\, as it does with Podman\.
* Single sign\-on works with providers whose issuer ends in a slash\, such as authentik and Auth0\. Signing in and the settings\' check failed with \"the provider calls itself …\, not the configured issuer\" \([https\://github\.com/glodrik\-forge/glodrik/issues/81](https\://github\.com/glodrik\-forge/glodrik/issues/81)\)\.

<a id="v0-2-1"></a>
## v0\.2\.1

<a id="release-summary"></a>
### Release Summary

Glodrik 0\.2\.1 installs on Debian and Ubuntu\, runs with Docker as well as Podman\, and brings <code>glodrikctl</code> to check\, start\, stop and troubleshoot an installation\. Updating from 0\.2\.0 is a run of the new installer\. Documentation\: [https\://docs\.glodrik\.com/](https\://docs\.glodrik\.com/)

<strong>More platforms</strong>

- The installer supports Debian 13 and Ubuntu 26\.04 LTS besides Red Hat Enterprise Linux 10 and AlmaLinux 10\, with Podman and with Docker\.
- Glodrik and its gateways run with rootless Docker too\. Set <code>glodrik\_container\_engine\: docker</code> or <code>glodrik\_gateway\_container\_engine\: docker</code>\.
- The installer runs with <code>ansible\-core</code> 2\.16\, the version Red Hat Enterprise Linux 10 ships\.
- The API and the worker read their secrets from files too\, such as those a container platform mounts\, and the images run under OpenShift\'s random user IDs\.

<strong>Operating Glodrik</strong>

- <code>glodrikctl status</code>\, <code>start</code>\, <code>stop</code> and <code>restart</code> show\, start and stop all of Glodrik\'s or a gateway\'s containers\, as root or as the <code>glodrik</code> user\.
- While Glodrik is stopped or updated\, browsers get a maintenance page and API clients status 503\. <code>glodrikctl status</code> shows it as <code>maintenance\-mode on</code>\.
- <code>glodrikctl debug</code> opens a shell beside one of the containers\, with tools such as <code>ps</code>\, <code>ss</code>\, <code>curl</code>\, <code>psql</code>\, <code>strace</code> and <code>tcpdump</code>\.
- Error pages instead of bare errors\, in nginx and in the web UI\.

<strong>Installer and jobs</strong>

- The playbook checks the admin password before it changes anything\, and ends with Glodrik\'s version and address\.
- With Podman\, the API and the gateway start in seconds after an update\, and on Debian the installation and every boot no longer wait 90 seconds per network\, volume and container\.
- The first job with a new execution environment no longer times out while the image is prepared\, and a job\'s output shows what happens before it starts\.

<a id="major-changes-1"></a>
### Major Changes

* Glodrik and its gateways also run with rootless Docker\. Install Docker first\, then set <code>glodrik\_container\_engine\: docker</code> or <code>glodrik\_gateway\_container\_engine\: docker</code>\.
* Installer\: Debian 13 and Ubuntu 26\.04 LTS are supported\, with Podman and with Docker\. On both\, the playbook installs Docker from their own repositories\.

<a id="minor-changes-1"></a>
### Minor Changes

* A job\'s output shows what happens before it starts\: the sync it waits for\, with a link to its job\, or what the worker does\, such as pulling the image\.
* Images\: the API\'s and the management EE\'s writable directories belong to group 0 too\, so they work under OpenShift\'s random user IDs\. The management EE\'s <code>/etc/passwd</code> is group\-writable\, as in ansible\-builder\'s EEs\, so its entrypoint can add a random user ID\.
* Installer\: <code>glodrikctl debug CONTAINER</code> opens a shell in a troubleshooting container beside one of Glodrik\'s or a gateway\'s containers\, with its processes\, network and files\, and tools such as <code>ps</code>\, <code>ss</code>\, <code>curl</code>\, <code>psql</code>\, <code>strace</code> and <code>tcpdump</code>\. Its image <code>glodrik\-debug</code> is mirrored like the others\.
* Installer\: <code>glodrikctl status</code>\, <code>start</code>\, <code>stop</code> and <code>restart</code> show\, start and stop all of Glodrik\'s or a gateway\'s containers\, with Podman or Docker\, as root or as the service account\.
* Installer\: <code>glodrikctl stop</code> and updates keep the HTTPS proxy running\, which shows a maintenance page until Glodrik is started again\; <code>glodrikctl stop \-\-all</code> stops the proxy too\.
* Installer\: a missing or too short password for the initial admin account stops the playbook at its start\, before it changes anything on the host\.
* Installer\: it runs with <code>ansible\-core</code> 2\.16\, the version Red Hat Enterprise Linux 10 ships\. The bundled collections <code>community\.crypto</code> and <code>community\.docker</code> are 2\.26 and 4\.8 for this\.
* Installer\: nginx\'s own errors are pages with an image in browsers and JSON for the API\'s clients\, also while the frontend is down\. The HTTPS proxy runs from the frontend\'s image\: the <code>quay\.io/hummingbird/nginx</code> image isn\'t needed any more\.
* Installer\: the playbook ends its Glodrik part with Glodrik\'s version and address\.
* Installer\: the playbook opens Glodrik\'s and the gateways\' ports through ufw too\, when it is active\.
* Installer\: the rootless Docker daemon\'s systemd unit comes from the playbook instead of <code>dockerd\-rootless\-setuptool\.sh</code>\.
* The API and the worker can read their secrets from files\, such as those a container platform mounts\. Add <code>\_FILE</code> to the variable\'s name\, as in <code>GLODRIK\_DATABASE\_URL\_FILE</code>\.
* UI\: an unknown address\, and an object that doesn\'t exist or can\'t be loaded \(no access\, Glodrik not answering\)\, show an error page instead of the overview or a short message\; pages for a service that isn\'t answering try again every 30 seconds\.
* glodrikctl\: <code>status</code> shows the maintenance page as <code>maintenance\-mode on</code> or <code>off</code> instead of <code>page maintenance shown</code> or <code>off</code>\.

<a id="bugfixes-1"></a>
### Bugfixes

* Installer\: with Podman\, the API and the gateway start in seconds after an installation or an update with new images\, instead of up to a minute or more\.
* Installer\: with Podman\, the host reaches <code>network\-online\.target</code> at boot\, which rootless Quadlet services wait for\. Without it\, as on Debian with ifupdown\, each network\, volume and container waited 90 seconds\, during the installation and at every boot\.
* The first job or sync with a new execution environment image no longer takes minutes to start and times out\: the worker prepares the image in seconds\.

<a id="v0-2-0"></a>
## v0\.2\.0

<a id="release-summary-1"></a>
### Release Summary

Glodrik 0\.2\.0 brings the Library\, a Galaxy server of your own\, automates Windows hosts\, and lets templates ask for more at launch\. Updating from 0\.1\.0 needs a maintenance window\, as the database moves to PostgreSQL 19\. Documentation\: [https\://docs\.glodrik\.com/](https\://docs\.glodrik\.com/)

<strong>The Library</strong>

- Every organization has its own Galaxy server for collections and standalone roles\. Publish collections with <code>ansible\-galaxy</code>\, or upload collections and roles in the web UI\, and install them with <code>ansible\-galaxy</code> as usual\. Projects install from it without further setup\.
- Each version is checked when it\'s imported\. Its README\, documentation\, dependencies and versions are shown in the web UI\.
- Remote sources copy the collections and roles you choose from galaxy\.ansible\.com\, Automation Hub or another Glodrik\, and import roles from Git repositories\, on demand or on a schedule\.

<strong>Windows hosts</strong>

- Run playbooks on Windows over WinRM or SSH\, also behind gateways\. WinRM logins can use Negotiate\, Kerberos\, NTLM\, CredSSP\, Basic or a client certificate\.
- As with SSH on Linux\, the execution environment never gets the login\.

<strong>Launching and running jobs</strong>

- Prompt on launch\: a template can ask for its inventory\, credentials\, execution environment\, branch\, limit and extra variables\. Schedules store their own choices\.
- A worker runs several jobs at the same time\. Jobs of the same template still run one after another\, unless the template allows simultaneous jobs\.
- Organizations and teams can set a default execution environment\.
- Job output has colours\, and a failed task\'s message is readable with its line breaks\.
- Machine credentials take SSH keys with a passphrase\.

<strong>Installation</strong>

- The installer is an Ansible playbook now\. It installs Glodrik over SSH or on the machine itself\, and sets up gateways too\. Each release has its own installer to download\.
- The worker no longer uses the host\'s Podman socket\, so a compromised worker can\'t control Glodrik\'s other containers\.

<strong>Before updating from 0\.1\.0</strong>

- PostgreSQL 19 can\'t open the database of PostgreSQL 18\. Save the database before the update and restore it afterwards\, step by step in [https\://docs\.glodrik\.com/administration/backup\-and\-upgrade\#upgrade\-from\-glodrik\-010\-to\-020](https\://docs\.glodrik\.com/administration/backup\-and\-upgrade\#upgrade\-from\-glodrik\-010\-to\-020)
- <code>setup\.sh</code> is gone\. The new installer updates existing installations and keeps their secrets\.
- A launch can change only what its template prompts for\, including the limit and extra variables\. Check the templates that you launch through the API or with a limit or extra variables of your own\. Templates whose schedules set them get these prompts automatically\.
- A template\'s limit is required\. Templates without one get <code>all</code>\, so they run on the same hosts as before\.

<a id="major-changes-2"></a>
### Major Changes

* Glodrik automates Windows hosts\, over WinRM \(Ansible\'s <code>psrp</code> and <code>winrm</code> connections\) or SSH\, also behind gateways\. Logins can use Negotiate\, Kerberos\, NTLM\, CredSSP\, Basic or a client certificate over WinRM\, and a key or a password over SSH\. As with SSH\, the execution environment never gets the login\.
* Namespaces have icons\, shown beside them and their collections and roles\. Editors upload PNG\, JPEG\, GIF\, WebP or SVG images of up to 512 KB\; syncs copy the icons of the namespaces they fill from the remote source\, unless one was uploaded\. The Library\'s Galaxy API lists namespaces with their icons\, so another Glodrik\'s sync copies them too\.
* Prompt on launch\. A template lets a launch choose its inventory\, machine credential\, vault credentials\, application credentials\, execution environment\, branch\, limit or extra variables instead of its own\; the launch dialog asks for them before the survey\. Choosing something other than the template\'s needs use on it\. Schedules store their choices for the template\'s prompts\, and a relaunch reuses the job\'s\.
* Remote sources copy collections from other Galaxy servers \(galaxy\.ansible\.com\, Automation Hub\, another Glodrik\) into the Library\, with version ranges\, a version pattern\, the latest versions only\, an ansible\-core version and dependencies\. A sync is a job\; it removes the versions it brought that the filters no longer pick\, and keeps those the server no longer lists\.
* Standalone roles in the Library\, installed with <code>ansible\-galaxy role install</code> with the roles they depend on\. Editors upload a role\'s tarball with its name and version\, remote sources copy roles from galaxy\.ansible\.com or another Glodrik\; roles have their own list and pages with the README\, argument specs\, dependencies and versions\. The list of roles also shows the roles in collections\, each opening in its collection\'s contents\.
* The Library\, each organization\'s own Galaxy server for collections\. Namespaces belong to a team or the organization\; editors publish with <code>ansible\-galaxy collection publish</code> or upload in the UI\, and an import job checks each version in the management EE without network and reads its README\, contents and documentation\. <code>ansible\-galaxy</code> installs with a personal API token\; collection pages show the README\, contents with their documentation\, dependencies\, versions\, the import log and the projects that installed them\.

<a id="minor-changes-2"></a>
### Minor Changes

* A collection\'s or role\'s page in the Library refreshes itself on all tabs that show its versions\, and shows \"Live updates\" there\.
* A host\'s port is optional\. Without one it comes from its groups or credential\, else the connection\'s default\. Hosts with port 22 have none after the update\.
* A job\'s output shows a task result\'s message with its line breaks when you click its line\, such as a failed task\'s <code>\"msg\"\: \"first\\nsecond\"</code>\; another click shows it as one line again\.
* A job\'s output shows task results in their colours\, as the results\' badges do\: ok green\, changed amber\, failed red\, unreachable dark red\, skipped blue and ignored teal\; warnings amber and errors red\. The recap colours each count above 0 and each host by its worst result\. Jobs that already ran show their colours too\.
* A worker runs several playbook jobs\, project syncs and inventory syncs at the same time\; before\, one long job held up all others\. How many follows the machine \(one per 2 CPUs\, fewer if it\'s short of RAM\) and can be changed under Topology\, Workers\, or with <code>GLODRIK\_WORKER\_PARALLEL\_JOBS</code>\. Library jobs keep slots of their own and no longer hold up other jobs\.
* An SSH key that has a passphrase can\'t be saved in a credential without it\.
* Environment credentials can have the connection of the <code>glodrik\.platform</code> collection\, such as <code>GLODRIK\_URL</code> and <code>GLODRIK\_TOKEN</code>\, so a job can configure Glodrik\. The other <code>GLODRIK\_</code> variables are still refused\.
* Hosts\, groups and inventories may set <code>ansible\_connection\: local</code>\, from a source or by hand\; such a host runs in the execution environment\. Other values of Glodrik\'s connection variables are still refused\.
* Inventories\, groups and hosts can set <code>ansible\_connection</code> to <code>ssh</code>\, <code>psrp</code> or <code>winrm</code>\, and Ansible\'s variables for these connections except logins\.
* Inventory syncs render addresses and ports that are templates of the host\'s own variables\, such as <code>ansible\_host\: \"\{\{ qemu\_vm\_ip \}\}\"</code> with <code>qemu\_vm\_ip</code> in <code>host\_vars</code>\, as Ansible does on the command line\; before\, such an address was left out with a warning\. One that can\'t be rendered\, such as one with an undefined variable\, is still left out\, with the reason in the sync\'s output\.
* Jobs of the same template run one after another unless the template has \"Allow simultaneous jobs\"\, also with several workers\.
* Machine credentials have a platform\, Unix or Windows\, and optional connection settings such as the login method\, protocol and port\. Variables of inventories\, groups and hosts win over them\.
* Machine credentials take SSH keys with a passphrase\, as source control credentials do\. If the passphrase is wrong\, the job gets a warning that names the credential\, and only the hosts that need the key fail\.
* Organizations and teams have a default execution environment \(Organization\, Defaults\)\. Templates no longer need one of their own\; without one they run in their team\'s default\, else the organization\'s\, else Glodrik\'s management EE\. Changing a default applies to the next job of every template that uses it\. Existing templates keep theirs\.
* READMEs show like on GitHub\, as far as they can without HTML or images from elsewhere\, with tables with or without outer pipes\, nested lists\, indented code and <code>\:emoji\:</code> shortcodes\; badges and images show their alt text\, HTML tags are dropped\.
* The Library is the first entry of a new organization\'s Galaxy servers\, and existing organizations get it in front of theirs\; project syncs and CLI test runs install from it with a token of their own that sees what the project\'s owner may use\.
* The backend and the worker use OpenTelemetry 1\.46 \(instrumentations 0\.67b1\)\. Python\'s logging goes to OTLP through the new package <code>opentelemetry\-instrumentation\-logging</code>\, and Glodrik no longer uses the modules OpenTelemetry deprecated in 1\.46\. What is exported doesn\'t change\.
* The credential type \"Galaxy / Automation Hub\" is now called \"Galaxy / Automation Hub / Library\"\, as it\'s also the one for another Glodrik\'s Library\.
* The defaults for Library jobs and the versions they import at once follow the worker\'s RAM as well as its CPUs\.
* The installer also sets up gateways \(inventory group <code>glodrik\_gateways</code>\)\, with Glodrik\'s user CA and port 2222 open only for Glodrik\'s machine\. It registers them in Glodrik \(<code>glodrik\_gateway\_register</code>\)\, and stops for a gateway on Glodrik\'s own machine\, which Glodrik\'s containers can\'t reach\.
* The installer updates the database also when only its version is behind\, for example after restoring a backup\.
* The installer\'s <code>inventory\.yml\.example</code> has the common settings \(name\, port\, user\, image registries\) and a gateway to uncomment\.
* The management execution environment has <code>pypsrp</code> and <code>pywinrm</code>\. Your own execution environments need them for Windows hosts over WinRM\.
* The organization\'s tab \"Default credentials\" is now called \"Defaults\"\.
* The page of a running job shows \"Live updates\"\, as the other pages do\. A click pauses its output\, status and results\, another catches up\.
* The settings page has the largest Library upload \(<code>GLODRIK\_LIBRARY\_MAX\_MB</code>\, default 100\)\; <code>GLODRIK\_LIBRARY\_DIR</code> is where the tarballs are kept\. The Podman installer adds the volume <code>glodrik\-library</code>\.
* Updated the backend\'s Python packages\: fastapi 0\.165\.1 → 0\.168\.0\, idna 3\.21 → 3\.22\, opentelemetry\-api 1\.45\.3 → 1\.46\.1\, opentelemetry\-exporter\-http\-transport 0\.66b3 → 0\.67b1\, opentelemetry\-exporter\-otlp\-common 0\.66b3 → 0\.67b1\, opentelemetry\-exporter\-otlp\-proto\-common 1\.45\.3 → 1\.46\.1\, opentelemetry\-exporter\-otlp\-proto\-http 1\.45\.3 → 1\.46\.1\, opentelemetry\-instrumentation 0\.66b3 → 0\.67b1\, opentelemetry\-instrumentation\-asgi 0\.66b3 → 0\.67b1\, opentelemetry\-instrumentation\-fastapi 0\.66b3 → 0\.67b1\, opentelemetry\-instrumentation\-logging 0\.67b1 \(new\)\, opentelemetry\-instrumentation\-system\-metrics 0\.66b3 → 0\.67b1\, opentelemetry\-proto 1\.45\.3 → 1\.46\.1\, opentelemetry\-sdk 1\.45\.3 → 1\.46\.1\, opentelemetry\-semantic\-conventions 0\.66b3 → 0\.67b1\, opentelemetry\-util\-http 0\.66b3 → 0\.67b1\, protobuf 7\.36\.2 → 7\.37\.0\, psycopg 3\.3\.9 → 3\.3\.10\, psycopg\-binary 3\.3\.9 → 3\.3\.10\, sqlalchemy 2\.1\.9 → 2\.1\.10\, uvicorn 0\.55\.0 → 0\.56\.0\.
* Updated the management execution environment\'s Python packages\: boto3 1\.44\.18 → 1\.44\.22\, pypsrp 0\.9\.1 \(new\)\, pywinrm 0\.5\.0 \(new\)\.
* Updated the management execution environment\'s collections\: checkmk\.general 8\.6\.1 → 8\.6\.2\.
* Updated the web UI\'s packages\: \@fontsource\-variable/inter 5\.3\.0 → 5\.3\.1\, \@fontsource\-variable/jetbrains\-mono 5\.3\.0 → 5\.3\.1\, gemoji 8\.1\.0 \(new\)\, react\-router 8\.5\.3 → 8\.5\.4\.
* Updated the worker\'s Python packages\: idna 3\.21 → 3\.22\, opentelemetry\-api 1\.45\.3 → 1\.46\.1\, opentelemetry\-exporter\-http\-transport 0\.66b3 → 0\.67b1\, opentelemetry\-exporter\-otlp\-common 0\.66b3 → 0\.67b1\, opentelemetry\-exporter\-otlp\-proto\-common 1\.45\.3 → 1\.46\.1\, opentelemetry\-exporter\-otlp\-proto\-http 1\.45\.3 → 1\.46\.1\, opentelemetry\-instrumentation 0\.66b3 → 0\.67b1\, opentelemetry\-instrumentation\-logging 0\.67b1 \(new\)\, opentelemetry\-instrumentation\-system\-metrics 0\.66b3 → 0\.67b1\, opentelemetry\-proto 1\.45\.3 → 1\.46\.1\, opentelemetry\-sdk 1\.45\.3 → 1\.46\.1\, opentelemetry\-semantic\-conventions 0\.66b3 → 0\.67b1\, protobuf 7\.36\.2 → 7\.37\.0\.
* Workers run Library jobs beside their other jobs\, several at a time \(<code>GLODRIK\_WORKER\_LIBRARY\_JOBS</code>\)\, and each downloads and imports several versions at once \(<code>GLODRIK\_WORKER\_LIBRARY\_THREADS</code>\)\; both default to what the worker\'s CPUs allow and can be set per worker in Topology\, where the environment variables win\.

<a id="breaking-changes--porting-guide"></a>
### Breaking Changes / Porting Guide

* A launch\, relaunch or schedule changes only what the template prompts for\, and the API refuses anything else\. This includes the limit and extra variables\, which any launch could set before\. Templates whose schedules set a limit or extra variables get those prompts\. With a survey\, extra variables at launch need the prompt instead of edit on the template\.
* A template\'s limit is required and never empty\; <code>all</code> runs on every host\. Templates without one get <code>all</code>\.
* Glodrik\'s database runs on PostgreSQL 19 instead of 18\. PostgreSQL 19 can\'t open an 18 database\, so before updating a Podman install\, save the database with <code>pg\_dump</code> and put it back afterwards\, as the install guide\'s \"Update\" section describes\; without that\, <code>glodrik\-postgres</code> doesn\'t start after the update\.
* The Podman install is an Ansible playbook now \(<code>install/podman/playbook\.yml</code>\)\, run from any machine with <code>ansible\-core</code> over SSH or on the Glodrik machine itself\; <code>setup\.sh</code> is gone\. It also creates the user <code>glodrik</code>\, enables lingering and opens port 8443\. An install made with <code>setup\.sh</code> is updated by the playbook as it is\, with its secrets and data\. See the install guide\.
* The installer comes as a tarball with each release \(<code>glodrik\-installer\-\<version\>\.tar\.gz</code>\)\, instead of a git checkout\, and installs that release\'s images instead of <code>latest</code>\; nginx is pinned to version 1\. Its <code>images\.txt</code> lists the images to mirror into a registry without internet access\. An installer older than the installed Glodrik stops before it changes anything\.
* The worker\'s container needs other settings\, which the Podman install\'s Quadlet has \(SELinux type <code>container\_engine\_t</code>\, <code>unmask\=ALL</code>\, <code>/dev/net/tun</code>\, the volume <code>glodrik\-worker</code>\)\. Its images are in that volume\, not on the host\; an image built on the host goes in with <code>podman save IMAGE \| podman exec \-i glodrik\-worker podman load</code>\. The installer moves the projects\' clones from <code>\~/\.local/share/glodrik/projects</code> into the volume and leaves the old directory as <code>projects\.moved</code>\, which can then be removed\. Glodrik no longer needs <code>podman\.socket</code>\.

<a id="security-fixes"></a>
### Security Fixes

* A Galaxy remote source with a credential syncs from the credential\'s server and has no URL of its own\. Before\, it used its own URL\, so whoever could use a Galaxy credential could send its token to another server\. Existing sources with a credential now sync from the credential\'s server\.
* The worker no longer uses the host\'s podman socket\. It starts the jobs\' containers with its own rootless podman\, inside its container\, so whoever takes over the worker can no longer control the other services\' containers or read the secret key\.

<a id="bugfixes-2"></a>
### Bugfixes

* The demo templates failed with \"needs ssh\_private\_key or password\"\, as the demo credential had neither\. It gets a random password now\; run <code>python \-m glodrik\_api demo\-data</code> again to repair demo data loaded before\.
* When podman can\'t start a job\'s\, a sync\'s or a Library job\'s container\, the error shows podman\'s own message\, such as a missing image or a registry it can\'t reach\, instead of only its exit status\.
* Workers pull the connection broker\'s and the management EE\'s images again when they are missing\, for example after <code>podman image prune \-a</code>\; before\, every job and sync failed with podman exit status 125\.

<a id="v0-1-0"></a>
## v0\.1\.0

<a id="release-summary-2"></a>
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

<a id="minor-changes-3"></a>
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

<a id="security-fixes-1"></a>
### Security Fixes

* An inline vaulted value \(<code>\!vault</code>\) directly followed by a key that starts with the letters a to f\, such as <code>db\_user\:</code>\, wasn\'t decrypted for masking\, so a playbook could print it unmasked\; such values also counted as values that don\'t open with the vault credentials\.

<a id="bugfixes-3"></a>
### Bugfixes

* Jobs whose hosts come from an inventory source and connect through a gateway no longer fail with \"destinations not in the job\'s inventory\" when the certificate is requested\.
* Jobs whose playbooks use roles from collections installed by the project\'s requirements files no longer fail with \"could not list the play\'s hosts\" and \"the role \.\.\. was not found\"\.
* The Documentation links \(sign\-in page\, footer\, help menu\, About page\) open [https\://docs\.glodrik\.com/](https\://docs\.glodrik\.com/) instead of the repository\'s README\.
* The sign\-in artwork\'s connector lines stay aligned with the anvil whatever the window\'s size\.
* The topology\'s performance graphs show small percentages as they are \(0\.05 \%\) instead of 0\.0 \%\, on the axis and in the tooltip\.
* The warning about vaulted values that don\'t open with a job\'s or inventory sync\'s vault credentials names the files they\'re in\. It no longer counts examples outside YAML and JSON files \(such as a plugin\'s documentation\)\, nor the test data and docs of collections and roles installed from the requirements files\.
