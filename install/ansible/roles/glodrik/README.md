<!-- DOCSIBLE START -->


# 📃 Role documentation - glodrik

Brief documentation of role **glodrik**.



Installs or updates Glodrik on one machine with rootless Podman or Docker


| Role information                | Value           |
|--------------------- |-----------------|
| Last dev update      | 2026-12-28 |
| Last release         | 2026-12-20 |
| README update        | 2026-12-28 |
| Version              | 0.2.2 |
| Category             | Ansible |
| Sub category         | Installation |
| Git Repository       | https://github.com/glodrik-forge/glodrik |




<details>
<summary><b>🧩 Argument Specifications in meta/argument_specs</b></summary>

### Key: main 
**Description**: ['Installs or updates Glodrik on one machine with rootless Podman or Docker']


  - **glodrik_container_engine**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container engine that runs Glodrik
  
      - **Choices**: 
    
          - podman
    
          - docker
    
  
  
  

  - **glodrik_user**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Dedicated Linux account for running Glodrik
  
  
  

  - **glodrik_uid**
    - **Required**: True
    - **Type**: str
    - **Default**: none
    - **Description**: User ID of the Glodrik account
  
  
  

  - **glodrik_first_subuid**
    - **Required**: False
    - **Type**: int
    - **Default**: none
    - **Description**: First user ID of the account's containers (Docker only)
  
  
  

  - **glodrik_name**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Hostname or IPv4 address for Glodrik
  
  
  

  - **glodrik_pull**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Download container images (false uses images already on the host)
  
  
  

  - **glodrik_admin_password**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Initial admin password (at least 12 characters)
  
  
  

  - **glodrik_port**
    - **Required**: False
    - **Type**: int
    - **Default**: none
    - **Description**: HTTPS port for Glodrik
  
  
  

  - **glodrik_update_only**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Only update an installed machine
  
  
  

  - **glodrik_url**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Public URL users open to reach Glodrik
  
  
  

  - **glodrik_proxy_trusted**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Load balancers in front of Glodrik (addresses or networks) whose client addresses the proxy uses
  
  
  

  - **glodrik_proxy_protocol**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: The load balancers send the PROXY protocol instead of X-Forwarded-For
  
  
  

  - **glodrik_host_request_port**
    - **Required**: False
    - **Type**: int
    - **Default**: none
    - **Description**: HTTPS port for host requests (0 for none)
  
  
  

  - **glodrik_host_request_sources**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Addresses that may connect to the host request port
  
  
  

  - **glodrik_host_request_url**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Address hosts send their requests to
  
  
  

  - **glodrik_worker_port**
    - **Required**: False
    - **Type**: int
    - **Default**: none
    - **Description**: HTTPS port for workers on other machines (0 for none)
  
  
  

  - **glodrik_worker_sources**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Addresses that may connect to the worker port
  
  
  

  - **glodrik_worker_api_url**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Address the machines in glodrik_workers reach the worker port by
  
  
  

  - **glodrik_worker_zone**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Worker zone of this machine's worker
  
  
  

  - **glodrik_database_url**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: External PostgreSQL database
  
  
  

  - **glodrik_database_ca**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: CA certificates for the external PostgreSQL database
  
  
  

  - **glodrik_valkey_url**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: External Valkey or Sentinels
  
  
  

  - **glodrik_library_dir**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Directory for the Library's collections
  
  
  

  - **glodrik_local_names**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Names the worker's jobs reach on this machine
  
  
  

  - **glodrik_trusted_certificates**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Certificates the worker's jobs trust for Glodrik's own address
  
  
  

  - **glodrik_library_s3_bucket**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: S3-compatible bucket for the Library's collections
  
  
  

  - **glodrik_library_s3_endpoint**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Address of the S3 server
  
  
  

  - **glodrik_library_s3_region**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Region of the bucket
  
  
  

  - **glodrik_library_s3_prefix**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Prefix of the Library's files in the bucket
  
  
  

  - **glodrik_library_s3_access_key**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Access key for the bucket
  
  
  

  - **glodrik_library_s3_secret_key**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Secret key for the bucket
  
  
  

  - **glodrik_library_s3_ca**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: CA certificates for the S3 server
  
  
  

  - **glodrik_secrets_driver**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Podman secret storage driver (Podman only)
  
  
  

  - **glodrik_secrets_driver_opts**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Options for the selected secret storage driver (Podman only)
  
  
  

  - **glodrik_image_auth_file**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Registry credentials file for installer image downloads
  
  
  

  - **glodrik_image_ghcr_registry**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Registry and repository prefix for Glodrik images
  
  
  

  - **glodrik_image_hummingbird_registry**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Registry and repository prefix for PostgreSQL, Valkey and nginx images
  
  
  

  - **glodrik_version**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Version of Glodrik's images
  
  
  

  - **glodrik_image_postgresql**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: PostgreSQL database image
  
  
  

  - **glodrik_image_valkey**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Valkey job queue image
  
  
  

  - **glodrik_image_debug**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Troubleshooting image for glodrikctl debug
  
  
  

  - **glodrik_images**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Container images to download on the Glodrik host
  
  
  

  - **glodrik_image_broker**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: SSH connection broker image for jobs
  
  
  

  - **glodrik_image_management_ee**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Default execution environment image for sync jobs
  
  
  

  - **glodrik_images_worker**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Container images to download for the worker
  
  
  

  - **glodrik_container_networks**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Container networks for Glodrik services (Podman only)
  
  
  

  - **glodrik_container_volumes**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Persistent storage volumes for Glodrik services (Podman only)
  
  
  

  - **glodrik_container_volumes_recreate**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Remove changed or unlisted storage volumes and their data (Podman only)
  
  
  

  - **glodrik_containers**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Container settings for Glodrik services
  
  
  

  - **glodrik_compose**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Compose project of Glodrik (Docker only)
  
  
  

  - **glodrik_app_hosts**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Machines that run Glodrik
  
  
  

  - **glodrik_database_host**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Machine with the installer's PostgreSQL, if it is one of its own
  
  
  

  - **glodrik_hosts_all**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Machines of the installation, with the database's
  
  
  

  - **glodrik_multi_host**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The installation is on several machines
  
  
  

  - **glodrik_ha**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Several machines run Glodrik
  
  
  

  - **glodrik_runs_app**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: This machine runs Glodrik
  
  
  

  - **glodrik_worker_hosts**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Machines that run only a worker
  
  
  

  - **glodrik_runs_worker_only**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: This machine runs only a worker
  
  
  

  - **glodrik_remote_workers**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Workers on other machines connect to Glodrik
  
  
  

  - **glodrik_internal_tls**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Connections between the machines use the installer's CA
  
  
  

  - **glodrik_valkey_tls**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The installer's Valkey talks TLS to other machines
  
  
  

  - **glodrik_valkey_worker_port**
    - **Required**: False
    - **Type**: int
    - **Default**: none
    - **Description**: Valkey's TLS port for workers on other machines, with one Glodrik machine
  
  
  

  - **glodrik_worker_addresses**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Addresses of the machines in glodrik_workers
  
  
  

  - **glodrik_runs_postgres**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: This machine runs the installer's PostgreSQL
  
  
  

  - **glodrik_runs_valkey**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: This machine runs the installer's Valkey
  
  
  

  - **glodrik_sentinel_hosts**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Machines with a Sentinel
  
  
  

  - **glodrik_runs_sentinel**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: This machine runs a Sentinel
  
  
  

  - **glodrik_sentinel_quorum**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Sentinels that must agree that the primary is down
  
  
  

  - **glodrik_names**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Names the machines reach each other by, from their glodrik_name
  
  
  

  - **glodrik_named_hosts**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Machines with a name in glodrik_names
  
  
  

  - **glodrik_peer_addresses**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Addresses of the machines, which may connect to the database, Valkey and the Sentinels
  
  
  

  - **glodrik_host_containers**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Containers on this machine
  
  
  

  - **glodrik_host_container_settings**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Settings of the containers on this machine
  
  
  

  - **glodrik_backend_services**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The database and job queue on this machine, in start order
  
  
  

  - **glodrik_compose_backend_services**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Services of the database and job queue on this machine (Docker only)
  
  
  

  - **glodrik_local_backends**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Units of the database and job queue on this machine, which the API needs
  
  
  

  - **glodrik_instance_name**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Name of the API and the worker in the topology
  
  
  

  - **glodrik_own_host**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: This machine's name for its own containers
  
  
  

  - **glodrik_machine_hosts**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The other machines' names with their addresses, and this machine's own, for its containers
  
  
  

  - **glodrik_machine_add_hosts**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: glodrik_machine_hosts as the containers' AddHost and extra_hosts
  
  
  

  - **glodrik_peer_network**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Network to the other machines
  
  
  

  - **glodrik_internal_dir**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Directory with the certificates between the machines
  
  
  

  - **glodrik_internal_ca_volumes**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: The internal CA's certificate in the containers
  
  
  

  - **glodrik_internal_tls_volumes**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The internal CA's and this machine's certificates in the containers
  
  
  

  - **glodrik_compose_internal_ca_volumes**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: The internal CA's certificate in the containers (Docker only)
  
  
  

  - **glodrik_compose_internal_tls_volumes**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The internal CA's and this machine's certificates in the containers (Docker only)
  
  
  

  - **glodrik_api_task_volumes**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The internal CA's certificate for the API's one-off containers (Podman only)
  
  
  

  - **glodrik_library_dir_owner**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Owner of glodrik_library_dir on the machine
  
  
  

  - **glodrik_library_volume**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The Library's storage in the API container
  
  
  

  - **glodrik_postgres_tls_command**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: PostgreSQL with TLS, for the other machines
  
  
  

  - **glodrik_sentinel_command**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: How the Sentinel container starts
  
  
  

  - **glodrik_compose_api_depends_on**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: What the API waits for (Docker only)
  
  
  

  - **glodrik_compose_host**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Compose project of this machine's containers (Docker only)
  
  
  

  - **glodrik_compose_services**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Services of this machine (Docker only)
  
  
  

  - **glodrik_compose_secrets_used**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Secrets of this machine's services (Docker only)
  
  
  

  - **glodrik_shared_files**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Files that all machines share, from the first one
  
  
  

  - **glodrik_shared_dirs**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Directories of the files that this machine shares with the others
  
  
  

  - **glodrik_host_images**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container images of this machine
  
  
  

  - **glodrik_worker_only_images**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container images of a machine that runs only a worker
  
  
  

  - **glodrik_app_only_keys**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Keys and their directories that only the Glodrik and database machines keep
  
  
  

  - **glodrik_host_shared_files**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Files that this machine shares with the others
  
  
  

  - **glodrik_sentinel_cli**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: valkey-cli in the Sentinel container, reading AUTH and its commands from stdin
  
  
  

  - **glodrik_valkey_cli_local**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: valkey-cli in the Valkey container, reading AUTH and its commands from stdin
  
  
  

  - **glodrik_valkey_cli**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: valkey-cli with TLS, in the container
  
  
  

  - **glodrik_valkey_tls_settings**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: TLS settings of Valkey and the Sentinels between the machines
  
  
  

  - **glodrik_worker_only_secrets**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Secrets of a machine that runs only a worker
  
  
  

  - **glodrik_backend_secrets**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Secrets of a machine that runs only the database, a Sentinel or a worker
  
  
  

  - **glodrik_schema_newer_message**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: What alembic says about a database that a newer release updated
  
  
  

  - **glodrik_update_check_command**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The API's check that the other machines run a release this one works beside
  
  
  

  - **glodrik_app_services**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Glodrik service shutdown order
  
  
  

  - **glodrik_host_services**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Glodrik services of this machine in shutdown order
  
  
  

  - **glodrik_maintenance_flag**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: File that makes the proxy show the maintenance page
  
  
  

  - **glodrik_update_flag**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: File that keeps an update pending until a run finishes it
  
  
  

  - **glodrik_url_host**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Host name of glodrik_url
  
  
  

  - **glodrik_host_request_listener**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The host request port's firewall entry
  
  
  

  - **glodrik_worker_listener**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The worker port's firewall entry
  
  
  

  - **glodrik_web_ports**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Ports the proxy opens, with the addresses that may connect
  
  
  

  - **glodrik_internal_ports**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Ports of the database, Valkey and the Sentinel for the other machines
  
  
  

  - **glodrik_ports**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Ports to open on this machine
  
  
  

  - **glodrik_proxy_ports**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Ports the proxy listens on
  
  
  

  - **glodrik_home**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Home directory of the Glodrik account
  
  
  

  - **glodrik_environment**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Environment for the container engine and systemd as the Glodrik account
  
  
  

  - **glodrik_tls_subject_alt_name**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Hostnames or IP addresses on the generated HTTPS certificate
  
  
  

  - **glodrik_tls_names**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Names on the generated HTTPS certificate
  
  
  

  - **glodrik_internal_subject_alt_name**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: This machine's name or IP address on its certificate between the machines
  
  
  

  - **glodrik_network_names**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Names of Glodrik’s container networks
  
  
  

  - **glodrik_api_container**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container settings for the Glodrik API
  
  
  

  - **glodrik_worker_container**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container settings for the Glodrik worker
  
  
  

  - **glodrik_valkey_container**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container settings for Valkey
  
  
  

  - **glodrik_api_networks**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Names of the networks used by the Glodrik API
  
  
  

  - **glodrik_registry_logins**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Saved registry logins of the Glodrik account by container engine
  
  
  

  - **glodrik_secrets_dir**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Directory with the secrets (Docker only)
  
  
  

  - **glodrik_docker_secret_users**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: User IDs in the containers that read a secret, if not 65532 (Docker only)
  
  
  

  - **glodrik_compose_app_services**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Glodrik services of the Compose project in shutdown order (Docker only)
  
  
  

  - **glodrik_compose_host_services**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Glodrik services of this machine's Compose project in shutdown order (Docker only)
  
  
  

  - **glodrik_api_secrets**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Environment settings of the API with its secret files (Docker only)
  
  
  

  - **glodrik_worker_secrets**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Environment settings of the worker with its secret files (Docker only)
  
  
  

  - **glodrik_admin_environment**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Environment settings used to create the initial admin account
  
  
  

  - **glodrik_machines**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The installation's machines, saved for updates of one of them
  
  
  

  - **glodrik_settings_skipped**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Variables that aren't saved for updates
  
  
  

  - **glodrik_settings_secret**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Variables with secrets, which an update reads from the installation's
  
  
  

  - **glodrik_settings_versioned**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Variables that follow the release
  
  
  

  - **glodrik_register_host**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Glodrik machine that the installation's machines are registered on
  
  
  

  - **glodrik_register_engine**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container engine of glodrik_register_host
  
  
  

  - **glodrik_register_user**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Glodrik account on glodrik_register_host
  
  
  

  - **glodrik_register_command**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Command that registers the installation's machines, for the topology and updates from the UI
  
  
  

  - **glodrik_registered_machines**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The installation's machines with their gateways, as Glodrik shows them
  
  
  

  - **glodrik_gateway_versioned**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Variables of the gateways that follow the release
  
  
  



</details>


## Requirements


None.

## Role Variables

Description of all variables.

### Defaults

Available variables are listed below, along with default values.

**Variables in defaults/main.yml can be overriden on host and group base!**



#### File: defaults/main.yml

| Variable     | Required     | Type       | Default        | Choices    | Comments       |
|--------------|--------------|-------------|-------------|-------------|-------------|
| [glodrik_container_engine](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L10)   |  false  | str   | `podman`  | `podman, docker`  |  Container engine that runs Glodrik |
| [glodrik_user](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L14)   |  false  | str   | `glodrik`  | `None`  |  Dedicated Linux account for running Glodrik |
| [glodrik_uid](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L19)   |  true  | str   | `{{ undef(hint='Set glodrik_uid to the user ID of glodrik_user.') }}`  | `None`  |  User ID of the Glodrik account |
| [glodrik_first_subuid](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L24)   |  false  | int   | `0`  | `None`  |  First user ID of the account's containers (Docker only) |
| [glodrik_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L28)   |  false  | str   | `{{ inventory_hostname }}`  | `None`  |  Hostname or IPv4 address for Glodrik |
| [glodrik_pull](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L32)   |  false  | bool   | `True`  | `None`  |  Download container images (false uses images already on the host) |
| [glodrik_admin_password](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L37)   |  false  | str   | `{{ lookup('ansible.builtin.env', 'GLODRIK_ADMIN_PASSWORD') }}`  | `None`  |  Initial admin password (at least 12 characters) |
| [glodrik_port](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L41)   |  false  | int   | `8443`  | `None`  |  HTTPS port for Glodrik |
| [glodrik_update_only](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L46)   |  false  | bool   | `False`  | `None`  |  Only update an installed machine |
| [glodrik_url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L50)   |  false  | str   | `https://{{ glodrik_name }}:{{ glodrik_port }}`  | `None`  |  Public URL users open to reach Glodrik |
| [glodrik_proxy_trusted](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L54)   |  false  | list   | `[]`  | `None`  |  Load balancers in front of Glodrik (addresses or networks) whose client addresses the proxy uses |
| [glodrik_proxy_protocol](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L58)   |  false  | bool   | `False`  | `None`  |  The load balancers send the PROXY protocol instead of X-Forwarded-For |
| [glodrik_host_request_port](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L66)   |  false  | int   | `0`  | `None`  |  HTTPS port for host requests (0 for none) |
| [glodrik_host_request_sources](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L71)   |  false  | list   | `[]`  | `None`  |  Addresses that may connect to the host request port |
| [glodrik_host_request_url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L76)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Address hosts send their requests to |
| [glodrik_worker_port](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L85)   |  false  | int   | `0`  | `None`  |  HTTPS port for workers on other machines (0 for none) |
| [glodrik_worker_sources](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L91)   |  false  | str   | `{{ glodrik_worker_addresses }}`  | `None`  |  Addresses that may connect to the worker port |
| [glodrik_worker_api_url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L97)   |  false  | str   | ``  | `None`  |  Address the machines in glodrik_workers reach the worker port by |
| [glodrik_worker_zone](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L103)   |  false  | str   | ``  | `None`  |  Worker zone of this machine's worker |
| [glodrik_database_url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L114)   |  false  | str   | ``  | `None`  |  External PostgreSQL database |
| [glodrik_database_ca](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L119)   |  false  | str   | ``  | `None`  |  CA certificates for the external PostgreSQL database |
| [glodrik_valkey_url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L128)   |  false  | str   | ``  | `None`  |  External Valkey or Sentinels |
| [glodrik_library_dir](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L137)   |  false  | str   | ``  | `None`  |  Directory for the Library's collections |
| [glodrik_local_names](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L144)   |  false  | list   | `[]`  | `None`  |  Names the worker's jobs reach on this machine |
| [glodrik_local_names.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L144)   |  false  | str   | `{{ glodrik_url_host if glodrik_url_host == glodrik_name and glodrik_url_host is not ansible.builtin.match('^[0-9.]+$¦.*:') else '' }}`  | `None`  |  Names the worker's jobs reach on this machine |
| [glodrik_trusted_certificates](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L154)   |  false  | str   | `{{ glodrik_home }}/.config/glodrik/tls/tls.crt`  | `None`  |  Certificates the worker's jobs trust for Glodrik's own address |
| [glodrik_library_s3_bucket](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L159)   |  false  | str   | ``  | `None`  |  S3-compatible bucket for the Library's collections |
| [glodrik_library_s3_endpoint](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L164)   |  false  | str   | ``  | `None`  |  Address of the S3 server |
| [glodrik_library_s3_region](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L168)   |  false  | str   | ``  | `None`  |  Region of the bucket |
| [glodrik_library_s3_prefix](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L172)   |  false  | str   | ``  | `None`  |  Prefix of the Library's files in the bucket |
| [glodrik_library_s3_access_key](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L177)   |  false  | str   | ``  | `None`  |  Access key for the bucket |
| [glodrik_library_s3_secret_key](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L181)   |  false  | str   | ``  | `None`  |  Secret key for the bucket |
| [glodrik_library_s3_ca](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L186)   |  false  | str   | ``  | `None`  |  CA certificates for the S3 server |
| [glodrik_secrets_driver](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L191)   |  false  | str   | ``  | `None`  |  Podman secret storage driver (Podman only) |
| [glodrik_secrets_driver_opts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L195)   |  false  | dict   | `{}`  | `None`  |  Options for the selected secret storage driver (Podman only) |
| [glodrik_image_auth_file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L200)   |  false  | str   | ``  | `None`  |  Registry credentials file for installer image downloads |
| [glodrik_image_ghcr_registry](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L204)   |  false  | str   | `ghcr.io/glodrik-forge`  | `None`  |  Registry and repository prefix for Glodrik images |
| [glodrik_image_hummingbird_registry](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L208)   |  false  | str   | `quay.io/hummingbird`  | `None`  |  Registry and repository prefix for PostgreSQL, Valkey and nginx images |
| [glodrik_version](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L213)   |  false  | str   | `{{ lookup('ansible.builtin.file', playbook_dir ~ '/VERSION') }}`  | `None`  |  Version of Glodrik's images |
| [glodrik_image_postgresql](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L217)   |  false  | str   | `{{ glodrik_image_hummingbird_registry }}/postgresql:19`  | `None`  |  PostgreSQL database image |
| [glodrik_image_valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L221)   |  false  | str   | `{{ glodrik_image_hummingbird_registry }}/valkey:9`  | `None`  |  Valkey job queue image |
| [glodrik_image_debug](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L225)   |  false  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-debug:{{ glodrik_version }}`  | `None`  |  Troubleshooting image for glodrikctl debug |
| [glodrik_images](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L229)   |  false  | list   | `[]`  | `None`  |  Container images to download on the Glodrik host |
| [glodrik_images.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L230)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-api:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_images.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L231)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-worker:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_images.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L232)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_images.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L233)   |  None  | str   | `{{ glodrik_image_postgresql }}`  | `None`  |  None |
| [glodrik_images.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L234)   |  None  | str   | `{{ glodrik_image_valkey }}`  | `None`  |  None |
| [glodrik_images.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L235)   |  None  | str   | `{{ glodrik_image_debug }}`  | `None`  |  None |
| [glodrik_image_broker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L239)   |  false  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-broker:{{ glodrik_version }}`  | `None`  |  SSH connection broker image for jobs |
| [glodrik_image_management_ee](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L243)   |  false  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-management-ee:{{ glodrik_version }}`  | `None`  |  Default execution environment image for sync jobs |
| [glodrik_images_worker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L247)   |  false  | list   | `[]`  | `None`  |  Container images to download for the worker |
| [glodrik_images_worker.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L248)   |  None  | str   | `{{ glodrik_image_broker }}`  | `None`  |  None |
| [glodrik_images_worker.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L249)   |  None  | str   | `{{ glodrik_image_management_ee }}`  | `None`  |  None |
| [glodrik_container_networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L254)   |  false  | list   | `[]`  | `None`  |  Container networks for Glodrik services (Podman only) |
| [glodrik_container_networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L255)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.0.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L255)   |  None  | str   | `glodrik-web`  | `None`  |  None |
| [glodrik_container_networks.0.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L256)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L257)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.1.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L257)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_container_networks.1.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L258)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L259)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.2.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L259)   |  None  | str   | `glodrik-db`  | `None`  |  None |
| [glodrik_container_networks.2.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L260)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L261)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.3.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L261)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_container_networks.3.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L262)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L263)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.4.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L263)   |  None  | str   | `glodrik-egress`  | `None`  |  None |
| [glodrik_container_volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L268)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Persistent storage volumes for Glodrik services (Podman only) |
| [glodrik_container_volumes_recreate](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L274)   |  false  | bool   | `False`  | `None`  |  Remove changed or unlisted storage volumes and their data (Podman only) |
| [glodrik_containers](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L284)   |  false  | list   | `[]`  | `None`  |  Container settings for Glodrik services |
| [glodrik_containers.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L285)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L285)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_containers.0.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L286)   |  None  | str   | `Glodrik's database`  | `None`  |  None |
| [glodrik_containers.0.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L287)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L288)   |  None  | str   | `{{ glodrik_image_postgresql }}`  | `None`  |  None |
| [glodrik_containers.0.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L290)   |  None  | str   | `{{ ['glodrik-db.network'] + glodrik_peer_network }}`  | `None`  |  None |
| [glodrik_containers.0.container.PublishPort](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L291)   |  None  | str   | `{{ ['5432:5432'] if glodrik_multi_host else [] }}`  | `None`  |  None |
| [glodrik_containers.0.container.Exec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L292)   |  None  | str   | `{{ [glodrik_postgres_tls_command] if glodrik_multi_host else [] }}`  | `None`  |  None |
| [glodrik_containers.0.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L293)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.0.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L296)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.container.Environment.POSTGRES_USER](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L297)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_containers.0.container.Environment.POSTGRES_DB](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L298)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_containers.0.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L299)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.0.container.HealthCmd](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L303)   |  None  | str   | `pg_isready -q -h 127.0.0.1 -U glodrik -d glodrik`  | `None`  |  None |
| [glodrik_containers.0.container.HealthInterval](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L304)   |  None  | str   | `5s`  | `None`  |  None |
| [glodrik_containers.0.container.HealthStartPeriod](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L305)   |  None  | str   | `60s`  | `None`  |  None |
| [glodrik_containers.0.container.Notify](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L306)   |  None  | str   | `healthy`  | `None`  |  None |
| [glodrik_containers.0.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L307)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.service.TimeoutStartSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L308)   |  None  | int   | `900`  | `None`  |  None |
| [glodrik_containers.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L310)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.1.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L310)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_containers.1.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L311)   |  None  | str   | `Glodrik's job queue`  | `None`  |  None |
| [glodrik_containers.1.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L312)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.1.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L313)   |  None  | str   | `{{ glodrik_image_valkey }}`  | `None`  |  None |
| [glodrik_containers.1.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L316)   |  None  | str   | `{{ ['glodrik-valkey.network'] + (['glodrik-egress.network'] if glodrik_valkey_tls else []) }}`  | `None`  |  None |
| [glodrik_containers.1.container.PublishPort](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L317)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.1.container.AddHost](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L320)   |  None  | str   | `{{ glodrik_machine_add_hosts if glodrik_ha else [] }}`  | `None`  |  None |
| [glodrik_containers.1.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L321)   |  None  | str   | `{{ ['glodrik-valkey.volume:/data:U'] + (glodrik_internal_tls_volumes if glodrik_valkey_tls else []) }}`  | `None`  |  None |
| [glodrik_containers.1.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L324)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.1.container.Exec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L327)   |  None  | str   | `/run/secrets/glodrik-valkey-auth --dir /data --appendonly yes`  | `None`  |  None |
| [glodrik_containers.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L329)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L329)   |  None  | str   | `glodrik-sentinel`  | `None`  |  None |
| [glodrik_containers.2.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L330)   |  None  | str   | `Glodrik's job queue failover (Valkey Sentinel)`  | `None`  |  None |
| [glodrik_containers.2.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L331)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L332)   |  None  | str   | `{{ glodrik_image_valkey }}`  | `None`  |  None |
| [glodrik_containers.2.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L333)   |  None  | str   | `glodrik-egress.network`  | `None`  |  None |
| [glodrik_containers.2.container.PublishPort](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L334)   |  None  | str   | `26379:26379`  | `None`  |  None |
| [glodrik_containers.2.container.AddHost](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L335)   |  None  | str   | `{{ glodrik_machine_add_hosts }}`  | `None`  |  None |
| [glodrik_containers.2.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L336)   |  None  | str   | `{{ ['glodrik-sentinel.volume:/data:U'] + glodrik_internal_tls_volumes }}`  | `None`  |  None |
| [glodrik_containers.2.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L337)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L338)   |  None  | str   | `glodrik-sentinel-conf,uid=65532,gid=65532,mode=0400`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L339)   |  None  | str   | `glodrik-valkey-tls-key,uid=65532,gid=65532,mode=0400`  | `None`  |  None |
| [glodrik_containers.2.container.Entrypoint](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L341)   |  None  | str   | `/usr/bin/bash`  | `None`  |  None |
| [glodrik_containers.2.container.Exec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L342)   |  None  | str   | `-c '{{ glodrik_sentinel_command }}'`  | `None`  |  None |
| [glodrik_containers.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L344)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L344)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_containers.3.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L345)   |  None  | str   | `Glodrik's API`  | `None`  |  None |
| [glodrik_containers.3.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L346)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.unit.Requires](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L347)   |  None  | str   | `{{ glodrik_local_backends ¦ join(' ') }}`  | `None`  |  None |
| [glodrik_containers.3.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L348)   |  None  | str   | `{{ glodrik_local_backends ¦ join(' ') }}`  | `None`  |  None |
| [glodrik_containers.3.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L349)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L350)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-api:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.3.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L351)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.3.container.Network.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L352)   |  None  | str   | `glodrik-api.network`  | `None`  |  None |
| [glodrik_containers.3.container.Network.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L353)   |  None  | str   | `glodrik-db.network`  | `None`  |  None |
| [glodrik_containers.3.container.Network.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L354)   |  None  | str   | `glodrik-valkey.network`  | `None`  |  None |
| [glodrik_containers.3.container.Network.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L355)   |  None  | str   | `glodrik-egress.network`  | `None`  |  None |
| [glodrik_containers.3.container.UserNS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L356)   |  None  | str   | `keep-id:uid=65532,gid=65532`  | `None`  |  None |
| [glodrik_containers.3.container.AddHost](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L357)   |  None  | str   | `{{ glodrik_machine_add_hosts }}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L358)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_URL](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L359)   |  None  | str   | `{{ glodrik_url }}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_API_NAME](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L361)   |  None  | str   | `{{ glodrik_instance_name }}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.PGSSLROOTCERT](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L363)   |  None  | str   | `{{ '/etc/glodrik/database-ca.pem' if glodrik_database_ca ¦ length > 0 else '' }}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_CA_KEY](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L364)   |  None  | str   | `/etc/glodrik/ca/user_ca`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_MANAGEMENT_EE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L365)   |  None  | str   | `{{ glodrik_image_management_ee }}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_DIR](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L366)   |  None  | str   | `/var/lib/glodrik/library`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_S3_BUCKET](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L367)   |  None  | str   | `{{ glodrik_library_s3_bucket }}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_S3_ENDPOINT](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L368)   |  None  | str   | `{{ glodrik_library_s3_endpoint }}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_S3_REGION](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L369)   |  None  | str   | `{{ glodrik_library_s3_region }}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_S3_PREFIX](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L370)   |  None  | str   | `{{ glodrik_library_s3_prefix }}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_S3_CA_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L371)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.AWS_SHARED_CREDENTIALS_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L374)   |  None  | str   | `/run/secrets/glodrik-library-s3-credentials`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_HOST_REQUEST_URL](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L375)   |  None  | str   | `{{ glodrik_host_request_url }}`  | `None`  |  None |
| [glodrik_containers.3.container.Environment.GLODRIK_HOST_REQUEST_SECRET_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L377)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.3.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L379)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.3.container.Secret.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L380)   |  None  | str   | `glodrik-database-url,type=env,target=GLODRIK_DATABASE_URL`  | `None`  |  None |
| [glodrik_containers.3.container.Secret.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L381)   |  None  | str   | `glodrik-valkey-url,type=env,target=GLODRIK_VALKEY_URL`  | `None`  |  None |
| [glodrik_containers.3.container.Secret.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L382)   |  None  | str   | `glodrik-worker-token,type=env,target=GLODRIK_WORKER_TOKEN`  | `None`  |  None |
| [glodrik_containers.3.container.Secret.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L383)   |  None  | str   | `glodrik-secret-key,type=env,target=GLODRIK_SECRET_KEY`  | `None`  |  None |
| [glodrik_containers.3.container.Secret.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L384)   |  None  | str   | `glodrik-library-s3-credentials,uid=65532,gid=65532,mode=0400`  | `None`  |  None |
| [glodrik_containers.3.container.Secret.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L385)   |  None  | str   | `glodrik-host-request-secret,uid=65532,gid=65532,mode=0400`  | `None`  |  None |
| [glodrik_containers.3.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L386)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.3.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L391)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.service.ExecStartPost](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | str   | `-/usr/bin/sync --file-system %h/.local/share/containers/storage`  | `None`  |  None |
| [glodrik_containers.3.service.TimeoutStartSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L396)   |  None  | int   | `900`  | `None`  |  None |
| [glodrik_containers.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L398)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L398)   |  None  | str   | `glodrik-frontend`  | `None`  |  None |
| [glodrik_containers.4.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L399)   |  None  | str   | `Glodrik's web UI`  | `None`  |  None |
| [glodrik_containers.4.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L400)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.unit.Wants](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L401)   |  None  | str   | `glodrik-api.service`  | `None`  |  None |
| [glodrik_containers.4.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L402)   |  None  | str   | `glodrik-api.service`  | `None`  |  None |
| [glodrik_containers.4.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L403)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L404)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.4.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L405)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.4.container.Network.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L406)   |  None  | str   | `glodrik-web.network`  | `None`  |  None |
| [glodrik_containers.4.container.Network.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L407)   |  None  | str   | `glodrik-api.network`  | `None`  |  None |
| [glodrik_containers.4.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L408)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.4.container.Volume.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L409)   |  None  | str   | `%h/.config/glodrik/api-upstream.conf:/etc/nginx/glodrik/api-upstream.conf:ro,z`  | `None`  |  None |
| [glodrik_containers.4.container.Volume.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L410)   |  None  | str   | `%h/.config/glodrik/resolver-glodrik-api.conf:/etc/nginx/glodrik/resolver.conf:ro,z`  | `None`  |  None |
| [glodrik_containers.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L412)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L412)   |  None  | str   | `glodrik-proxy`  | `None`  |  None |
| [glodrik_containers.5.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L413)   |  None  | str   | `Glodrik's reverse proxy (HTTPS)`  | `None`  |  None |
| [glodrik_containers.5.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L414)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.unit.Wants](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L415)   |  None  | str   | `glodrik-frontend.service`  | `None`  |  None |
| [glodrik_containers.5.unit.Requires](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L416)   |  None  | str   | `glodrik-proxy.socket`  | `None`  |  None |
| [glodrik_containers.5.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L417)   |  None  | str   | `glodrik-frontend.service glodrik-proxy.socket`  | `None`  |  None |
| [glodrik_containers.5.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L418)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L420)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.5.container.Entrypoint](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L421)   |  None  | str   | `/usr/sbin/nginx`  | `None`  |  None |
| [glodrik_containers.5.container.Exec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L422)   |  None  | str   | `-e /dev/stderr`  | `None`  |  None |
| [glodrik_containers.5.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L423)   |  None  | str   | `glodrik-web.network`  | `None`  |  None |
| [glodrik_containers.5.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L425)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.NGINX](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L426)   |  None  | str   | `{{ range(3, 3 + 2 * glodrik_proxy_ports ¦ length) ¦ join(';') }};`  | `None`  |  None |
| [glodrik_containers.5.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L428)   |  None  | str   | `glodrik-host-request-header,uid=65532,gid=65532,mode=0400`  | `None`  |  None |
| [glodrik_containers.5.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L429)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.5.container.Volume.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L430)   |  None  | str   | `%h/.config/glodrik/nginx.conf:/etc/nginx/nginx.conf:ro,Z`  | `None`  |  None |
| [glodrik_containers.5.container.Volume.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L431)   |  None  | str   | `%h/.config/glodrik/resolver-glodrik-web.conf:/etc/nginx/glodrik/resolver.conf:ro,z`  | `None`  |  None |
| [glodrik_containers.5.container.Volume.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L432)   |  None  | str   | `%h/.config/glodrik/tls:/etc/nginx/tls:ro,Z`  | `None`  |  None |
| [glodrik_containers.5.container.Volume.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L434)   |  None  | str   | `%t/glodrik:/run/glodrik:ro,z`  | `None`  |  None |
| [glodrik_containers.5.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L435)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.service.ExecStartPre](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L436)   |  None  | str   | `/usr/bin/mkdir -p %t/glodrik`  | `None`  |  None |
| [glodrik_containers.6](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L438)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.6.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L438)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_containers.6.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L439)   |  None  | str   | `Glodrik's worker`  | `None`  |  None |
| [glodrik_containers.6.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L440)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.6.unit.Requires](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L441)   |  None  | str   | `{{ glodrik_local_backends ¦ select('eq', 'glodrik-valkey.service') ¦ join(' ') }}`  | `None`  |  None |
| [glodrik_containers.6.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L442)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.6.unit.Wants](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L445)   |  None  | str   | `{{ 'glodrik-api.service' if glodrik_runs_app else '' }}`  | `None`  |  None |
| [glodrik_containers.6.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L446)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.6.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L447)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-worker:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.6.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L448)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.6.container.Network.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L449)   |  None  | str   | `glodrik-valkey.network`  | `None`  |  None |
| [glodrik_containers.6.container.Network.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L450)   |  None  | str   | `glodrik-egress.network`  | `None`  |  None |
| [glodrik_containers.6.container.AddHost](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L451)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.6.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L454)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.6.container.Environment.GLODRIK_API_URL](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L456)   |  None  | str   | `{{ _glodrik_worker_api if glodrik_runs_worker_only else 'http://glodrik-api:8000' }}`  | `None`  |  None |
| [glodrik_containers.6.container.Environment.GLODRIK_WORKER_NAME](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L457)   |  None  | str   | `{{ glodrik_instance_name }}`  | `None`  |  None |
| [glodrik_containers.6.container.Environment.GLODRIK_WORKER_ZONE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L458)   |  None  | str   | `{{ glodrik_worker_zone }}`  | `None`  |  None |
| [glodrik_containers.6.container.Environment.GLODRIK_BROKER_IMAGE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L459)   |  None  | str   | `{{ glodrik_image_broker }}`  | `None`  |  None |
| [glodrik_containers.6.container.Environment.GLODRIK_MANAGEMENT_EE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L460)   |  None  | str   | `{{ glodrik_image_management_ee }}`  | `None`  |  None |
| [glodrik_containers.6.container.Environment.REGISTRY_AUTH_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L462)   |  None  | str   | `/etc/glodrik/registry-auth.json`  | `None`  |  None |
| [glodrik_containers.6.container.Environment.GLODRIK_TRUSTED_CA](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L463)   |  None  | str   | `/etc/glodrik/trusted-ca.pem`  | `None`  |  None |
| [glodrik_containers.6.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L464)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.6.container.Secret.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L465)   |  None  | str   | `glodrik-valkey-url,type=env,target=GLODRIK_VALKEY_URL`  | `None`  |  None |
| [glodrik_containers.6.container.Secret.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L466)   |  None  | str   | `glodrik-worker-token,type=env,target=GLODRIK_WORKER_TOKEN`  | `None`  |  None |
| [glodrik_containers.6.container.SecurityLabelType](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L470)   |  None  | str   | `container_engine_t`  | `None`  |  None |
| [glodrik_containers.6.container.Unmask](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L471)   |  None  | str   | `ALL`  | `None`  |  None |
| [glodrik_containers.6.container.AddDevice](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L472)   |  None  | str   | `/dev/net/tun`  | `None`  |  None |
| [glodrik_containers.6.container.Tmpfs](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L473)   |  None  | str   | `/run/user/65532:rw,mode=0700,U`  | `None`  |  None |
| [glodrik_containers.6.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L474)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.6.container.StopTimeout](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L480)   |  None  | int   | `300`  | `None`  |  None |
| [glodrik_containers.6.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L481)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.6.service.TimeoutStopSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L482)   |  None  | int   | `330`  | `None`  |  None |
| [glodrik_compose](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L486)   |  false  | dict   | `{}`  | `None`  |  Compose project of Glodrik (Docker only) |
| [glodrik_compose.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L487)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_compose.services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L488)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.postgres](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L489)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.postgres.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L490)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_compose.services.postgres.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L491)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_compose.services.postgres.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L492)   |  None  | str   | `{{ glodrik_image_postgresql }}`  | `None`  |  None |
| [glodrik_compose.services.postgres.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L493)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.postgres.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L494)   |  None  | str   | `{{ ['db'] + (['egress'] if glodrik_multi_host else []) }}`  | `None`  |  None |
| [glodrik_compose.services.postgres.ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L495)   |  None  | str   | `{{ ['5432:5432'] if glodrik_multi_host else [] }}`  | `None`  |  None |
| [glodrik_compose.services.postgres.command](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L496)   |  None  | str   | `{{ glodrik_postgres_tls_command.split() if glodrik_multi_host else ['postgres'] }}`  | `None`  |  None |
| [glodrik_compose.services.postgres.environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L497)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.postgres.environment.POSTGRES_USER](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L498)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_compose.services.postgres.environment.POSTGRES_DB](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L499)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_compose.services.postgres.environment.POSTGRES_PASSWORD_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L500)   |  None  | str   | `/run/secrets/glodrik-postgres-password`  | `None`  |  None |
| [glodrik_compose.services.postgres.environment.PGDATA](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L501)   |  None  | str   | `/var/lib/postgresql/data`  | `None`  |  None |
| [glodrik_compose.services.postgres.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L502)   |  None  | str   | `{{ ['glodrik-postgres-password'] + (['glodrik-postgres-tls-key'] if glodrik_multi_host else []) }}`  | `None`  |  None |
| [glodrik_compose.services.postgres.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L503)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L505)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L506)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L506)   |  None  | str   | `CMD`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L506)   |  None  | str   | `pg_isready`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L506)   |  None  | str   | `-q`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L506)   |  None  | str   | `-h`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L506)   |  None  | str   | `127.0.0.1`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L506)   |  None  | str   | `-U`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.6](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L506)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.7](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L506)   |  None  | str   | `-d`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.8](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L506)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.interval](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L507)   |  None  | str   | `5s`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.start_period](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L508)   |  None  | str   | `60s`  | `None`  |  None |
| [glodrik_compose.services.valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L510)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.valkey.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L511)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_compose.services.valkey.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L512)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_compose.services.valkey.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L513)   |  None  | str   | `{{ glodrik_image_valkey }}`  | `None`  |  None |
| [glodrik_compose.services.valkey.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L514)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.valkey.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L515)   |  None  | str   | `{{ ['valkey'] + (['egress'] if glodrik_valkey_tls else []) }}`  | `None`  |  None |
| [glodrik_compose.services.valkey.ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L516)   |  None  | str   | `{{ glodrik_valkey_container['container']['PublishPort'] }}`  | `None`  |  None |
| [glodrik_compose.services.valkey.extra_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L517)   |  None  | str   | `{{ glodrik_valkey_container['container']['AddHost'] }}`  | `None`  |  None |
| [glodrik_compose.services.valkey.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L518)   |  None  | str   | `{{ ['glodrik-valkey-auth'] + (['glodrik-valkey-tls-key'] if glodrik_valkey_tls else []) }}`  | `None`  |  None |
| [glodrik_compose.services.valkey.command](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L519)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.valkey.command.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L519)   |  None  | str   | `/run/secrets/glodrik-valkey-auth`  | `None`  |  None |
| [glodrik_compose.services.valkey.command.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L519)   |  None  | str   | `--dir`  | `None`  |  None |
| [glodrik_compose.services.valkey.command.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L519)   |  None  | str   | `/data`  | `None`  |  None |
| [glodrik_compose.services.valkey.command.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L519)   |  None  | str   | `--appendonly`  | `None`  |  None |
| [glodrik_compose.services.valkey.command.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L519)   |  None  | str   | `yes`  | `None`  |  None |
| [glodrik_compose.services.valkey.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L520)   |  None  | str   | `{{ ['valkey:/data'] + (glodrik_compose_internal_tls_volumes if glodrik_valkey_tls else []) }}`  | `None`  |  None |
| [glodrik_compose.services.sentinel](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L522)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.sentinel.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L523)   |  None  | str   | `glodrik-sentinel`  | `None`  |  None |
| [glodrik_compose.services.sentinel.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L524)   |  None  | str   | `glodrik-sentinel`  | `None`  |  None |
| [glodrik_compose.services.sentinel.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L525)   |  None  | str   | `{{ glodrik_image_valkey }}`  | `None`  |  None |
| [glodrik_compose.services.sentinel.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L526)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.sentinel.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L527)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.sentinel.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L527)   |  None  | str   | `egress`  | `None`  |  None |
| [glodrik_compose.services.sentinel.ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L528)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.sentinel.ports.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L528)   |  None  | str   | `26379:26379`  | `None`  |  None |
| [glodrik_compose.services.sentinel.extra_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L529)   |  None  | str   | `{{ glodrik_machine_add_hosts }}`  | `None`  |  None |
| [glodrik_compose.services.sentinel.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L530)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.sentinel.secrets.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L530)   |  None  | str   | `glodrik-sentinel-conf`  | `None`  |  None |
| [glodrik_compose.services.sentinel.secrets.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L530)   |  None  | str   | `glodrik-valkey-tls-key`  | `None`  |  None |
| [glodrik_compose.services.sentinel.entrypoint](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L531)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.sentinel.entrypoint.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L531)   |  None  | str   | `/usr/bin/bash`  | `None`  |  None |
| [glodrik_compose.services.sentinel.entrypoint.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L531)   |  None  | str   | `-c`  | `None`  |  None |
| [glodrik_compose.services.sentinel.entrypoint.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L531)   |  None  | str   | `{{ glodrik_sentinel_command }}`  | `None`  |  None |
| [glodrik_compose.services.sentinel.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L532)   |  None  | str   | `{{ ['sentinel:/data'] + glodrik_compose_internal_tls_volumes }}`  | `None`  |  None |
| [glodrik_compose.services.api](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L534)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.api.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L535)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_compose.services.api.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L536)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_compose.services.api.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L537)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-api:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_compose.services.api.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L538)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.api.depends_on](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L539)   |  None  | str   | `{{ glodrik_compose_api_depends_on }}`  | `None`  |  None |
| [glodrik_compose.services.api.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L540)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.api.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L540)   |  None  | str   | `api`  | `None`  |  None |
| [glodrik_compose.services.api.networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L540)   |  None  | str   | `db`  | `None`  |  None |
| [glodrik_compose.services.api.networks.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L540)   |  None  | str   | `valkey`  | `None`  |  None |
| [glodrik_compose.services.api.networks.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L540)   |  None  | str   | `egress`  | `None`  |  None |
| [glodrik_compose.services.api.extra_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L541)   |  None  | str   | `{{ glodrik_api_container['container']['AddHost'] }}`  | `None`  |  None |
| [glodrik_compose.services.api.environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L542)   |  None  | str   | `{{ glodrik_api_container['container']['Environment'] ¦ combine(glodrik_api_secrets) }}`  | `None`  |  None |
| [glodrik_compose.services.api.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L543)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L544)   |  None  | str   | `glodrik-database-url`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L545)   |  None  | str   | `glodrik-valkey-url`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L546)   |  None  | str   | `glodrik-worker-token`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L547)   |  None  | str   | `glodrik-secret-key`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L548)   |  None  | str   | `glodrik-user-ca`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L549)   |  None  | str   | `glodrik-library-s3-credentials`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.6](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L550)   |  None  | str   | `glodrik-host-request-secret`  | `None`  |  None |
| [glodrik_compose.services.api.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L551)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_compose.services.frontend](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L557)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.frontend.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L558)   |  None  | str   | `glodrik-frontend`  | `None`  |  None |
| [glodrik_compose.services.frontend.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L559)   |  None  | str   | `glodrik-frontend`  | `None`  |  None |
| [glodrik_compose.services.frontend.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L560)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_compose.services.frontend.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L561)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.frontend.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L562)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.frontend.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L562)   |  None  | str   | `web`  | `None`  |  None |
| [glodrik_compose.services.frontend.networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L562)   |  None  | str   | `api`  | `None`  |  None |
| [glodrik_compose.services.frontend.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L563)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.frontend.volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L564)   |  None  | str   | `./api-upstream.conf:/etc/nginx/glodrik/api-upstream.conf:ro`  | `None`  |  None |
| [glodrik_compose.services.frontend.volumes.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L565)   |  None  | str   | `./resolver-docker.conf:/etc/nginx/glodrik/resolver.conf:ro`  | `None`  |  None |
| [glodrik_compose.services.proxy](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L567)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.proxy.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L568)   |  None  | str   | `glodrik-proxy`  | `None`  |  None |
| [glodrik_compose.services.proxy.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L569)   |  None  | str   | `glodrik-proxy`  | `None`  |  None |
| [glodrik_compose.services.proxy.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L570)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_compose.services.proxy.entrypoint](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L571)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.proxy.entrypoint.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L571)   |  None  | str   | `/usr/sbin/nginx`  | `None`  |  None |
| [glodrik_compose.services.proxy.entrypoint.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L571)   |  None  | str   | `-e`  | `None`  |  None |
| [glodrik_compose.services.proxy.entrypoint.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L571)   |  None  | str   | `/dev/stderr`  | `None`  |  None |
| [glodrik_compose.services.proxy.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L572)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.proxy.ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L573)   |  None  | str   | `{{ glodrik_proxy_ports ¦ map('string') ¦ map('regex_replace', '^(.*)$', '\1:\1') }}`  | `None`  |  None |
| [glodrik_compose.services.proxy.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L575)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.proxy.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L575)   |  None  | str   | `web`  | `None`  |  None |
| [glodrik_compose.services.proxy.networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L575)   |  None  | str   | `ingress`  | `None`  |  None |
| [glodrik_compose.services.proxy.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L576)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.proxy.secrets.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L576)   |  None  | str   | `glodrik-host-request-header`  | `None`  |  None |
| [glodrik_compose.services.proxy.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L577)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.proxy.volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L578)   |  None  | str   | `./nginx.conf:/etc/nginx/nginx.conf:ro`  | `None`  |  None |
| [glodrik_compose.services.proxy.volumes.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L579)   |  None  | str   | `./resolver-docker.conf:/etc/nginx/glodrik/resolver.conf:ro`  | `None`  |  None |
| [glodrik_compose.services.proxy.volumes.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L580)   |  None  | str   | `./tls:/etc/nginx/tls:ro`  | `None`  |  None |
| [glodrik_compose.services.proxy.volumes.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L581)   |  None  | str   | `/run/user/{{ glodrik_uid }}/glodrik:/run/glodrik:ro`  | `None`  |  None |
| [glodrik_compose.services.worker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L583)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.worker.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L584)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_compose.services.worker.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L585)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_compose.services.worker.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L586)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-worker:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_compose.services.worker.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L587)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.worker.depends_on](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L588)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_compose.services.worker.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L591)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L591)   |  None  | str   | `api`  | `None`  |  None |
| [glodrik_compose.services.worker.networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L591)   |  None  | str   | `valkey`  | `None`  |  None |
| [glodrik_compose.services.worker.networks.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L591)   |  None  | str   | `egress`  | `None`  |  None |
| [glodrik_compose.services.worker.extra_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L592)   |  None  | str   | `{{ glodrik_worker_container['container']['AddHost'] }}`  | `None`  |  None |
| [glodrik_compose.services.worker.environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L593)   |  None  | str   | `{{ glodrik_worker_container['container']['Environment'] ¦ combine(glodrik_worker_secrets) }}`  | `None`  |  None |
| [glodrik_compose.services.worker.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L594)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.secrets.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L594)   |  None  | str   | `glodrik-valkey-url`  | `None`  |  None |
| [glodrik_compose.services.worker.secrets.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L594)   |  None  | str   | `glodrik-worker-token`  | `None`  |  None |
| [glodrik_compose.services.worker.security_opt](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L597)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.security_opt.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L597)   |  None  | str   | `seccomp=./seccomp.json`  | `None`  |  None |
| [glodrik_compose.services.worker.security_opt.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L597)   |  None  | str   | `systempaths=unconfined`  | `None`  |  None |
| [glodrik_compose.services.worker.devices](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L598)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.devices.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L598)   |  None  | str   | `/dev/net/tun`  | `None`  |  None |
| [glodrik_compose.services.worker.tmpfs](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L599)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.tmpfs.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L599)   |  None  | str   | `/run/user/65532:rw,exec,mode=0700,uid=65532,gid=65532`  | `None`  |  None |
| [glodrik_compose.services.worker.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L600)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_compose.services.worker.stop_grace_period](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L605)   |  None  | str   | `5m`  | `None`  |  None |
| [glodrik_compose.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L607)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.web](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L608)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.web.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L608)   |  None  | str   | `glodrik-web`  | `None`  |  None |
| [glodrik_compose.networks.web.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L608)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_compose.networks.api](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L609)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.api.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L609)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_compose.networks.api.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L609)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_compose.networks.db](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L610)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.db.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L610)   |  None  | str   | `glodrik-db`  | `None`  |  None |
| [glodrik_compose.networks.db.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L610)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_compose.networks.valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L611)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.valkey.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L611)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_compose.networks.valkey.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L611)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_compose.networks.egress](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L612)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.egress.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L612)   |  None  | str   | `glodrik-egress`  | `None`  |  None |
| [glodrik_compose.networks.ingress](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L613)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.ingress.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L613)   |  None  | str   | `glodrik-ingress`  | `None`  |  None |
| [glodrik_compose.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L615)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.postgres](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L616)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.postgres.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L616)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_compose.volumes.valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L617)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.valkey.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L617)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_compose.volumes.library](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L618)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.library.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L618)   |  None  | str   | `glodrik-library`  | `None`  |  None |
| [glodrik_compose.volumes.worker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L619)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.worker.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L619)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_compose.volumes.sentinel](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L620)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.sentinel.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L620)   |  None  | str   | `glodrik-sentinel`  | `None`  |  None |
| [glodrik_compose.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L622)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-postgres-password](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L623)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-postgres-password.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L623)   |  None  | str   | `./secrets/glodrik-postgres-password`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-valkey-auth](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L624)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-valkey-auth.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L624)   |  None  | str   | `./secrets/glodrik-valkey-auth`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-database-url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L625)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-database-url.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L625)   |  None  | str   | `./secrets/glodrik-database-url`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-valkey-url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L626)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-valkey-url.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L626)   |  None  | str   | `./secrets/glodrik-valkey-url`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-worker-token](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L627)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-worker-token.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L627)   |  None  | str   | `./secrets/glodrik-worker-token`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-secret-key](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L628)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-secret-key.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L628)   |  None  | str   | `./secrets/glodrik-secret-key`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-library-s3-credentials](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L629)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-library-s3-credentials.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L629)   |  None  | str   | `./secrets/glodrik-library-s3-credentials`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-host-request-secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L630)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-host-request-secret.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L630)   |  None  | str   | `./secrets/glodrik-host-request-secret`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-host-request-header](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L631)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-host-request-header.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L631)   |  None  | str   | `./secrets/glodrik-host-request-header`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-user-ca](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L632)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-user-ca.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L632)   |  None  | str   | `./user_ca`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-valkey-tls-key](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L633)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-valkey-tls-key.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L633)   |  None  | str   | `./secrets/glodrik-valkey-tls-key`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-postgres-tls-key](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L634)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-postgres-tls-key.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L634)   |  None  | str   | `./secrets/glodrik-postgres-tls-key`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-sentinel-conf](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L635)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-sentinel-conf.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L635)   |  None  | str   | `./secrets/glodrik-sentinel-conf`  | `None`  |  None |
<details>
<summary><b>🖇️ Full descriptions for vars in defaults/main.yml</b></summary>
<br>
<b>glodrik_container_engine:</b> With docker, Docker Engine, its Compose plugin and its rootless extras must be installed already.
<br>
<b>glodrik_user:</b> None
<br>
<b>glodrik_uid:</b> The playbook passes the ID of the account that glodrik_runtime set up.
<br>
<b>glodrik_first_subuid:</b> The playbook passes the account's first ID in /etc/subuid, for the owners of the secrets.
<br>
<b>glodrik_name:</b> None
<br>
<b>glodrik_pull:</b> None
<br>
<b>glodrik_admin_password:</b> Required on the first install. Defaults to the GLODRIK_ADMIN_PASSWORD environment variable.
<br>
<b>glodrik_port:</b> None
<br>
<b>glodrik_update_only:</b> It keeps the settings saved for updates (update.yml).
<br>
<b>glodrik_url:</b> None
<br>
<b>glodrik_proxy_trusted:</b> None
<br>
<b>glodrik_proxy_protocol:</b> None
<br>
<b>glodrik_host_request_port:</b> Hosts of the inventories ask for runs of templates there.<br>
It serves only that, so only the hosts' networks need to reach it.<br>
<br>
<b>glodrik_host_request_sources:</b> IPv4 or IPv6, with or without a prefix length. Empty for everyone.
<br>
<b>glodrik_host_request_url:</b> Defaults to glodrik_name on glodrik_host_request_port; empty without that port.
<br>
<b>glodrik_worker_port:</b> The machines in the group glodrik_workers reach the API there. It serves only the workers' endpoints, so only their<br>
networks need to reach it. Required with machines in glodrik_workers.<br>
<br>
<b>glodrik_worker_sources:</b> IPv4 or IPv6, with or without a prefix length. Defaults to the machines in glodrik_workers; empty for
<br>
<b>glodrik_worker_api_url:</b> Defaults to glodrik_url's host name on glodrik_worker_port, as the Glodrik machines have them, such as
<br>
<b>glodrik_worker_zone:</b> Its GLODRIK_WORKER_ZONE, for a machine in glodrik_workers in another network, such as a DMZ. Empty for
<br>
<b>glodrik_database_url:</b> A SQLAlchemy URL, such as postgresql+psycopg://glodrik:<password>@db.example.com:5432/glodrik?sslmode=verify-full.<br>
Several servers with failover, the one that takes writes:<br>
postgresql+psycopg://glodrik:<password>@/glodrik?host=db1:5432&host=db2:5432&target_session_attrs=read-write.<br>
Empty for the installer's own PostgreSQL, on this machine or the one in the group glodrik_database. Required with<br>
several Glodrik machines and no glodrik_database.<br>
<br>
<b>glodrik_database_ca:</b> A PEM file on this machine, for sslmode=verify-full in glodrik_database_url.
<br>
<b>glodrik_valkey_url:</b> A Valkey URL as in api/README.md, such as valkeys+sentinel://:<password>@s1:26379,s2:26379,s3:26379/glodrik/0.<br>
Empty for the installer's own Valkey: on this machine, or with several Glodrik machines a Valkey and a Sentinel on<br>
each.<br>
<br>
<b>glodrik_library_dir:</b> A directory on this machine, such as an NFS mount that all Glodrik machines share, writable by glodrik_user (with<br>
Docker: by the first ID of its /etc/subuid range plus 65531). Empty to keep them in the volume glodrik-library, or<br>
in glodrik_library_s3_bucket. With several Glodrik machines, this or the bucket is required.<br>
<br>
<b>glodrik_local_names:</b> Mapped to this machine for the worker and its jobs, as rootless podman's containers can't reach
<br>
<b>glodrik_local_names.0:</b> Mapped to this machine for the worker and its jobs, as rootless podman's containers can't reach
<br>
<b>glodrik_trusted_certificates:</b> A PEM file on this machine with Glodrik's HTTPS certificate or the CAs that signed it, for jobs
<br>
<b>glodrik_library_s3_bucket:</b> Empty to keep them in the volume glodrik-library.
<br>
<b>glodrik_library_s3_endpoint:</b> Such as https://s3.example.com. Empty for AWS S3.
<br>
<b>glodrik_library_s3_region:</b> None
<br>
<b>glodrik_library_s3_prefix:</b> None
<br>
<b>glodrik_library_s3_access_key:</b> Empty to use the machine's own credentials, such as an AWS instance role.
<br>
<b>glodrik_library_s3_secret_key:</b> None
<br>
<b>glodrik_library_s3_ca:</b> A PEM file on this machine, if the S3 server's certificate isn't publicly trusted.
<br>
<b>glodrik_secrets_driver:</b> Leave empty to use Podman’s default secret storage.
<br>
<b>glodrik_secrets_driver_opts:</b> None
<br>
<b>glodrik_image_auth_file:</b> Podman only. Leave empty to use its default registry credentials.
<br>
<b>glodrik_image_ghcr_registry:</b> None
<br>
<b>glodrik_image_hummingbird_registry:</b> None
<br>
<b>glodrik_version:</b> From the installer's VERSION file, the release's version in its tarball and latest in the repository.
<br>
<b>glodrik_image_postgresql:</b> None
<br>
<b>glodrik_image_valkey:</b> None
<br>
<b>glodrik_image_debug:</b> None
<br>
<b>glodrik_images:</b> None
<br>
<b>glodrik_images.0:</b> None
<br>
<b>glodrik_images.1:</b> None
<br>
<b>glodrik_images.2:</b> None
<br>
<b>glodrik_images.3:</b> None
<br>
<b>glodrik_images.4:</b> None
<br>
<b>glodrik_images.5:</b> None
<br>
<b>glodrik_image_broker:</b> None
<br>
<b>glodrik_image_management_ee:</b> None
<br>
<b>glodrik_images_worker:</b> None
<br>
<b>glodrik_images_worker.0:</b> None
<br>
<b>glodrik_images_worker.1:</b> None
<br>
<b>glodrik_container_networks:</b> Each entry needs a name. Optional keys are internal, driver, subnet, gateway, ip_range, dns and routes.
<br>
<b>glodrik_container_networks.0:</b> None
<br>
<b>glodrik_container_networks.0.name:</b> None
<br>
<b>glodrik_container_networks.0.internal:</b> None
<br>
<b>glodrik_container_networks.1:</b> None
<br>
<b>glodrik_container_networks.1.name:</b> None
<br>
<b>glodrik_container_networks.1.internal:</b> None
<br>
<b>glodrik_container_networks.2:</b> None
<br>
<b>glodrik_container_networks.2.name:</b> None
<br>
<b>glodrik_container_networks.2.internal:</b> None
<br>
<b>glodrik_container_networks.3:</b> None
<br>
<b>glodrik_container_networks.3.name:</b> None
<br>
<b>glodrik_container_networks.3.internal:</b> None
<br>
<b>glodrik_container_networks.4:</b> None
<br>
<b>glodrik_container_networks.4.name:</b> None
<br>
<b>glodrik_container_volumes:</b> Each entry needs a name. Optional settings include driver, type, device, options and labels.
<br>
<b>glodrik_container_volumes_recreate:</b> None
<br>
<b>glodrik_containers:</b> Each entry needs name, description and container.<br>
Use Quadlet settings in container and the optional unit and service sections.<br>
With Docker, only the API's and the worker's Environment and the AddHost of Valkey, the API and the worker are used,<br>
in glodrik_compose.<br>
<br>
<b>glodrik_containers.0:</b> None
<br>
<b>glodrik_containers.0.name:</b> None
<br>
<b>glodrik_containers.0.description:</b> None
<br>
<b>glodrik_containers.0.container:</b> None
<br>
<b>glodrik_containers.0.container.Image:</b> None
<br>
<b>glodrik_containers.0.container.Network:</b> None
<br>
<b>glodrik_containers.0.container.PublishPort:</b> None
<br>
<b>glodrik_containers.0.container.Exec:</b> None
<br>
<b>glodrik_containers.0.container.Volume:</b> None
<br>
<b>glodrik_containers.0.container.Environment:</b> None
<br>
<b>glodrik_containers.0.container.Environment.POSTGRES_USER:</b> None
<br>
<b>glodrik_containers.0.container.Environment.POSTGRES_DB:</b> None
<br>
<b>glodrik_containers.0.container.Secret:</b> None
<br>
<b>glodrik_containers.0.container.HealthCmd:</b> None
<br>
<b>glodrik_containers.0.container.HealthInterval:</b> None
<br>
<b>glodrik_containers.0.container.HealthStartPeriod:</b> None
<br>
<b>glodrik_containers.0.container.Notify:</b> None
<br>
<b>glodrik_containers.0.service:</b> None
<br>
<b>glodrik_containers.0.service.TimeoutStartSec:</b> None
<br>
<b>glodrik_containers.1:</b> None
<br>
<b>glodrik_containers.1.name:</b> None
<br>
<b>glodrik_containers.1.description:</b> None
<br>
<b>glodrik_containers.1.container:</b> None
<br>
<b>glodrik_containers.1.container.Image:</b> None
<br>
<b>glodrik_containers.1.container.Network:</b> None
<br>
<b>glodrik_containers.1.container.PublishPort:</b> None
<br>
<b>glodrik_containers.1.container.AddHost:</b> None
<br>
<b>glodrik_containers.1.container.Volume:</b> None
<br>
<b>glodrik_containers.1.container.Secret:</b> None
<br>
<b>glodrik_containers.1.container.Exec:</b> None
<br>
<b>glodrik_containers.2:</b> None
<br>
<b>glodrik_containers.2.name:</b> None
<br>
<b>glodrik_containers.2.description:</b> None
<br>
<b>glodrik_containers.2.container:</b> None
<br>
<b>glodrik_containers.2.container.Image:</b> None
<br>
<b>glodrik_containers.2.container.Network:</b> None
<br>
<b>glodrik_containers.2.container.PublishPort:</b> None
<br>
<b>glodrik_containers.2.container.AddHost:</b> None
<br>
<b>glodrik_containers.2.container.Volume:</b> None
<br>
<b>glodrik_containers.2.container.Secret:</b> None
<br>
<b>glodrik_containers.2.container.Secret.0:</b> None
<br>
<b>glodrik_containers.2.container.Secret.1:</b> None
<br>
<b>glodrik_containers.2.container.Entrypoint:</b> None
<br>
<b>glodrik_containers.2.container.Exec:</b> None
<br>
<b>glodrik_containers.3:</b> None
<br>
<b>glodrik_containers.3.name:</b> None
<br>
<b>glodrik_containers.3.description:</b> None
<br>
<b>glodrik_containers.3.unit:</b> None
<br>
<b>glodrik_containers.3.unit.Requires:</b> None
<br>
<b>glodrik_containers.3.unit.After:</b> None
<br>
<b>glodrik_containers.3.container:</b> None
<br>
<b>glodrik_containers.3.container.Image:</b> None
<br>
<b>glodrik_containers.3.container.Network:</b> None
<br>
<b>glodrik_containers.3.container.Network.0:</b> None
<br>
<b>glodrik_containers.3.container.Network.1:</b> None
<br>
<b>glodrik_containers.3.container.Network.2:</b> None
<br>
<b>glodrik_containers.3.container.Network.3:</b> None
<br>
<b>glodrik_containers.3.container.UserNS:</b> None
<br>
<b>glodrik_containers.3.container.AddHost:</b> None
<br>
<b>glodrik_containers.3.container.Environment:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_URL:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_API_NAME:</b> None
<br>
<b>glodrik_containers.3.container.Environment.PGSSLROOTCERT:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_CA_KEY:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_MANAGEMENT_EE:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_DIR:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_S3_BUCKET:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_S3_ENDPOINT:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_S3_REGION:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_S3_PREFIX:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_LIBRARY_S3_CA_FILE:</b> None
<br>
<b>glodrik_containers.3.container.Environment.AWS_SHARED_CREDENTIALS_FILE:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_HOST_REQUEST_URL:</b> None
<br>
<b>glodrik_containers.3.container.Environment.GLODRIK_HOST_REQUEST_SECRET_FILE:</b> None
<br>
<b>glodrik_containers.3.container.Secret:</b> None
<br>
<b>glodrik_containers.3.container.Secret.0:</b> None
<br>
<b>glodrik_containers.3.container.Secret.1:</b> None
<br>
<b>glodrik_containers.3.container.Secret.2:</b> None
<br>
<b>glodrik_containers.3.container.Secret.3:</b> None
<br>
<b>glodrik_containers.3.container.Secret.4:</b> None
<br>
<b>glodrik_containers.3.container.Secret.5:</b> None
<br>
<b>glodrik_containers.3.container.Volume:</b> None
<br>
<b>glodrik_containers.3.service:</b> None
<br>
<b>glodrik_containers.3.service.ExecStartPost:</b> None
<br>
<b>glodrik_containers.3.service.TimeoutStartSec:</b> None
<br>
<b>glodrik_containers.4:</b> None
<br>
<b>glodrik_containers.4.name:</b> None
<br>
<b>glodrik_containers.4.description:</b> None
<br>
<b>glodrik_containers.4.unit:</b> None
<br>
<b>glodrik_containers.4.unit.Wants:</b> None
<br>
<b>glodrik_containers.4.unit.After:</b> None
<br>
<b>glodrik_containers.4.container:</b> None
<br>
<b>glodrik_containers.4.container.Image:</b> None
<br>
<b>glodrik_containers.4.container.Network:</b> None
<br>
<b>glodrik_containers.4.container.Network.0:</b> None
<br>
<b>glodrik_containers.4.container.Network.1:</b> None
<br>
<b>glodrik_containers.4.container.Volume:</b> None
<br>
<b>glodrik_containers.4.container.Volume.0:</b> None
<br>
<b>glodrik_containers.4.container.Volume.1:</b> None
<br>
<b>glodrik_containers.5:</b> None
<br>
<b>glodrik_containers.5.name:</b> None
<br>
<b>glodrik_containers.5.description:</b> None
<br>
<b>glodrik_containers.5.unit:</b> None
<br>
<b>glodrik_containers.5.unit.Wants:</b> None
<br>
<b>glodrik_containers.5.unit.Requires:</b> None
<br>
<b>glodrik_containers.5.unit.After:</b> None
<br>
<b>glodrik_containers.5.container:</b> None
<br>
<b>glodrik_containers.5.container.Image:</b> None
<br>
<b>glodrik_containers.5.container.Entrypoint:</b> None
<br>
<b>glodrik_containers.5.container.Exec:</b> None
<br>
<b>glodrik_containers.5.container.Network:</b> None
<br>
<b>glodrik_containers.5.container.Environment:</b> None
<br>
<b>glodrik_containers.5.container.Environment.NGINX:</b> None
<br>
<b>glodrik_containers.5.container.Secret:</b> None
<br>
<b>glodrik_containers.5.container.Volume:</b> None
<br>
<b>glodrik_containers.5.container.Volume.0:</b> None
<br>
<b>glodrik_containers.5.container.Volume.1:</b> None
<br>
<b>glodrik_containers.5.container.Volume.2:</b> None
<br>
<b>glodrik_containers.5.container.Volume.3:</b> None
<br>
<b>glodrik_containers.5.service:</b> None
<br>
<b>glodrik_containers.5.service.ExecStartPre:</b> None
<br>
<b>glodrik_containers.6:</b> None
<br>
<b>glodrik_containers.6.name:</b> None
<br>
<b>glodrik_containers.6.description:</b> None
<br>
<b>glodrik_containers.6.unit:</b> None
<br>
<b>glodrik_containers.6.unit.Requires:</b> None
<br>
<b>glodrik_containers.6.unit.After:</b> None
<br>
<b>glodrik_containers.6.unit.Wants:</b> None
<br>
<b>glodrik_containers.6.container:</b> None
<br>
<b>glodrik_containers.6.container.Image:</b> None
<br>
<b>glodrik_containers.6.container.Network:</b> None
<br>
<b>glodrik_containers.6.container.Network.0:</b> None
<br>
<b>glodrik_containers.6.container.Network.1:</b> None
<br>
<b>glodrik_containers.6.container.AddHost:</b> None
<br>
<b>glodrik_containers.6.container.Environment:</b> None
<br>
<b>glodrik_containers.6.container.Environment.GLODRIK_API_URL:</b> None
<br>
<b>glodrik_containers.6.container.Environment.GLODRIK_WORKER_NAME:</b> None
<br>
<b>glodrik_containers.6.container.Environment.GLODRIK_WORKER_ZONE:</b> None
<br>
<b>glodrik_containers.6.container.Environment.GLODRIK_BROKER_IMAGE:</b> None
<br>
<b>glodrik_containers.6.container.Environment.GLODRIK_MANAGEMENT_EE:</b> None
<br>
<b>glodrik_containers.6.container.Environment.REGISTRY_AUTH_FILE:</b> None
<br>
<b>glodrik_containers.6.container.Environment.GLODRIK_TRUSTED_CA:</b> None
<br>
<b>glodrik_containers.6.container.Secret:</b> None
<br>
<b>glodrik_containers.6.container.Secret.0:</b> None
<br>
<b>glodrik_containers.6.container.Secret.1:</b> None
<br>
<b>glodrik_containers.6.container.SecurityLabelType:</b> None
<br>
<b>glodrik_containers.6.container.Unmask:</b> None
<br>
<b>glodrik_containers.6.container.AddDevice:</b> None
<br>
<b>glodrik_containers.6.container.Tmpfs:</b> None
<br>
<b>glodrik_containers.6.container.Volume:</b> None
<br>
<b>glodrik_containers.6.container.StopTimeout:</b> None
<br>
<b>glodrik_containers.6.service:</b> None
<br>
<b>glodrik_containers.6.service.TimeoutStopSec:</b> None
<br>
<b>glodrik_compose:</b> None
<br>
<b>glodrik_compose.name:</b> None
<br>
<b>glodrik_compose.services:</b> None
<br>
<b>glodrik_compose.services.postgres:</b> None
<br>
<b>glodrik_compose.services.postgres.container_name:</b> None
<br>
<b>glodrik_compose.services.postgres.hostname:</b> None
<br>
<b>glodrik_compose.services.postgres.image:</b> None
<br>
<b>glodrik_compose.services.postgres.restart:</b> None
<br>
<b>glodrik_compose.services.postgres.networks:</b> None
<br>
<b>glodrik_compose.services.postgres.ports:</b> None
<br>
<b>glodrik_compose.services.postgres.command:</b> None
<br>
<b>glodrik_compose.services.postgres.environment:</b> None
<br>
<b>glodrik_compose.services.postgres.environment.POSTGRES_USER:</b> None
<br>
<b>glodrik_compose.services.postgres.environment.POSTGRES_DB:</b> None
<br>
<b>glodrik_compose.services.postgres.environment.POSTGRES_PASSWORD_FILE:</b> None
<br>
<b>glodrik_compose.services.postgres.environment.PGDATA:</b> None
<br>
<b>glodrik_compose.services.postgres.secrets:</b> None
<br>
<b>glodrik_compose.services.postgres.volumes:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.test:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.test.0:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.test.1:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.test.2:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.test.3:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.test.4:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.test.5:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.test.6:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.test.7:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.test.8:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.interval:</b> None
<br>
<b>glodrik_compose.services.postgres.healthcheck.start_period:</b> None
<br>
<b>glodrik_compose.services.valkey:</b> None
<br>
<b>glodrik_compose.services.valkey.container_name:</b> None
<br>
<b>glodrik_compose.services.valkey.hostname:</b> None
<br>
<b>glodrik_compose.services.valkey.image:</b> None
<br>
<b>glodrik_compose.services.valkey.restart:</b> None
<br>
<b>glodrik_compose.services.valkey.networks:</b> None
<br>
<b>glodrik_compose.services.valkey.ports:</b> None
<br>
<b>glodrik_compose.services.valkey.extra_hosts:</b> None
<br>
<b>glodrik_compose.services.valkey.secrets:</b> None
<br>
<b>glodrik_compose.services.valkey.command:</b> None
<br>
<b>glodrik_compose.services.valkey.command.0:</b> None
<br>
<b>glodrik_compose.services.valkey.command.1:</b> None
<br>
<b>glodrik_compose.services.valkey.command.2:</b> None
<br>
<b>glodrik_compose.services.valkey.command.3:</b> None
<br>
<b>glodrik_compose.services.valkey.command.4:</b> None
<br>
<b>glodrik_compose.services.valkey.volumes:</b> None
<br>
<b>glodrik_compose.services.sentinel:</b> None
<br>
<b>glodrik_compose.services.sentinel.container_name:</b> None
<br>
<b>glodrik_compose.services.sentinel.hostname:</b> None
<br>
<b>glodrik_compose.services.sentinel.image:</b> None
<br>
<b>glodrik_compose.services.sentinel.restart:</b> None
<br>
<b>glodrik_compose.services.sentinel.networks:</b> None
<br>
<b>glodrik_compose.services.sentinel.networks.0:</b> None
<br>
<b>glodrik_compose.services.sentinel.ports:</b> None
<br>
<b>glodrik_compose.services.sentinel.ports.0:</b> None
<br>
<b>glodrik_compose.services.sentinel.extra_hosts:</b> None
<br>
<b>glodrik_compose.services.sentinel.secrets:</b> None
<br>
<b>glodrik_compose.services.sentinel.secrets.0:</b> None
<br>
<b>glodrik_compose.services.sentinel.secrets.1:</b> None
<br>
<b>glodrik_compose.services.sentinel.entrypoint:</b> None
<br>
<b>glodrik_compose.services.sentinel.entrypoint.0:</b> None
<br>
<b>glodrik_compose.services.sentinel.entrypoint.1:</b> None
<br>
<b>glodrik_compose.services.sentinel.entrypoint.2:</b> None
<br>
<b>glodrik_compose.services.sentinel.volumes:</b> None
<br>
<b>glodrik_compose.services.api:</b> None
<br>
<b>glodrik_compose.services.api.container_name:</b> None
<br>
<b>glodrik_compose.services.api.hostname:</b> None
<br>
<b>glodrik_compose.services.api.image:</b> None
<br>
<b>glodrik_compose.services.api.restart:</b> None
<br>
<b>glodrik_compose.services.api.depends_on:</b> None
<br>
<b>glodrik_compose.services.api.networks:</b> None
<br>
<b>glodrik_compose.services.api.networks.0:</b> None
<br>
<b>glodrik_compose.services.api.networks.1:</b> None
<br>
<b>glodrik_compose.services.api.networks.2:</b> None
<br>
<b>glodrik_compose.services.api.networks.3:</b> None
<br>
<b>glodrik_compose.services.api.extra_hosts:</b> None
<br>
<b>glodrik_compose.services.api.environment:</b> None
<br>
<b>glodrik_compose.services.api.secrets:</b> None
<br>
<b>glodrik_compose.services.api.secrets.0:</b> None
<br>
<b>glodrik_compose.services.api.secrets.1:</b> None
<br>
<b>glodrik_compose.services.api.secrets.2:</b> None
<br>
<b>glodrik_compose.services.api.secrets.3:</b> None
<br>
<b>glodrik_compose.services.api.secrets.4:</b> None
<br>
<b>glodrik_compose.services.api.secrets.5:</b> None
<br>
<b>glodrik_compose.services.api.secrets.6:</b> None
<br>
<b>glodrik_compose.services.api.volumes:</b> None
<br>
<b>glodrik_compose.services.frontend:</b> None
<br>
<b>glodrik_compose.services.frontend.container_name:</b> None
<br>
<b>glodrik_compose.services.frontend.hostname:</b> None
<br>
<b>glodrik_compose.services.frontend.image:</b> None
<br>
<b>glodrik_compose.services.frontend.restart:</b> None
<br>
<b>glodrik_compose.services.frontend.networks:</b> None
<br>
<b>glodrik_compose.services.frontend.networks.0:</b> None
<br>
<b>glodrik_compose.services.frontend.networks.1:</b> None
<br>
<b>glodrik_compose.services.frontend.volumes:</b> None
<br>
<b>glodrik_compose.services.frontend.volumes.0:</b> None
<br>
<b>glodrik_compose.services.frontend.volumes.1:</b> None
<br>
<b>glodrik_compose.services.proxy:</b> None
<br>
<b>glodrik_compose.services.proxy.container_name:</b> None
<br>
<b>glodrik_compose.services.proxy.hostname:</b> None
<br>
<b>glodrik_compose.services.proxy.image:</b> None
<br>
<b>glodrik_compose.services.proxy.entrypoint:</b> None
<br>
<b>glodrik_compose.services.proxy.entrypoint.0:</b> None
<br>
<b>glodrik_compose.services.proxy.entrypoint.1:</b> None
<br>
<b>glodrik_compose.services.proxy.entrypoint.2:</b> None
<br>
<b>glodrik_compose.services.proxy.restart:</b> None
<br>
<b>glodrik_compose.services.proxy.ports:</b> None
<br>
<b>glodrik_compose.services.proxy.networks:</b> None
<br>
<b>glodrik_compose.services.proxy.networks.0:</b> None
<br>
<b>glodrik_compose.services.proxy.networks.1:</b> None
<br>
<b>glodrik_compose.services.proxy.secrets:</b> None
<br>
<b>glodrik_compose.services.proxy.secrets.0:</b> None
<br>
<b>glodrik_compose.services.proxy.volumes:</b> None
<br>
<b>glodrik_compose.services.proxy.volumes.0:</b> None
<br>
<b>glodrik_compose.services.proxy.volumes.1:</b> None
<br>
<b>glodrik_compose.services.proxy.volumes.2:</b> None
<br>
<b>glodrik_compose.services.proxy.volumes.3:</b> None
<br>
<b>glodrik_compose.services.worker:</b> None
<br>
<b>glodrik_compose.services.worker.container_name:</b> None
<br>
<b>glodrik_compose.services.worker.hostname:</b> None
<br>
<b>glodrik_compose.services.worker.image:</b> None
<br>
<b>glodrik_compose.services.worker.restart:</b> None
<br>
<b>glodrik_compose.services.worker.depends_on:</b> None
<br>
<b>glodrik_compose.services.worker.networks:</b> None
<br>
<b>glodrik_compose.services.worker.networks.0:</b> None
<br>
<b>glodrik_compose.services.worker.networks.1:</b> None
<br>
<b>glodrik_compose.services.worker.networks.2:</b> None
<br>
<b>glodrik_compose.services.worker.extra_hosts:</b> None
<br>
<b>glodrik_compose.services.worker.environment:</b> None
<br>
<b>glodrik_compose.services.worker.secrets:</b> None
<br>
<b>glodrik_compose.services.worker.secrets.0:</b> None
<br>
<b>glodrik_compose.services.worker.secrets.1:</b> None
<br>
<b>glodrik_compose.services.worker.security_opt:</b> None
<br>
<b>glodrik_compose.services.worker.security_opt.0:</b> None
<br>
<b>glodrik_compose.services.worker.security_opt.1:</b> None
<br>
<b>glodrik_compose.services.worker.devices:</b> None
<br>
<b>glodrik_compose.services.worker.devices.0:</b> None
<br>
<b>glodrik_compose.services.worker.tmpfs:</b> None
<br>
<b>glodrik_compose.services.worker.tmpfs.0:</b> None
<br>
<b>glodrik_compose.services.worker.volumes:</b> None
<br>
<b>glodrik_compose.services.worker.stop_grace_period:</b> None
<br>
<b>glodrik_compose.networks:</b> None
<br>
<b>glodrik_compose.networks.web:</b> None
<br>
<b>glodrik_compose.networks.web.name:</b> None
<br>
<b>glodrik_compose.networks.web.internal:</b> None
<br>
<b>glodrik_compose.networks.api:</b> None
<br>
<b>glodrik_compose.networks.api.name:</b> None
<br>
<b>glodrik_compose.networks.api.internal:</b> None
<br>
<b>glodrik_compose.networks.db:</b> None
<br>
<b>glodrik_compose.networks.db.name:</b> None
<br>
<b>glodrik_compose.networks.db.internal:</b> None
<br>
<b>glodrik_compose.networks.valkey:</b> None
<br>
<b>glodrik_compose.networks.valkey.name:</b> None
<br>
<b>glodrik_compose.networks.valkey.internal:</b> None
<br>
<b>glodrik_compose.networks.egress:</b> None
<br>
<b>glodrik_compose.networks.egress.name:</b> None
<br>
<b>glodrik_compose.networks.ingress:</b> None
<br>
<b>glodrik_compose.networks.ingress.name:</b> None
<br>
<b>glodrik_compose.volumes:</b> None
<br>
<b>glodrik_compose.volumes.postgres:</b> None
<br>
<b>glodrik_compose.volumes.postgres.name:</b> None
<br>
<b>glodrik_compose.volumes.valkey:</b> None
<br>
<b>glodrik_compose.volumes.valkey.name:</b> None
<br>
<b>glodrik_compose.volumes.library:</b> None
<br>
<b>glodrik_compose.volumes.library.name:</b> None
<br>
<b>glodrik_compose.volumes.worker:</b> None
<br>
<b>glodrik_compose.volumes.worker.name:</b> None
<br>
<b>glodrik_compose.volumes.sentinel:</b> None
<br>
<b>glodrik_compose.volumes.sentinel.name:</b> None
<br>
<b>glodrik_compose.secrets:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-postgres-password:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-postgres-password.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-valkey-auth:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-valkey-auth.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-database-url:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-database-url.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-valkey-url:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-valkey-url.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-worker-token:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-worker-token.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-secret-key:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-secret-key.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-library-s3-credentials:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-library-s3-credentials.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-host-request-secret:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-host-request-secret.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-host-request-header:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-host-request-header.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-user-ca:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-user-ca.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-valkey-tls-key:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-valkey-tls-key.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-postgres-tls-key:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-postgres-tls-key.file:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-sentinel-conf:</b> None
<br>
<b>glodrik_compose.secrets.glodrik-sentinel-conf.file:</b> None
<br>
<br>
</details>


### Vars

Available variables are listed below, along with default values.

**Variables in vars/*.yml can not be overriden on host and group base!**



#### File: vars/main.yml

| Variable     | Required     | Type       | Default        | Choices    | Comments       |
|--------------|--------------|-------------|-------------|-------------|-------------|
| [glodrik_app_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L8)   |  false  | str   | `{{ groups['glodrik'] ¦ default([inventory_hostname]) }}`  | `None`  |  Machines that run Glodrik |
| [glodrik_database_host](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L12)   |  false  | str   | `{{ (groups['glodrik_database'] ¦ default([]) + ['']) ¦ first }}`  | `None`  |  Machine with the installer's PostgreSQL, if it is one of its own |
| [glodrik_hosts_all](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L16)   |  false  | str   | `{{ (glodrik_app_hosts + [glodrik_database_host]) ¦ select ¦ unique }}`  | `None`  |  Machines of the installation, with the database's |
| [glodrik_multi_host](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L20)   |  false  | str   | `{{ glodrik_hosts_all ¦ length > 1 }}`  | `None`  |  The installation is on several machines |
| [glodrik_ha](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L24)   |  false  | str   | `{{ glodrik_app_hosts ¦ length > 1 }}`  | `None`  |  Several machines run Glodrik |
| [glodrik_runs_app](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L28)   |  false  | str   | `{{ inventory_hostname in glodrik_app_hosts }}`  | `None`  |  This machine runs Glodrik |
| [glodrik_worker_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L32)   |  false  | str   | `{{ groups['glodrik_workers'] ¦ default([]) ¦ difference(glodrik_app_hosts) }}`  | `None`  |  Machines that run only a worker |
| [glodrik_runs_worker_only](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L36)   |  false  | str   | `{{ inventory_hostname in glodrik_worker_hosts }}`  | `None`  |  This machine runs only a worker |
| [glodrik_remote_workers](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L40)   |  false  | str   | `{{ glodrik_worker_hosts ¦ length > 0 }}`  | `None`  |  Workers on other machines connect to Glodrik |
| [glodrik_internal_tls](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L44)   |  false  | str   | `{{ glodrik_multi_host or glodrik_remote_workers }}`  | `None`  |  Connections between the machines use the installer's CA |
| [glodrik_valkey_tls](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L49)   |  false  | str   | `{{ glodrik_ha or glodrik_remote_workers }}`  | `None`  |  The installer's Valkey talks TLS to other machines |
| [glodrik_valkey_worker_port](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L54)   |  false  | int   | `6380`  | `None`  |  Valkey's TLS port for workers on other machines, with one Glodrik machine |
| [glodrik_worker_addresses](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L58)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Addresses of the machines in glodrik_workers |
| [glodrik_runs_postgres](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L64)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  This machine runs the installer's PostgreSQL |
| [glodrik_runs_valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L70)   |  false  | str   | `{{ glodrik_runs_app and glodrik_valkey_url ¦ length == 0 }}`  | `None`  |  This machine runs the installer's Valkey |
| [glodrik_sentinel_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L75)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Machines with a Sentinel |
| [glodrik_runs_sentinel](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L82)   |  false  | str   | `{{ inventory_hostname in glodrik_sentinel_hosts }}`  | `None`  |  This machine runs a Sentinel |
| [glodrik_sentinel_quorum](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L86)   |  false  | str   | `{{ (glodrik_sentinel_hosts ¦ length) // 2 + 1 }}`  | `None`  |  Sentinels that must agree that the primary is down |
| [glodrik_names](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L90)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Names the machines reach each other by, from their glodrik_name |
| [glodrik_named_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L96)   |  false  | str   | `{{ (glodrik_hosts_all + glodrik_sentinel_hosts) ¦ unique }}`  | `None`  |  Machines with a name in glodrik_names |
| [glodrik_peer_addresses](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L100)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Addresses of the machines, which may connect to the database, Valkey and the Sentinels |
| [glodrik_host_containers](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L106)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Containers on this machine |
| [glodrik_host_container_settings](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L114)   |  false  | str   | `{{ glodrik_containers ¦ selectattr('name', 'in', glodrik_host_containers) }}`  | `None`  |  Settings of the containers on this machine |
| [glodrik_backend_services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L118)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  The database and job queue on this machine, in start order |
| [glodrik_compose_backend_services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L123)   |  false  | str   | `{{ glodrik_backend_services ¦ map('regex_replace', '^glodrik-', '') ¦ list }}`  | `None`  |  Services of the database and job queue on this machine (Docker only) |
| [glodrik_local_backends](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L128)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Units of the database and job queue on this machine, which the API needs |
| [glodrik_instance_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L136)   |  false  | str   | `{{ glodrik_name if glodrik_ha or glodrik_runs_worker_only else '' }}`  | `None`  |  Name of the API and the worker in the topology |
| [glodrik_own_host](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L141)   |  false  | str   | `{{ [] if glodrik_name is match('^[0-9.]+$¦.*:') else [glodrik_name ~ ':host-gateway'] }}`  | `None`  |  This machine's name for its own containers |
| [glodrik_machine_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L146)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  The other machines' names with their addresses, and this machine's own, for its containers |
| [glodrik_machine_add_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L155)   |  false  | str   | `{{ glodrik_machine_hosts.items() ¦ map('join', ':') ¦ list }}`  | `None`  |  glodrik_machine_hosts as the containers' AddHost and extra_hosts |
| [glodrik_peer_network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L159)   |  false  | str   | `{{ ['glodrik-egress.network'] if glodrik_multi_host else [] }}`  | `None`  |  Network to the other machines |
| [glodrik_internal_dir](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L163)   |  false  | str   | `{{ glodrik_home }}/.config/glodrik/internal`  | `None`  |  Directory with the certificates between the machines |
| [glodrik_internal_ca_volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L167)   |  false  | list   | `[]`  | `None`  |  The internal CA's certificate in the containers |
| [glodrik_internal_ca_volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L168)   |  None  | str   | `%h/.config/glodrik/internal/ca.crt:/etc/glodrik/internal/ca.crt:ro,z`  | `None`  |  None |
| [glodrik_internal_tls_volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L172)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  The internal CA's and this machine's certificates in the containers |
| [glodrik_compose_internal_ca_volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L178)   |  false  | list   | `[]`  | `None`  |  The internal CA's certificate in the containers (Docker only) |
| [glodrik_compose_internal_ca_volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L179)   |  None  | str   | `./internal/ca.crt:/etc/glodrik/internal/ca.crt:ro`  | `None`  |  None |
| [glodrik_compose_internal_tls_volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L183)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  The internal CA's and this machine's certificates in the containers (Docker only) |
| [glodrik_api_task_volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L189)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  The internal CA's certificate for the API's one-off containers (Podman only) |
| [glodrik_library_dir_owner](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L196)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Owner of glodrik_library_dir on the machine |
| [glodrik_library_volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L201)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  The Library's storage in the API container |
| [glodrik_postgres_tls_command](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L207)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  PostgreSQL with TLS, for the other machines |
| [glodrik_sentinel_command](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L214)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  How the Sentinel container starts |
| [glodrik_compose_api_depends_on](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L220)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  What the API waits for (Docker only) |
| [glodrik_compose_host](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L226)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Compose project of this machine's containers (Docker only) |
| [glodrik_compose_services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L233)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Services of this machine (Docker only) |
| [glodrik_compose_secrets_used](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L239)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Secrets of this machine's services (Docker only) |
| [glodrik_shared_files](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L244)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Files that all machines share, from the first one |
| [glodrik_shared_dirs](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L252)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Directories of the files that this machine shares with the others |
| [glodrik_host_images](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L261)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Container images of this machine |
| [glodrik_worker_only_images](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L269)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Container images of a machine that runs only a worker |
| [glodrik_app_only_keys](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L275)   |  false  | list   | `[]`  | `None`  |  Keys and their directories that only the Glodrik and database machines keep |
| [glodrik_app_only_keys.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L276)   |  None  | str   | `ca`  | `None`  |  None |
| [glodrik_app_only_keys.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L277)   |  None  | str   | `user_ca`  | `None`  |  None |
| [glodrik_app_only_keys.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L278)   |  None  | str   | `tls/tls.key`  | `None`  |  None |
| [glodrik_app_only_keys.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L279)   |  None  | str   | `internal/private`  | `None`  |  None |
| [glodrik_host_shared_files](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L284)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Files that this machine shares with the others |
| [glodrik_sentinel_cli](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L291)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  valkey-cli in the Sentinel container, reading AUTH and its commands from stdin |
| [glodrik_valkey_cli_local](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L296)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  valkey-cli in the Valkey container, reading AUTH and its commands from stdin |
| [glodrik_valkey_cli](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L301)   |  false  | list   | `[]`  | `None`  |  valkey-cli with TLS, in the container |
| [glodrik_valkey_cli.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L301)   |  false  | str   | `valkey-cli`  | `None`  |  valkey-cli with TLS, in the container |
| [glodrik_valkey_cli.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L301)   |  false  | str   | `-h`  | `None`  |  valkey-cli with TLS, in the container |
| [glodrik_valkey_cli.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L301)   |  false  | str   | `127.0.0.1`  | `None`  |  valkey-cli with TLS, in the container |
| [glodrik_valkey_cli.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L301)   |  false  | str   | `--tls`  | `None`  |  valkey-cli with TLS, in the container |
| [glodrik_valkey_cli.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L301)   |  false  | str   | `--cacert`  | `None`  |  valkey-cli with TLS, in the container |
| [glodrik_valkey_cli.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L301)   |  false  | str   | `/etc/glodrik/internal/ca.crt`  | `None`  |  valkey-cli with TLS, in the container |
| [glodrik_valkey_tls_settings](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L306)   |  false  | list   | `[]`  | `None`  |  TLS settings of Valkey and the Sentinels between the machines |
| [glodrik_valkey_tls_settings.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L307)   |  None  | str   | `tls-cert-file /etc/glodrik/internal/tls.crt`  | `None`  |  None |
| [glodrik_valkey_tls_settings.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L308)   |  None  | str   | `tls-key-file /run/secrets/glodrik-valkey-tls-key`  | `None`  |  None |
| [glodrik_valkey_tls_settings.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L309)   |  None  | str   | `tls-ca-cert-file /etc/glodrik/internal/ca.crt`  | `None`  |  None |
| [glodrik_valkey_tls_settings.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L310)   |  None  | str   | `tls-replication yes`  | `None`  |  None |
| [glodrik_valkey_tls_settings.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L311)   |  None  | str   | `tls-auth-clients no`  | `None`  |  None |
| [glodrik_worker_only_secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L315)   |  false  | list   | `[]`  | `None`  |  Secrets of a machine that runs only a worker |
| [glodrik_worker_only_secrets.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L316)   |  None  | str   | `glodrik-valkey-url`  | `None`  |  None |
| [glodrik_worker_only_secrets.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L317)   |  None  | str   | `glodrik-worker-token`  | `None`  |  None |
| [glodrik_backend_secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L321)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Secrets of a machine that runs only the database, a Sentinel or a worker |
| [glodrik_schema_newer_message](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L328)   |  false  | str   | `Can't locate revision`  | `None`  |  What alembic says about a database that a newer release updated |
| [glodrik_update_check_command](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L333)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  The API's check that the other machines run a release this one works beside |
| [glodrik_app_services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L339)   |  false  | list   | `[]`  | `None`  |  Glodrik service shutdown order |
| [glodrik_app_services.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L340)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_app_services.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L341)   |  None  | str   | `glodrik-frontend`  | `None`  |  None |
| [glodrik_app_services.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L342)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_host_services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L346)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Glodrik services of this machine in shutdown order |
| [glodrik_maintenance_flag](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L352)   |  false  | str   | `/run/user/{{ glodrik_uid }}/glodrik/maintenance`  | `None`  |  File that makes the proxy show the maintenance page |
| [glodrik_update_flag](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L358)   |  false  | str   | `{{ glodrik_home }}/.config/glodrik/update-pending`  | `None`  |  File that keeps an update pending until a run finishes it |
| [glodrik_url_host](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L362)   |  false  | str   | `{{ glodrik_url ¦ ansible.builtin.urlsplit('hostname') }}`  | `None`  |  Host name of glodrik_url |
| [glodrik_host_request_listener](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L366)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  The host request port's firewall entry |
| [glodrik_worker_listener](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L372)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  The worker port's firewall entry |
| [glodrik_web_ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L378)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Ports the proxy opens, with the addresses that may connect |
| [glodrik_internal_ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L385)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Ports of the database, Valkey and the Sentinel for the other machines |
| [glodrik_ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L396)   |  false  | str   | `{{ (glodrik_web_ports if glodrik_runs_app else []) + glodrik_internal_ports }}`  | `None`  |  Ports to open on this machine |
| [glodrik_proxy_ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L400)   |  false  | str   | `{{ glodrik_web_ports ¦ map(attribute='port') }}`  | `None`  |  Ports the proxy listens on |
| [glodrik_home](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L404)   |  false  | str   | `/home/{{ glodrik_user }}`  | `None`  |  Home directory of the Glodrik account |
| [glodrik_environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L408)   |  false  | dict   | `{}`  | `None`  |  Environment for the container engine and systemd as the Glodrik account |
| [glodrik_environment.XDG_RUNTIME_DIR](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L409)   |  None  | str   | `/run/user/{{ glodrik_uid }}`  | `None`  |  None |
| [glodrik_environment.DBUS_SESSION_BUS_ADDRESS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L410)   |  None  | str   | `unix:path=/run/user/{{ glodrik_uid }}/bus`  | `None`  |  None |
| [glodrik_environment.DOCKER_HOST](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L411)   |  None  | str   | `{{ 'unix:///run/user/%s/docker.sock' % glodrik_uid if glodrik_container_engine == 'docker' else '' }}`  | `None`  |  None |
| [glodrik_tls_subject_alt_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L416)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Hostnames or IP addresses on the generated HTTPS certificate |
| [glodrik_tls_names](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L422)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Names on the generated HTTPS certificate |
| [glodrik_internal_subject_alt_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L428)   |  false  | list   | `[]`  | `None`  |  This machine's name or IP address on its certificate between the machines |
| [glodrik_internal_subject_alt_name.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L429)   |  None  | str   | `{{ 'IP' if glodrik_name is match('^[0-9.]+$') else 'DNS' }}:{{ glodrik_name }}`  | `None`  |  None |
| [glodrik_network_names](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L433)   |  false  | str   | `{{ glodrik_container_networks ¦ map(attribute='name') }}`  | `None`  |  Names of Glodrik’s container networks |
| [glodrik_api_container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L437)   |  false  | str   | `{{ glodrik_containers ¦ selectattr('name', 'eq', 'glodrik-api') ¦ first }}`  | `None`  |  Container settings for the Glodrik API |
| [glodrik_worker_container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L441)   |  false  | str   | `{{ glodrik_containers ¦ selectattr('name', 'eq', 'glodrik-worker') ¦ first }}`  | `None`  |  Container settings for the Glodrik worker |
| [glodrik_valkey_container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L445)   |  false  | str   | `{{ glodrik_containers ¦ selectattr('name', 'eq', 'glodrik-valkey') ¦ first }}`  | `None`  |  Container settings for Valkey |
| [glodrik_api_networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L449)   |  false  | str   | `{{ glodrik_api_container['container']['Network'] ¦ map('splitext') ¦ map('first') }}`  | `None`  |  Names of the networks used by the Glodrik API |
| [glodrik_registry_logins](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L453)   |  false  | dict   | `{}`  | `None`  |  Saved registry logins of the Glodrik account by container engine |
| [glodrik_registry_logins.podman](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L454)   |  None  | str   | `{{ glodrik_home }}/.config/containers/auth.json`  | `None`  |  None |
| [glodrik_registry_logins.docker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L455)   |  None  | str   | `{{ glodrik_home }}/.docker/config.json`  | `None`  |  None |
| [glodrik_secrets_dir](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L459)   |  false  | str   | `{{ glodrik_home }}/.config/glodrik/secrets`  | `None`  |  Directory with the secrets (Docker only) |
| [glodrik_docker_secret_users](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L463)   |  false  | dict   | `{}`  | `None`  |  User IDs in the containers that read a secret, if not 65532 (Docker only) |
| [glodrik_docker_secret_users.glodrik-postgres-password](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L464)   |  None  | int   | `999`  | `None`  |  None |
| [glodrik_docker_secret_users.glodrik-postgres-tls-key](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L465)   |  None  | int   | `999`  | `None`  |  None |
| [glodrik_compose_app_services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L469)   |  false  | list   | `[]`  | `None`  |  Glodrik services of the Compose project in shutdown order (Docker only) |
| [glodrik_compose_app_services.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L470)   |  None  | str   | `worker`  | `None`  |  None |
| [glodrik_compose_app_services.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L471)   |  None  | str   | `frontend`  | `None`  |  None |
| [glodrik_compose_app_services.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L472)   |  None  | str   | `api`  | `None`  |  None |
| [glodrik_compose_host_services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L476)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Glodrik services of this machine's Compose project in shutdown order (Docker only) |
| [glodrik_api_secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L481)   |  false  | dict   | `{}`  | `None`  |  Environment settings of the API with its secret files (Docker only) |
| [glodrik_api_secrets.GLODRIK_DATABASE_URL_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L482)   |  None  | str   | `/run/secrets/glodrik-database-url`  | `None`  |  None |
| [glodrik_api_secrets.GLODRIK_VALKEY_URL_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L483)   |  None  | str   | `/run/secrets/glodrik-valkey-url`  | `None`  |  None |
| [glodrik_api_secrets.GLODRIK_WORKER_TOKEN_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L484)   |  None  | str   | `/run/secrets/glodrik-worker-token`  | `None`  |  None |
| [glodrik_api_secrets.GLODRIK_SECRET_KEY_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L485)   |  None  | str   | `/run/secrets/glodrik-secret-key`  | `None`  |  None |
| [glodrik_api_secrets.GLODRIK_CA_KEY](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L486)   |  None  | str   | `/run/secrets/glodrik-user-ca`  | `None`  |  None |
| [glodrik_worker_secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L490)   |  false  | dict   | `{}`  | `None`  |  Environment settings of the worker with its secret files (Docker only) |
| [glodrik_worker_secrets.GLODRIK_VALKEY_URL_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L491)   |  None  | str   | `/run/secrets/glodrik-valkey-url`  | `None`  |  None |
| [glodrik_worker_secrets.GLODRIK_WORKER_TOKEN_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L492)   |  None  | str   | `/run/secrets/glodrik-worker-token`  | `None`  |  None |
| [glodrik_admin_environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L496)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Environment settings used to create the initial admin account |
| [glodrik_machines](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L502)   |  false  | str   | `<multiline value: literal_strip>`  | `None`  |  The installation's machines, saved for updates of one of them |
| [glodrik_settings_skipped](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L517)   |  false  | list   | `[]`  | `None`  |  Variables that aren't saved for updates |
| [glodrik_settings_skipped.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L518)   |  None  | str   | `glodrik_admin_password`  | `None`  |  None |
| [glodrik_settings_skipped.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L519)   |  None  | str   | `glodrik_uid`  | `None`  |  None |
| [glodrik_settings_skipped.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L520)   |  None  | str   | `glodrik_first_subuid`  | `None`  |  None |
| [glodrik_settings_skipped.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L521)   |  None  | str   | `glodrik_run_on`  | `None`  |  None |
| [glodrik_settings_secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L525)   |  false  | list   | `[]`  | `None`  |  Variables with secrets, which an update reads from the installation's |
| [glodrik_settings_secret.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L526)   |  None  | str   | `glodrik_database_url`  | `None`  |  None |
| [glodrik_settings_secret.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L527)   |  None  | str   | `glodrik_valkey_url`  | `None`  |  None |
| [glodrik_settings_secret.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L528)   |  None  | str   | `glodrik_library_s3_access_key`  | `None`  |  None |
| [glodrik_settings_secret.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L529)   |  None  | str   | `glodrik_library_s3_secret_key`  | `None`  |  None |
| [glodrik_settings_versioned](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L533)   |  false  | list   | `[]`  | `None`  |  Variables that follow the release |
| [glodrik_settings_versioned.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L534)   |  None  | str   | `glodrik_version`  | `None`  |  None |
| [glodrik_settings_versioned.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L535)   |  None  | str   | `glodrik_image_debug`  | `None`  |  None |
| [glodrik_settings_versioned.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L536)   |  None  | str   | `glodrik_images`  | `None`  |  None |
| [glodrik_settings_versioned.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L537)   |  None  | str   | `glodrik_image_broker`  | `None`  |  None |
| [glodrik_settings_versioned.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L538)   |  None  | str   | `glodrik_image_management_ee`  | `None`  |  None |
| [glodrik_settings_versioned.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L539)   |  None  | str   | `glodrik_images_worker`  | `None`  |  None |
| [glodrik_settings_versioned.6](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L540)   |  None  | str   | `glodrik_containers`  | `None`  |  None |
| [glodrik_settings_versioned.7](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L541)   |  None  | str   | `glodrik_compose`  | `None`  |  None |
| [glodrik_register_host](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L545)   |  false  | str   | `{{ (glodrik_app_hosts ¦ select('in', ansible_play_hosts) ¦ list + glodrik_app_hosts) ¦ first }}`  | `None`  |  Glodrik machine that the installation's machines are registered on |
| [glodrik_register_engine](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L549)   |  false  | str   | `{{ hostvars[glodrik_register_host]['glodrik_container_engine'] ¦ default('podman') }}`  | `None`  |  Container engine of glodrik_register_host |
| [glodrik_register_user](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L553)   |  false  | str   | `{{ hostvars[glodrik_register_host]['glodrik_user'] ¦ default('glodrik') }}`  | `None`  |  Glodrik account on glodrik_register_host |
| [glodrik_register_command](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L557)   |  false  | list   | `[]`  | `None`  |  Command that registers the installation's machines, for the topology and updates from the UI |
| [glodrik_register_command.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L558)   |  None  | str   | `python3.15`  | `None`  |  None |
| [glodrik_register_command.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L559)   |  None  | str   | `-m`  | `None`  |  None |
| [glodrik_register_command.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L560)   |  None  | str   | `glodrik_api`  | `None`  |  None |
| [glodrik_register_command.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L561)   |  None  | str   | `ensure-machines`  | `None`  |  None |
| [glodrik_register_command.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L562)   |  None  | str   | `{{ glodrik_registered_machines ¦ to_json }}`  | `None`  |  None |
| [glodrik_registered_machines](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L567)   |  false  | str   | `<multiline value: literal_strip>`  | `None`  |  The installation's machines with their gateways, as Glodrik shows them |
| [glodrik_gateway_versioned](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L588)   |  false  | list   | `[]`  | `None`  |  Variables of the gateways that follow the release |
| [glodrik_gateway_versioned.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L588)   |  false  | str   | `glodrik_gateway_version`  | `None`  |  Variables of the gateways that follow the release |
| [glodrik_gateway_versioned.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L590)   |  None  | str   | `glodrik_gateway_image`  | `None`  |  None |
| [glodrik_gateway_versioned.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L591)   |  None  | str   | `glodrik_gateway_debug_image`  | `None`  |  None |
<details>
<summary><b>🖇️ Full Descriptions for vars in vars/main.yml</b></summary>
<br>
<b>glodrik_app_hosts:</b> None
<br>
<b>glodrik_database_host:</b> None
<br>
<b>glodrik_hosts_all:</b> None
<br>
<b>glodrik_multi_host:</b> None
<br>
<b>glodrik_ha:</b> None
<br>
<b>glodrik_runs_app:</b> None
<br>
<b>glodrik_worker_hosts:</b> None
<br>
<b>glodrik_runs_worker_only:</b> None
<br>
<b>glodrik_remote_workers:</b> None
<br>
<b>glodrik_internal_tls:</b> None
<br>
<b>glodrik_valkey_tls:</b> Its replicas and Sentinels with several Glodrik machines; workers on other machines with one.
<br>
<b>glodrik_valkey_worker_port:</b> Beside its own port, which only the containers on its machine reach, without TLS.
<br>
<b>glodrik_worker_addresses:</b> None
<br>
<b>glodrik_runs_postgres:</b> None
<br>
<b>glodrik_runs_valkey:</b> None
<br>
<b>glodrik_sentinel_hosts:</b> Each Glodrik machine, and with two the database's as the third.
<br>
<b>glodrik_runs_sentinel:</b> None
<br>
<b>glodrik_sentinel_quorum:</b> None
<br>
<b>glodrik_names:</b> None
<br>
<b>glodrik_named_hosts:</b> None
<br>
<b>glodrik_peer_addresses:</b> None
<br>
<b>glodrik_host_containers:</b> None
<br>
<b>glodrik_host_container_settings:</b> None
<br>
<b>glodrik_backend_services:</b> None
<br>
<b>glodrik_compose_backend_services:</b> None
<br>
<b>glodrik_local_backends:</b> Not Valkey with several machines: the API and the worker find its primary through the Sentinels.
<br>
<b>glodrik_instance_name:</b> The machine's own with several and on a machine that runs only a worker, the container's with one.
<br>
<b>glodrik_own_host:</b> Rootless containers can't reach the machine's own address, but its host-gateway.
<br>
<b>glodrik_machine_hosts:</b> The addresses that the firewall lets in; Docker's containers don't read the machine's /etc/hosts.
<br>
<b>glodrik_machine_add_hosts:</b> None
<br>
<b>glodrik_peer_network:</b> None
<br>
<b>glodrik_internal_dir:</b> None
<br>
<b>glodrik_internal_ca_volumes:</b> None
<br>
<b>glodrik_internal_ca_volumes.0:</b> None
<br>
<b>glodrik_internal_tls_volumes:</b> None
<br>
<b>glodrik_compose_internal_ca_volumes:</b> None
<br>
<b>glodrik_compose_internal_ca_volumes.0:</b> None
<br>
<b>glodrik_compose_internal_tls_volumes:</b> None
<br>
<b>glodrik_api_task_volumes:</b> None
<br>
<b>glodrik_library_dir_owner:</b> The API's user: glodrik_user with Podman, its ID in the account's /etc/subuid range with Docker.
<br>
<b>glodrik_library_volume:</b> None
<br>
<b>glodrik_postgres_tls_command:</b> None
<br>
<b>glodrik_sentinel_command:</b> Sentinel writes what it learns into its configuration, so its first one is only copied.
<br>
<b>glodrik_compose_api_depends_on:</b> None
<br>
<b>glodrik_compose_host:</b> None
<br>
<b>glodrik_compose_services:</b> None
<br>
<b>glodrik_compose_secrets_used:</b> None
<br>
<b>glodrik_shared_files:</b> None
<br>
<b>glodrik_shared_dirs:</b> None
<br>
<b>glodrik_host_images:</b> None
<br>
<b>glodrik_worker_only_images:</b> None
<br>
<b>glodrik_app_only_keys:</b> The gateways' signing key, Glodrik's HTTPS key and the installer's CA key.
<br>
<b>glodrik_app_only_keys.0:</b> None
<br>
<b>glodrik_app_only_keys.1:</b> None
<br>
<b>glodrik_app_only_keys.2:</b> None
<br>
<b>glodrik_app_only_keys.3:</b> None
<br>
<b>glodrik_host_shared_files:</b> A machine that runs only a worker gets Glodrik's certificate and the installer's CA, to trust them.
<br>
<b>glodrik_sentinel_cli:</b> None
<br>
<b>glodrik_valkey_cli_local:</b> None
<br>
<b>glodrik_valkey_cli:</b> None
<br>
<b>glodrik_valkey_cli.0:</b> None
<br>
<b>glodrik_valkey_cli.1:</b> None
<br>
<b>glodrik_valkey_cli.2:</b> None
<br>
<b>glodrik_valkey_cli.3:</b> None
<br>
<b>glodrik_valkey_cli.4:</b> None
<br>
<b>glodrik_valkey_cli.5:</b> None
<br>
<b>glodrik_valkey_tls_settings:</b> Clients need no certificate of their own: they sign in with the password.
<br>
<b>glodrik_valkey_tls_settings.0:</b> None
<br>
<b>glodrik_valkey_tls_settings.1:</b> None
<br>
<b>glodrik_valkey_tls_settings.2:</b> None
<br>
<b>glodrik_valkey_tls_settings.3:</b> None
<br>
<b>glodrik_valkey_tls_settings.4:</b> None
<br>
<b>glodrik_worker_only_secrets:</b> None
<br>
<b>glodrik_worker_only_secrets.0:</b> None
<br>
<b>glodrik_worker_only_secrets.1:</b> None
<br>
<b>glodrik_backend_secrets:</b> None
<br>
<b>glodrik_schema_newer_message:</b> None
<br>
<b>glodrik_update_check_command:</b> Not counting this machine's names, and those of its containers from before it had others.
<br>
<b>glodrik_app_services:</b> Without the proxy, which shows the maintenance page meanwhile.
<br>
<b>glodrik_app_services.0:</b> None
<br>
<b>glodrik_app_services.1:</b> None
<br>
<b>glodrik_app_services.2:</b> None
<br>
<b>glodrik_host_services:</b> None
<br>
<b>glodrik_maintenance_flag:</b> Also glodrikctl's, in the runtime directory, which is cleared at boot.
<br>
<b>glodrik_update_flag:</b> A run that stops on its way, such as at the update check, leaves its changes written; the next run
<br>
<b>glodrik_url_host:</b> None
<br>
<b>glodrik_host_request_listener:</b> None
<br>
<b>glodrik_worker_listener:</b> None
<br>
<b>glodrik_web_ports:</b> None
<br>
<b>glodrik_internal_ports:</b> Valkey and the Sentinels for the machines in glodrik_workers too.
<br>
<b>glodrik_ports:</b> None
<br>
<b>glodrik_proxy_ports:</b> None
<br>
<b>glodrik_home:</b> None
<br>
<b>glodrik_environment:</b> None
<br>
<b>glodrik_environment.XDG_RUNTIME_DIR:</b> None
<br>
<b>glodrik_environment.DBUS_SESSION_BUS_ADDRESS:</b> None
<br>
<b>glodrik_environment.DOCKER_HOST:</b> None
<br>
<b>glodrik_tls_subject_alt_name:</b> With several machines, glodrik_url's and each machine's, as they share it.
<br>
<b>glodrik_tls_names:</b> None
<br>
<b>glodrik_internal_subject_alt_name:</b> None
<br>
<b>glodrik_internal_subject_alt_name.0:</b> None
<br>
<b>glodrik_network_names:</b> None
<br>
<b>glodrik_api_container:</b> None
<br>
<b>glodrik_worker_container:</b> None
<br>
<b>glodrik_valkey_container:</b> None
<br>
<b>glodrik_api_networks:</b> None
<br>
<b>glodrik_registry_logins:</b> None
<br>
<b>glodrik_registry_logins.podman:</b> None
<br>
<b>glodrik_registry_logins.docker:</b> None
<br>
<b>glodrik_secrets_dir:</b> None
<br>
<b>glodrik_docker_secret_users:</b> None
<br>
<b>glodrik_docker_secret_users.glodrik-postgres-password:</b> None
<br>
<b>glodrik_docker_secret_users.glodrik-postgres-tls-key:</b> None
<br>
<b>glodrik_compose_app_services:</b> None
<br>
<b>glodrik_compose_app_services.0:</b> None
<br>
<b>glodrik_compose_app_services.1:</b> None
<br>
<b>glodrik_compose_app_services.2:</b> None
<br>
<b>glodrik_compose_host_services:</b> None
<br>
<b>glodrik_api_secrets:</b> None
<br>
<b>glodrik_api_secrets.GLODRIK_DATABASE_URL_FILE:</b> None
<br>
<b>glodrik_api_secrets.GLODRIK_VALKEY_URL_FILE:</b> None
<br>
<b>glodrik_api_secrets.GLODRIK_WORKER_TOKEN_FILE:</b> None
<br>
<b>glodrik_api_secrets.GLODRIK_SECRET_KEY_FILE:</b> None
<br>
<b>glodrik_api_secrets.GLODRIK_CA_KEY:</b> None
<br>
<b>glodrik_worker_secrets:</b> None
<br>
<b>glodrik_worker_secrets.GLODRIK_VALKEY_URL_FILE:</b> None
<br>
<b>glodrik_worker_secrets.GLODRIK_WORKER_TOKEN_FILE:</b> None
<br>
<b>glodrik_admin_environment:</b> None
<br>
<b>glodrik_machines:</b> None
<br>
<b>glodrik_settings_skipped:</b> The first admin's password, and what the playbook passes to the role.
<br>
<b>glodrik_settings_skipped.0:</b> None
<br>
<b>glodrik_settings_skipped.1:</b> None
<br>
<b>glodrik_settings_skipped.2:</b> None
<br>
<b>glodrik_settings_skipped.3:</b> None
<br>
<b>glodrik_settings_secret:</b> None
<br>
<b>glodrik_settings_secret.0:</b> None
<br>
<b>glodrik_settings_secret.1:</b> None
<br>
<b>glodrik_settings_secret.2:</b> None
<br>
<b>glodrik_settings_secret.3:</b> None
<br>
<b>glodrik_settings_versioned:</b> None
<br>
<b>glodrik_settings_versioned.0:</b> None
<br>
<b>glodrik_settings_versioned.1:</b> None
<br>
<b>glodrik_settings_versioned.2:</b> None
<br>
<b>glodrik_settings_versioned.3:</b> None
<br>
<b>glodrik_settings_versioned.4:</b> None
<br>
<b>glodrik_settings_versioned.5:</b> None
<br>
<b>glodrik_settings_versioned.6:</b> None
<br>
<b>glodrik_settings_versioned.7:</b> None
<br>
<b>glodrik_register_host:</b> None
<br>
<b>glodrik_register_engine:</b> None
<br>
<b>glodrik_register_user:</b> None
<br>
<b>glodrik_register_command:</b> None
<br>
<b>glodrik_register_command.0:</b> None
<br>
<b>glodrik_register_command.1:</b> None
<br>
<b>glodrik_register_command.2:</b> None
<br>
<b>glodrik_register_command.3:</b> None
<br>
<b>glodrik_register_command.4:</b> None
<br>
<b>glodrik_registered_machines:</b> The version only of those in this run. fixed has the variables that hold a machine back from updates.
<br>
<b>glodrik_gateway_versioned:</b> None
<br>
<b>glodrik_gateway_versioned.0:</b> None
<br>
<b>glodrik_gateway_versioned.1:</b> None
<br>
<b>glodrik_gateway_versioned.2:</b> None
<br>
<br>
</details>


## Tasks

Description of all tasks and used modules.


#### File: tasks/config.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Look at the directory for the Library's collections | ansible.builtin.stat | True |
| Require the directory for the Library's collections, owned by the API's user | ansible.builtin.assert | True |
| Create the directory for the user units | ansible.builtin.file | False |
| Give the worker the certificates for Glodrik's own address | ansible.builtin.copy | True |
| Configure the worker without certificates for Glodrik's own address | ansible.builtin.copy | True |
| Give the API the CA certificates for the Library's S3 server | ansible.builtin.copy | True |
| Configure the API without CA certificates for the Library's S3 server | ansible.builtin.copy | True |
| Give the API the CA certificates for an external database | ansible.builtin.copy | True |
| Configure the API without CA certificates for an external database | ansible.builtin.copy | True |
| Check for container registry credentials | ansible.builtin.stat | False |
| Configure the worker to use the saved registry credentials | ansible.builtin.copy | True |
| Configure the worker for downloads without registry credentials | ansible.builtin.copy | True |
| Configure the web proxy | ansible.builtin.template | True |
| Configure how the web proxy reaches the API | ansible.builtin.copy | True |
| Check whether the service configuration has changed | ansible.builtin.set_fact | False |

#### File: tasks/containers.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the Glodrik containers | ansible.builtin.include_tasks | False |
| Check for an update that an earlier run left unfinished | ansible.builtin.stat | False |
| Check whether the changes require a Glodrik restart | ansible.builtin.set_fact | False |
| Keep the update pending until this run finishes it | ansible.builtin.copy | True |
| Start and update the database | ansible.builtin.include_tasks | False |
| Create the initial admin account | ansible.builtin.include_tasks | True |
| Record that the initial admin setup is complete | ansible.builtin.copy | True |
| Start Glodrik | ansible.builtin.include_tasks | False |
| Make a new machine's job queue a replica of the primary | ansible.builtin.include_tasks | True |
| Make the Sentinel forget machines that left | ansible.builtin.include_tasks | True |
| End the maintenance page | ansible.builtin.file | True |
| Wait for Glodrik to respond over HTTPS | ansible.builtin.uri | True |
| Wait for Glodrik to respond over HTTPS with the PROXY protocol | ansible.builtin.script | True |
| Finish the pending update | ansible.builtin.file | False |
| Record the container images of this successful installation | ansible.builtin.include_role | False |
| Record the installed Glodrik version | ansible.builtin.copy | False |

#### File: tasks/docker_admin.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create the initial admin account | community.docker.docker_compose_v2_run | False |

#### File: tasks/docker_database.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Start the database and job queue | community.docker.docker_compose_v2 | True |
| Check that the other machines run a release this one works beside | community.docker.docker_compose_v2_run | True |
| Refuse the update while another machine runs a release too old | ansible.builtin.assert | False |
| Show the maintenance page during the update | ansible.builtin.include_tasks | True |
| Restart the proxy with its new settings for the maintenance page | community.docker.docker_compose_v2 | True |
| Stop Glodrik services before applying the changes | community.docker.docker_compose_v2 | True |
| Restart the database and job queue with their changes | community.docker.docker_compose_v2 | True |
| Check whether the database needs an update | community.docker.docker_compose_v2_run | True |
| Note whether the database needs an update | ansible.builtin.set_fact | False |
| Show the maintenance page during the database update | ansible.builtin.include_tasks | True |
| Stop Glodrik services before updating the database | community.docker.docker_compose_v2 | True |
| Update the Glodrik database | community.docker.docker_compose_v2_run | True |

#### File: tasks/docker_machines.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Register the installation's machines | community.docker.docker_compose_v2_exec | False |

#### File: tasks/docker_prepare.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the web proxies to find Glodrik services | ansible.builtin.copy | True |
| Configure the system calls the worker may use | ansible.builtin.copy | True |
| Configure the Glodrik containers | ansible.builtin.include_role | False |
| Note whether the container configuration has changed | ansible.builtin.set_fact | False |

#### File: tasks/docker_secrets_read.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Look for existing installation secrets | ansible.builtin.find | False |
| Load existing installation secrets | ansible.builtin.slurp | False |
| Collect the secrets of the existing installation | ansible.builtin.set_fact | False |
| Look for an existing database | community.docker.docker_volume_info | False |
| Note whether there is a database | ansible.builtin.set_fact | False |

#### File: tasks/docker_secrets_store.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create the directory for the secrets | ansible.builtin.file | False |
| Store the secrets required by Glodrik | ansible.builtin.copy | False |
| Remove the secrets that a machine running only a worker doesn't need | ansible.builtin.file | True |
| Give the API the signing key for gateway access | ansible.builtin.copy | True |

#### File: tasks/docker_start.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Start the Glodrik application services | community.docker.docker_compose_v2 | True |
| Start the proxy | community.docker.docker_compose_v2 | True |
| Download the container images the worker needs | community.docker.docker_compose_v2_exec | True |

#### File: tasks/machines.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Find the Glodrik account on the Glodrik machine | ansible.builtin.getent | False |
| Register the installation's machines in Glodrik | ansible.builtin.include_tasks | False |

#### File: tasks/main.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Open Glodrik’s ports | ansible.builtin.include_role | False |
| Download Glodrik’s container images | ansible.builtin.include_role | False |
| Take the files that the machines share, and this machine's certificate between them | ansible.builtin.include_tasks | False |
| Set up configuration and certificates | ansible.builtin.include_tasks | True |
| Set up installation secrets | ansible.builtin.include_tasks | False |
| Configure and start Glodrik services | ansible.builtin.include_tasks | False |
| Save the settings for updates without the inventory | ansible.builtin.include_role | True |
| Show where Glodrik runs | ansible.builtin.debug | True |

#### File: tasks/maintenance.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create the directory of the maintenance flag | ansible.builtin.file | False |
| Show the maintenance page | ansible.builtin.copy | False |

#### File: tasks/podman_admin.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create the initial admin account | containers.podman.podman_container | False |

#### File: tasks/podman_database.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Start the database and job queue | ansible.builtin.systemd_service | False |
| Check that the other machines run a release this one works beside | containers.podman.podman_container | True |
| Refuse the update while another machine runs a release too old | ansible.builtin.assert | False |
| Show the maintenance page during the update | ansible.builtin.include_tasks | True |
| Restart the proxy with its new settings for the maintenance page | ansible.builtin.systemd_service | True |
| Stop Glodrik services before applying the changes | ansible.builtin.systemd_service | True |
| Restart the database and job queue with their changes | ansible.builtin.systemd_service | True |
| Check whether the database needs an update | containers.podman.podman_container | True |
| Note whether the database needs an update | ansible.builtin.set_fact | False |
| Show the maintenance page during the database update | ansible.builtin.include_tasks | True |
| Stop Glodrik services before updating the database | ansible.builtin.systemd_service | True |
| Update the Glodrik database | containers.podman.podman_container | True |

#### File: tasks/podman_machines.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Register the installation's machines | containers.podman.podman_container_exec | False |

#### File: tasks/podman_prepare.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the Glodrik container networks | ansible.builtin.include_role | False |
| Configure persistent storage for Glodrik | ansible.builtin.include_role | False |
| Read the container network settings | containers.podman.podman_network_info | False |
| Configure the web proxies to find Glodrik services | ansible.builtin.template | True |
| Configure the Glodrik HTTPS listener | ansible.builtin.template | True |
| Configure the Glodrik containers | ansible.builtin.include_role | False |
| Note whether the container configuration has changed | ansible.builtin.set_fact | False |

#### File: tasks/podman_secrets_read.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Load existing installation secrets | containers.podman.podman_secret_info | False |
| Collect the secrets of the existing installation | ansible.builtin.set_fact | False |
| Look for an existing database | containers.podman.podman_volume_info | False |
| Note whether there is a database | ansible.builtin.set_fact | False |

#### File: tasks/podman_secrets_store.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Store the secrets required by Glodrik | containers.podman.podman_secret | False |
| Remove the secrets that a machine running only a worker doesn't need | containers.podman.podman_secret | True |

#### File: tasks/podman_start.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Start the Glodrik application services | ansible.builtin.systemd_service | False |
| Enable the HTTPS listener at boot, with its current ports | ansible.builtin.systemd_service | True |
| Start the proxy | ansible.builtin.systemd_service | True |
| Download the container images the worker needs | containers.podman.podman_container_exec | True |

#### File: tasks/preflight.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Read the installed Glodrik version | ansible.builtin.slurp | False |
| Make sure this installer isn't older than the installed Glodrik | ansible.builtin.assert | False |
| Allow one machine for the database | ansible.builtin.assert | False |
| Use either the installer's PostgreSQL or an external one | ansible.builtin.assert | True |
| Require a database that all Glodrik machines reach | ansible.builtin.assert | True |
| Require storage for the Library that all Glodrik machines share | ansible.builtin.assert | True |
| Require three Sentinels | ansible.builtin.assert | True |
| Require the load balancer's address, the same for all Glodrik machines | ansible.builtin.assert | True |
| Require names the other machines reach this one by | ansible.builtin.assert | True |
| Require the worker port for the machines that run only a worker | ansible.builtin.assert | True |
| Require both keys for the Library's bucket or neither | ansible.builtin.assert | False |

#### File: tasks/saved_secrets.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Find the Glodrik account | ansible.builtin.getent | False |
| Read the installation's secrets | ansible.builtin.include_tasks | False |
| Take the settings from them | ansible.builtin.set_fact | False |

#### File: tasks/secrets.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Put together the secrets required by Glodrik | ansible.builtin.set_fact | False |
| Store the secrets required by Glodrik | ansible.builtin.include_tasks | False |
| Remove legacy configuration files after migrating installation secrets | ansible.builtin.file | False |

#### File: tasks/sentinel_forget.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Read the Sentinels and replicas that this machine's Sentinel knows | ansible.builtin.command | False |
| Make this machine's Sentinel forget machines that left | ansible.builtin.command | True |

#### File: tasks/shared.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Install the packages for creating certificates | ansible.builtin.package | False |
| Look up the addresses of the machines that aren't in this run | ansible.builtin.setup | True |
| Read the secrets of the existing installation | ansible.builtin.include_tasks | False |
| Check for secrets from an older installation | ansible.builtin.slurp | False |
| Collect the secrets from an older installation or a backup | ansible.builtin.set_fact | False |
| Require the saved password for an existing database | ansible.builtin.assert | True |
| Ask the Sentinel for the job queue's primary | ansible.builtin.command | True |
| Note the job queue's primary that this machine's Sentinel names | ansible.builtin.set_fact | False |
| Choose the machine whose secrets and shared files all machines take | ansible.builtin.set_fact | False |
| Require a machine with Glodrik's secrets in this run | ansible.builtin.assert | False |
| Keep the installation's secrets and make the missing ones | ansible.builtin.set_fact | True |
| Make the files that the machines share, if missing | ansible.builtin.include_tasks | True |
| Read the files that the machines share | ansible.builtin.slurp | True |
| Note the files that the machines share | ansible.builtin.set_fact | True |
| Note the address of the worker port | ansible.builtin.set_fact | False |
| Note the address the worker of a machine of its own reaches Glodrik by | ansible.builtin.set_fact | False |
| Require the worker port's address for a machine that runs only a worker | ansible.builtin.assert | True |
| Check whether the initial admin account was already set up | ansible.builtin.stat | False |
| Validate the password for the initial admin account | ansible.builtin.assert | True |

#### File: tasks/shared_copy.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create the directories of the files that the machines share | ansible.builtin.include_tasks | False |
| Copy the files that the machines share | ansible.builtin.copy | False |
| Remove the keys that a machine running only a worker doesn't need | ansible.builtin.file | True |
| Create this machine's key for the connections between the machines | community.crypto.openssl_privatekey | True |
| Prepare this machine's certificate for the connections between the machines | community.crypto.openssl_csr_pipe | True |
| Sign this machine's certificate for the connections between the machines | community.crypto.x509_certificate | True |
| Read this machine's key for the connections between the machines | ansible.builtin.slurp | True |
| Note whether the shared files or the certificates changed | ansible.builtin.set_fact | False |

#### File: tasks/shared_dirs.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create the directories of the files that the machines share | ansible.builtin.file | False |

#### File: tasks/shared_files.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create the directories of the files that the machines share | ansible.builtin.include_tasks | False |
| Check for an existing signing key for gateway access | ansible.builtin.stat | True |
| Keep the existing signing key private, as ssh-keygen requires | ansible.builtin.file | True |
| Set up the signing key for gateway access | community.crypto.openssh_keypair | True |
| Check for an existing HTTPS certificate | ansible.builtin.stat | True |
| Create the HTTPS certificate key | community.crypto.openssl_privatekey | True |
| Prepare the HTTPS certificate for the configured hostname | community.crypto.openssl_csr_pipe | True |
| Create a self-signed HTTPS certificate | community.crypto.x509_certificate | True |
| Check for an existing CA for the connections between the machines | ansible.builtin.stat | True |
| Create the key of the CA for the connections between the machines | community.crypto.openssl_privatekey | True |
| Prepare the certificate of the CA for the connections between the machines | community.crypto.openssl_csr_pipe | True |
| Create the CA for the connections between the machines | community.crypto.x509_certificate | True |

#### File: tasks/valkey_join.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Read this machine's role in the job queue | ansible.builtin.command | False |
| Make this machine's job queue a replica of the primary | ansible.builtin.command | True |







## Dependencies

This role requires the following other roles (see meta/defaults.yml):

None.
## Author Information
René Koch

#### License

AGPL-3.0-or-later

#### Minimum Ansible Version

2.16

#### Platforms

- **EL**:
  - 10

<!-- DOCSIBLE END -->
