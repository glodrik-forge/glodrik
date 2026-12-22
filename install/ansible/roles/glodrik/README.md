<!-- DOCSIBLE START -->


# 📃 Role documentation - glodrik

Brief documentation of role **glodrik**.



Installs or updates Glodrik on one machine with rootless Podman or Docker


| Role information                | Value           |
|--------------------- |-----------------|
| Last dev update      | 2026-12-22 |
| Last release         | 2026-12-20 |
| README update        | 2026-12-22 |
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
    - **Type**: list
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
  
  
  

  - **glodrik_app_services**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Glodrik service shutdown order
  
  
  

  - **glodrik_maintenance_flag**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: File that makes the proxy show the maintenance page
  
  
  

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
  
  
  

  - **glodrik_ports**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Ports the proxy opens, with the addresses that may connect
  
  
  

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
    - **Type**: list
    - **Default**: none
    - **Description**: Hostname or IP address on the generated HTTPS certificate
  
  
  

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
| [glodrik_url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L45)   |  false  | str   | `https://{{ glodrik_name }}:{{ glodrik_port }}`  | `None`  |  Public URL users open to reach Glodrik |
| [glodrik_proxy_trusted](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L49)   |  false  | list   | `[]`  | `None`  |  Load balancers in front of Glodrik (addresses or networks) whose client addresses the proxy uses |
| [glodrik_proxy_protocol](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L53)   |  false  | bool   | `False`  | `None`  |  The load balancers send the PROXY protocol instead of X-Forwarded-For |
| [glodrik_host_request_port](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L61)   |  false  | int   | `0`  | `None`  |  HTTPS port for host requests (0 for none) |
| [glodrik_host_request_sources](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L66)   |  false  | list   | `[]`  | `None`  |  Addresses that may connect to the host request port |
| [glodrik_host_request_url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L71)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Address hosts send their requests to |
| [glodrik_local_names](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L79)   |  false  | list   | `[]`  | `None`  |  Names the worker's jobs reach on this machine |
| [glodrik_local_names.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L79)   |  false  | str   | `{{ glodrik_url_host if glodrik_url_host == glodrik_name and glodrik_url_host is not ansible.builtin.match('^[0-9.]+$¦.*:') else '' }}`  | `None`  |  Names the worker's jobs reach on this machine |
| [glodrik_trusted_certificates](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L89)   |  false  | str   | `{{ glodrik_home }}/.config/glodrik/tls/tls.crt`  | `None`  |  Certificates the worker's jobs trust for Glodrik's own address |
| [glodrik_library_s3_bucket](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L94)   |  false  | str   | ``  | `None`  |  S3-compatible bucket for the Library's collections |
| [glodrik_library_s3_endpoint](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L99)   |  false  | str   | ``  | `None`  |  Address of the S3 server |
| [glodrik_library_s3_region](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L103)   |  false  | str   | ``  | `None`  |  Region of the bucket |
| [glodrik_library_s3_prefix](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L107)   |  false  | str   | ``  | `None`  |  Prefix of the Library's files in the bucket |
| [glodrik_library_s3_access_key](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L112)   |  false  | str   | ``  | `None`  |  Access key for the bucket |
| [glodrik_library_s3_secret_key](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L116)   |  false  | str   | ``  | `None`  |  Secret key for the bucket |
| [glodrik_library_s3_ca](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L121)   |  false  | str   | ``  | `None`  |  CA certificates for the S3 server |
| [glodrik_secrets_driver](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L126)   |  false  | str   | ``  | `None`  |  Podman secret storage driver (Podman only) |
| [glodrik_secrets_driver_opts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L130)   |  false  | dict   | `{}`  | `None`  |  Options for the selected secret storage driver (Podman only) |
| [glodrik_image_auth_file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L135)   |  false  | str   | ``  | `None`  |  Registry credentials file for installer image downloads |
| [glodrik_image_ghcr_registry](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L139)   |  false  | str   | `ghcr.io/glodrik-forge`  | `None`  |  Registry and repository prefix for Glodrik images |
| [glodrik_image_hummingbird_registry](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L143)   |  false  | str   | `quay.io/hummingbird`  | `None`  |  Registry and repository prefix for PostgreSQL, Valkey and nginx images |
| [glodrik_version](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L148)   |  false  | str   | `{{ lookup('ansible.builtin.file', playbook_dir ~ '/VERSION') }}`  | `None`  |  Version of Glodrik's images |
| [glodrik_image_postgresql](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L152)   |  false  | str   | `{{ glodrik_image_hummingbird_registry }}/postgresql:19`  | `None`  |  PostgreSQL database image |
| [glodrik_image_valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L156)   |  false  | str   | `{{ glodrik_image_hummingbird_registry }}/valkey:9`  | `None`  |  Valkey job queue image |
| [glodrik_image_debug](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L160)   |  false  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-debug:{{ glodrik_version }}`  | `None`  |  Troubleshooting image for glodrikctl debug |
| [glodrik_images](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L164)   |  false  | list   | `[]`  | `None`  |  Container images to download on the Glodrik host |
| [glodrik_images.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L165)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-api:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_images.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L166)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-worker:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_images.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L167)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_images.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L168)   |  None  | str   | `{{ glodrik_image_postgresql }}`  | `None`  |  None |
| [glodrik_images.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L169)   |  None  | str   | `{{ glodrik_image_valkey }}`  | `None`  |  None |
| [glodrik_images.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L170)   |  None  | str   | `{{ glodrik_image_debug }}`  | `None`  |  None |
| [glodrik_image_broker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L174)   |  false  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-broker:{{ glodrik_version }}`  | `None`  |  SSH connection broker image for jobs |
| [glodrik_image_management_ee](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L178)   |  false  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-management-ee:{{ glodrik_version }}`  | `None`  |  Default execution environment image for sync jobs |
| [glodrik_images_worker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L182)   |  false  | list   | `[]`  | `None`  |  Container images to download for the worker |
| [glodrik_images_worker.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L183)   |  None  | str   | `{{ glodrik_image_broker }}`  | `None`  |  None |
| [glodrik_images_worker.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L184)   |  None  | str   | `{{ glodrik_image_management_ee }}`  | `None`  |  None |
| [glodrik_container_networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L189)   |  false  | list   | `[]`  | `None`  |  Container networks for Glodrik services (Podman only) |
| [glodrik_container_networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L190)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.0.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L190)   |  None  | str   | `glodrik-web`  | `None`  |  None |
| [glodrik_container_networks.0.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L191)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L192)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.1.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L192)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_container_networks.1.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L193)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L194)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.2.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L194)   |  None  | str   | `glodrik-db`  | `None`  |  None |
| [glodrik_container_networks.2.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L195)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L196)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.3.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L196)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_container_networks.3.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L197)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L198)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.4.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L198)   |  None  | str   | `glodrik-egress`  | `None`  |  None |
| [glodrik_container_volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L203)   |  false  | list   | `[]`  | `None`  |  Persistent storage volumes for Glodrik services (Podman only) |
| [glodrik_container_volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L204)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_volumes.0.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L204)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_container_volumes.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L205)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_volumes.1.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L205)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_container_volumes.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L206)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_volumes.2.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L206)   |  None  | str   | `glodrik-library`  | `None`  |  None |
| [glodrik_container_volumes.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L207)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_volumes.3.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L207)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_container_volumes_recreate](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L211)   |  false  | bool   | `False`  | `None`  |  Remove changed or unlisted storage volumes and their data (Podman only) |
| [glodrik_containers](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L220)   |  false  | list   | `[]`  | `None`  |  Container settings for Glodrik services |
| [glodrik_containers.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L221)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L221)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_containers.0.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L222)   |  None  | str   | `Glodrik's database`  | `None`  |  None |
| [glodrik_containers.0.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L223)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L224)   |  None  | str   | `{{ glodrik_image_postgresql }}`  | `None`  |  None |
| [glodrik_containers.0.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L225)   |  None  | str   | `glodrik-db.network`  | `None`  |  None |
| [glodrik_containers.0.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L226)   |  None  | str   | `glodrik-postgres.volume:/var/lib/postgresql/data`  | `None`  |  None |
| [glodrik_containers.0.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L227)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.container.Environment.POSTGRES_USER](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L228)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_containers.0.container.Environment.POSTGRES_DB](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L229)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_containers.0.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L230)   |  None  | str   | `glodrik-postgres-password,type=env,target=POSTGRES_PASSWORD`  | `None`  |  None |
| [glodrik_containers.0.container.HealthCmd](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L232)   |  None  | str   | `pg_isready -q -h 127.0.0.1 -U glodrik -d glodrik`  | `None`  |  None |
| [glodrik_containers.0.container.HealthInterval](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L233)   |  None  | str   | `5s`  | `None`  |  None |
| [glodrik_containers.0.container.HealthStartPeriod](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L234)   |  None  | str   | `60s`  | `None`  |  None |
| [glodrik_containers.0.container.Notify](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L235)   |  None  | str   | `healthy`  | `None`  |  None |
| [glodrik_containers.0.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L236)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.service.TimeoutStartSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L237)   |  None  | int   | `900`  | `None`  |  None |
| [glodrik_containers.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L239)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.1.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L239)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_containers.1.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L240)   |  None  | str   | `Glodrik's job queue`  | `None`  |  None |
| [glodrik_containers.1.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L241)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.1.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L242)   |  None  | str   | `{{ glodrik_image_valkey }}`  | `None`  |  None |
| [glodrik_containers.1.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L243)   |  None  | str   | `glodrik-valkey.network`  | `None`  |  None |
| [glodrik_containers.1.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L244)   |  None  | str   | `glodrik-valkey.volume:/data:U`  | `None`  |  None |
| [glodrik_containers.1.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L246)   |  None  | str   | `glodrik-valkey-auth`  | `None`  |  None |
| [glodrik_containers.1.container.Exec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L247)   |  None  | str   | `/run/secrets/glodrik-valkey-auth --dir /data --appendonly yes`  | `None`  |  None |
| [glodrik_containers.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L249)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L249)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_containers.2.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L250)   |  None  | str   | `Glodrik's API`  | `None`  |  None |
| [glodrik_containers.2.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L251)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.unit.Requires](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L252)   |  None  | str   | `glodrik-postgres.service glodrik-valkey.service`  | `None`  |  None |
| [glodrik_containers.2.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L253)   |  None  | str   | `glodrik-postgres.service glodrik-valkey.service`  | `None`  |  None |
| [glodrik_containers.2.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L254)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L255)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-api:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.2.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L256)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.2.container.Network.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L257)   |  None  | str   | `glodrik-api.network`  | `None`  |  None |
| [glodrik_containers.2.container.Network.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L258)   |  None  | str   | `glodrik-db.network`  | `None`  |  None |
| [glodrik_containers.2.container.Network.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L259)   |  None  | str   | `glodrik-valkey.network`  | `None`  |  None |
| [glodrik_containers.2.container.Network.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L260)   |  None  | str   | `glodrik-egress.network`  | `None`  |  None |
| [glodrik_containers.2.container.UserNS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L261)   |  None  | str   | `keep-id:uid=65532,gid=65532`  | `None`  |  None |
| [glodrik_containers.2.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L262)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_URL](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L263)   |  None  | str   | `{{ glodrik_url }}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_CA_KEY](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L264)   |  None  | str   | `/etc/glodrik/ca/user_ca`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_MANAGEMENT_EE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L265)   |  None  | str   | `{{ glodrik_image_management_ee }}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_DIR](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L266)   |  None  | str   | `/var/lib/glodrik/library`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_S3_BUCKET](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L267)   |  None  | str   | `{{ glodrik_library_s3_bucket }}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_S3_ENDPOINT](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L268)   |  None  | str   | `{{ glodrik_library_s3_endpoint }}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_S3_REGION](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L269)   |  None  | str   | `{{ glodrik_library_s3_region }}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_S3_PREFIX](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L270)   |  None  | str   | `{{ glodrik_library_s3_prefix }}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_S3_CA_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L271)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.AWS_SHARED_CREDENTIALS_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L274)   |  None  | str   | `/run/secrets/glodrik-library-s3-credentials`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_HOST_REQUEST_URL](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L275)   |  None  | str   | `{{ glodrik_host_request_url }}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_HOST_REQUEST_SECRET_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L277)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_containers.2.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L279)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L280)   |  None  | str   | `glodrik-database-url,type=env,target=GLODRIK_DATABASE_URL`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L281)   |  None  | str   | `glodrik-valkey-url,type=env,target=GLODRIK_VALKEY_URL`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L282)   |  None  | str   | `glodrik-worker-token,type=env,target=GLODRIK_WORKER_TOKEN`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L283)   |  None  | str   | `glodrik-secret-key,type=env,target=GLODRIK_SECRET_KEY`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L284)   |  None  | str   | `glodrik-library-s3-credentials,uid=65532,gid=65532,mode=0400`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L285)   |  None  | str   | `glodrik-host-request-secret,uid=65532,gid=65532,mode=0400`  | `None`  |  None |
| [glodrik_containers.2.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L286)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.2.container.Volume.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L287)   |  None  | str   | `%h/.config/glodrik/ca:/etc/glodrik/ca:ro,Z`  | `None`  |  None |
| [glodrik_containers.2.container.Volume.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L288)   |  None  | str   | `glodrik-library.volume:/var/lib/glodrik/library:U`  | `None`  |  None |
| [glodrik_containers.2.container.Volume.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L289)   |  None  | str   | `%h/.config/glodrik/library-s3-ca.pem:/etc/glodrik/library-s3-ca.pem:ro,Z`  | `None`  |  None |
| [glodrik_containers.2.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L290)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.service.ExecStartPost](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L293)   |  None  | str   | `-/usr/bin/sync --file-system %h/.local/share/containers/storage`  | `None`  |  None |
| [glodrik_containers.2.service.TimeoutStartSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L295)   |  None  | int   | `900`  | `None`  |  None |
| [glodrik_containers.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L297)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L297)   |  None  | str   | `glodrik-frontend`  | `None`  |  None |
| [glodrik_containers.3.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L298)   |  None  | str   | `Glodrik's web UI`  | `None`  |  None |
| [glodrik_containers.3.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L299)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.unit.Wants](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L300)   |  None  | str   | `glodrik-api.service`  | `None`  |  None |
| [glodrik_containers.3.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L301)   |  None  | str   | `glodrik-api.service`  | `None`  |  None |
| [glodrik_containers.3.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L302)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L303)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.3.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L304)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.3.container.Network.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L305)   |  None  | str   | `glodrik-web.network`  | `None`  |  None |
| [glodrik_containers.3.container.Network.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L306)   |  None  | str   | `glodrik-api.network`  | `None`  |  None |
| [glodrik_containers.3.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L307)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.3.container.Volume.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L308)   |  None  | str   | `%h/.config/glodrik/api-upstream.conf:/etc/nginx/glodrik/api-upstream.conf:ro,z`  | `None`  |  None |
| [glodrik_containers.3.container.Volume.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L309)   |  None  | str   | `%h/.config/glodrik/resolver-glodrik-api.conf:/etc/nginx/glodrik/resolver.conf:ro,z`  | `None`  |  None |
| [glodrik_containers.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L311)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L311)   |  None  | str   | `glodrik-proxy`  | `None`  |  None |
| [glodrik_containers.4.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L312)   |  None  | str   | `Glodrik's reverse proxy (HTTPS)`  | `None`  |  None |
| [glodrik_containers.4.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L313)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.unit.Wants](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L314)   |  None  | str   | `glodrik-frontend.service`  | `None`  |  None |
| [glodrik_containers.4.unit.Requires](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L315)   |  None  | str   | `glodrik-proxy.socket`  | `None`  |  None |
| [glodrik_containers.4.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L316)   |  None  | str   | `glodrik-frontend.service glodrik-proxy.socket`  | `None`  |  None |
| [glodrik_containers.4.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L317)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L319)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.4.container.Entrypoint](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L320)   |  None  | str   | `/usr/sbin/nginx`  | `None`  |  None |
| [glodrik_containers.4.container.Exec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L321)   |  None  | str   | `-e /dev/stderr`  | `None`  |  None |
| [glodrik_containers.4.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L322)   |  None  | str   | `glodrik-web.network`  | `None`  |  None |
| [glodrik_containers.4.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L324)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.container.Environment.NGINX](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L325)   |  None  | str   | `{{ range(3, 3 + 2 * glodrik_proxy_ports ¦ length) ¦ join(';') }};`  | `None`  |  None |
| [glodrik_containers.4.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L327)   |  None  | str   | `glodrik-host-request-header,uid=65532,gid=65532,mode=0400`  | `None`  |  None |
| [glodrik_containers.4.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L328)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.4.container.Volume.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L329)   |  None  | str   | `%h/.config/glodrik/nginx.conf:/etc/nginx/nginx.conf:ro,Z`  | `None`  |  None |
| [glodrik_containers.4.container.Volume.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L330)   |  None  | str   | `%h/.config/glodrik/resolver-glodrik-web.conf:/etc/nginx/glodrik/resolver.conf:ro,z`  | `None`  |  None |
| [glodrik_containers.4.container.Volume.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L331)   |  None  | str   | `%h/.config/glodrik/tls:/etc/nginx/tls:ro,Z`  | `None`  |  None |
| [glodrik_containers.4.container.Volume.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L333)   |  None  | str   | `%t/glodrik:/run/glodrik:ro,z`  | `None`  |  None |
| [glodrik_containers.4.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L334)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.service.ExecStartPre](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L335)   |  None  | str   | `/usr/bin/mkdir -p %t/glodrik`  | `None`  |  None |
| [glodrik_containers.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L337)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L337)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_containers.5.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L338)   |  None  | str   | `Glodrik's worker`  | `None`  |  None |
| [glodrik_containers.5.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L339)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.unit.Requires](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L340)   |  None  | str   | `glodrik-valkey.service`  | `None`  |  None |
| [glodrik_containers.5.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L341)   |  None  | str   | `glodrik-valkey.service glodrik-api.service`  | `None`  |  None |
| [glodrik_containers.5.unit.Wants](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L342)   |  None  | str   | `glodrik-api.service`  | `None`  |  None |
| [glodrik_containers.5.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L343)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L344)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-worker:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.5.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L345)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.5.container.Network.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L346)   |  None  | str   | `glodrik-valkey.network`  | `None`  |  None |
| [glodrik_containers.5.container.Network.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L347)   |  None  | str   | `glodrik-egress.network`  | `None`  |  None |
| [glodrik_containers.5.container.AddHost](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L348)   |  None  | str   | `{{ glodrik_local_names ¦ select ¦ product(['host-gateway']) ¦ map('join', ':') ¦ list }}`  | `None`  |  None |
| [glodrik_containers.5.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L349)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.GLODRIK_API_URL](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L350)   |  None  | str   | `http://glodrik-api:8000`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.GLODRIK_BROKER_IMAGE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L351)   |  None  | str   | `{{ glodrik_image_broker }}`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.GLODRIK_MANAGEMENT_EE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L352)   |  None  | str   | `{{ glodrik_image_management_ee }}`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.REGISTRY_AUTH_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L354)   |  None  | str   | `/etc/glodrik/registry-auth.json`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.GLODRIK_TRUSTED_CA](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L355)   |  None  | str   | `/etc/glodrik/trusted-ca.pem`  | `None`  |  None |
| [glodrik_containers.5.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L356)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.5.container.Secret.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L357)   |  None  | str   | `glodrik-valkey-url,type=env,target=GLODRIK_VALKEY_URL`  | `None`  |  None |
| [glodrik_containers.5.container.Secret.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L358)   |  None  | str   | `glodrik-worker-token,type=env,target=GLODRIK_WORKER_TOKEN`  | `None`  |  None |
| [glodrik_containers.5.container.SecurityLabelType](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L362)   |  None  | str   | `container_engine_t`  | `None`  |  None |
| [glodrik_containers.5.container.Unmask](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L363)   |  None  | str   | `ALL`  | `None`  |  None |
| [glodrik_containers.5.container.AddDevice](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L364)   |  None  | str   | `/dev/net/tun`  | `None`  |  None |
| [glodrik_containers.5.container.Tmpfs](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L365)   |  None  | str   | `/run/user/65532:rw,mode=0700,U`  | `None`  |  None |
| [glodrik_containers.5.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L366)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.5.container.Volume.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L367)   |  None  | str   | `glodrik-worker.volume:/var/lib/glodrik`  | `None`  |  None |
| [glodrik_containers.5.container.Volume.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L368)   |  None  | str   | `%h/.config/glodrik/registry-auth.json:/etc/glodrik/registry-auth.json:ro,Z`  | `None`  |  None |
| [glodrik_containers.5.container.Volume.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L369)   |  None  | str   | `%h/.config/glodrik/trusted-ca.pem:/etc/glodrik/trusted-ca.pem:ro,Z`  | `None`  |  None |
| [glodrik_containers.5.container.StopTimeout](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L371)   |  None  | int   | `300`  | `None`  |  None |
| [glodrik_containers.5.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L372)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.service.TimeoutStopSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L373)   |  None  | int   | `330`  | `None`  |  None |
| [glodrik_compose](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L377)   |  false  | dict   | `{}`  | `None`  |  Compose project of Glodrik (Docker only) |
| [glodrik_compose.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L378)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_compose.services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L379)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.postgres](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L380)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.postgres.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L381)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_compose.services.postgres.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L382)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_compose.services.postgres.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L383)   |  None  | str   | `{{ glodrik_image_postgresql }}`  | `None`  |  None |
| [glodrik_compose.services.postgres.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L384)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.postgres.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L385)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.postgres.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L385)   |  None  | str   | `db`  | `None`  |  None |
| [glodrik_compose.services.postgres.environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L386)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.postgres.environment.POSTGRES_USER](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L387)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_compose.services.postgres.environment.POSTGRES_DB](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L388)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_compose.services.postgres.environment.POSTGRES_PASSWORD_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L389)   |  None  | str   | `/run/secrets/glodrik-postgres-password`  | `None`  |  None |
| [glodrik_compose.services.postgres.environment.PGDATA](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L390)   |  None  | str   | `/var/lib/postgresql/data`  | `None`  |  None |
| [glodrik_compose.services.postgres.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L391)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.postgres.secrets.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L391)   |  None  | str   | `glodrik-postgres-password`  | `None`  |  None |
| [glodrik_compose.services.postgres.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L392)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.postgres.volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L392)   |  None  | str   | `postgres:/var/lib/postgresql`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L393)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | str   | `CMD`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | str   | `pg_isready`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | str   | `-q`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | str   | `-h`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | str   | `127.0.0.1`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | str   | `-U`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.6](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.7](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | str   | `-d`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.test.8](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L394)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.interval](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L395)   |  None  | str   | `5s`  | `None`  |  None |
| [glodrik_compose.services.postgres.healthcheck.start_period](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L396)   |  None  | str   | `60s`  | `None`  |  None |
| [glodrik_compose.services.valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L398)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.valkey.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L399)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_compose.services.valkey.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L400)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_compose.services.valkey.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L401)   |  None  | str   | `{{ glodrik_image_valkey }}`  | `None`  |  None |
| [glodrik_compose.services.valkey.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L402)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.valkey.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L403)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.valkey.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L403)   |  None  | str   | `valkey`  | `None`  |  None |
| [glodrik_compose.services.valkey.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L404)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.valkey.secrets.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L404)   |  None  | str   | `glodrik-valkey-auth`  | `None`  |  None |
| [glodrik_compose.services.valkey.command](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L405)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.valkey.command.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L405)   |  None  | str   | `/run/secrets/glodrik-valkey-auth`  | `None`  |  None |
| [glodrik_compose.services.valkey.command.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L405)   |  None  | str   | `--dir`  | `None`  |  None |
| [glodrik_compose.services.valkey.command.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L405)   |  None  | str   | `/data`  | `None`  |  None |
| [glodrik_compose.services.valkey.command.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L405)   |  None  | str   | `--appendonly`  | `None`  |  None |
| [glodrik_compose.services.valkey.command.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L405)   |  None  | str   | `yes`  | `None`  |  None |
| [glodrik_compose.services.valkey.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L406)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.valkey.volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L406)   |  None  | str   | `valkey:/data`  | `None`  |  None |
| [glodrik_compose.services.api](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L408)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.api.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L409)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_compose.services.api.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L410)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_compose.services.api.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L411)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-api:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_compose.services.api.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L412)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.api.depends_on](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L413)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.api.depends_on.postgres](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L414)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.api.depends_on.postgres.condition](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L414)   |  None  | str   | `service_healthy`  | `None`  |  None |
| [glodrik_compose.services.api.depends_on.valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L415)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.api.depends_on.valkey.condition](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L415)   |  None  | str   | `service_started`  | `None`  |  None |
| [glodrik_compose.services.api.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L416)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.api.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L416)   |  None  | str   | `api`  | `None`  |  None |
| [glodrik_compose.services.api.networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L416)   |  None  | str   | `db`  | `None`  |  None |
| [glodrik_compose.services.api.networks.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L416)   |  None  | str   | `valkey`  | `None`  |  None |
| [glodrik_compose.services.api.networks.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L416)   |  None  | str   | `egress`  | `None`  |  None |
| [glodrik_compose.services.api.environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L417)   |  None  | str   | `{{ glodrik_api_container['container']['Environment'] ¦ combine(glodrik_api_secrets) }}`  | `None`  |  None |
| [glodrik_compose.services.api.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L418)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L419)   |  None  | str   | `glodrik-database-url`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L420)   |  None  | str   | `glodrik-valkey-url`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L421)   |  None  | str   | `glodrik-worker-token`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L422)   |  None  | str   | `glodrik-secret-key`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L423)   |  None  | str   | `glodrik-user-ca`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L424)   |  None  | str   | `glodrik-library-s3-credentials`  | `None`  |  None |
| [glodrik_compose.services.api.secrets.6](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L425)   |  None  | str   | `glodrik-host-request-secret`  | `None`  |  None |
| [glodrik_compose.services.api.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L426)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.api.volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L427)   |  None  | str   | `library:/var/lib/glodrik/library`  | `None`  |  None |
| [glodrik_compose.services.api.volumes.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L428)   |  None  | str   | `./library-s3-ca.pem:/etc/glodrik/library-s3-ca.pem:ro`  | `None`  |  None |
| [glodrik_compose.services.frontend](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L430)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.frontend.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L431)   |  None  | str   | `glodrik-frontend`  | `None`  |  None |
| [glodrik_compose.services.frontend.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L432)   |  None  | str   | `glodrik-frontend`  | `None`  |  None |
| [glodrik_compose.services.frontend.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L433)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_compose.services.frontend.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L434)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.frontend.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L435)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.frontend.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L435)   |  None  | str   | `web`  | `None`  |  None |
| [glodrik_compose.services.frontend.networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L435)   |  None  | str   | `api`  | `None`  |  None |
| [glodrik_compose.services.frontend.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L436)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.frontend.volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L437)   |  None  | str   | `./api-upstream.conf:/etc/nginx/glodrik/api-upstream.conf:ro`  | `None`  |  None |
| [glodrik_compose.services.frontend.volumes.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L438)   |  None  | str   | `./resolver-docker.conf:/etc/nginx/glodrik/resolver.conf:ro`  | `None`  |  None |
| [glodrik_compose.services.proxy](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L440)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.proxy.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L441)   |  None  | str   | `glodrik-proxy`  | `None`  |  None |
| [glodrik_compose.services.proxy.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L442)   |  None  | str   | `glodrik-proxy`  | `None`  |  None |
| [glodrik_compose.services.proxy.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L443)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_compose.services.proxy.entrypoint](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L444)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.proxy.entrypoint.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L444)   |  None  | str   | `/usr/sbin/nginx`  | `None`  |  None |
| [glodrik_compose.services.proxy.entrypoint.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L444)   |  None  | str   | `-e`  | `None`  |  None |
| [glodrik_compose.services.proxy.entrypoint.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L444)   |  None  | str   | `/dev/stderr`  | `None`  |  None |
| [glodrik_compose.services.proxy.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L445)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.proxy.ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L446)   |  None  | str   | `{{ glodrik_proxy_ports ¦ map('string') ¦ map('regex_replace', '^(.*)$', '\1:\1') }}`  | `None`  |  None |
| [glodrik_compose.services.proxy.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L448)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.proxy.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L448)   |  None  | str   | `web`  | `None`  |  None |
| [glodrik_compose.services.proxy.networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L448)   |  None  | str   | `ingress`  | `None`  |  None |
| [glodrik_compose.services.proxy.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L449)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.proxy.secrets.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L449)   |  None  | str   | `glodrik-host-request-header`  | `None`  |  None |
| [glodrik_compose.services.proxy.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L450)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.proxy.volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L451)   |  None  | str   | `./nginx.conf:/etc/nginx/nginx.conf:ro`  | `None`  |  None |
| [glodrik_compose.services.proxy.volumes.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L452)   |  None  | str   | `./resolver-docker.conf:/etc/nginx/glodrik/resolver.conf:ro`  | `None`  |  None |
| [glodrik_compose.services.proxy.volumes.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L453)   |  None  | str   | `./tls:/etc/nginx/tls:ro`  | `None`  |  None |
| [glodrik_compose.services.proxy.volumes.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L454)   |  None  | str   | `/run/user/{{ glodrik_uid }}/glodrik:/run/glodrik:ro`  | `None`  |  None |
| [glodrik_compose.services.worker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L456)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.services.worker.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L457)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_compose.services.worker.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L458)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_compose.services.worker.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L459)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-worker:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_compose.services.worker.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L460)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_compose.services.worker.depends_on](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L461)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.depends_on.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L461)   |  None  | str   | `valkey`  | `None`  |  None |
| [glodrik_compose.services.worker.depends_on.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L461)   |  None  | str   | `api`  | `None`  |  None |
| [glodrik_compose.services.worker.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L462)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L462)   |  None  | str   | `api`  | `None`  |  None |
| [glodrik_compose.services.worker.networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L462)   |  None  | str   | `valkey`  | `None`  |  None |
| [glodrik_compose.services.worker.networks.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L462)   |  None  | str   | `egress`  | `None`  |  None |
| [glodrik_compose.services.worker.extra_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L463)   |  None  | str   | `{{ glodrik_worker_container['container']['AddHost'] }}`  | `None`  |  None |
| [glodrik_compose.services.worker.environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L464)   |  None  | str   | `{{ glodrik_worker_container['container']['Environment'] ¦ combine(glodrik_worker_secrets) }}`  | `None`  |  None |
| [glodrik_compose.services.worker.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L465)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.secrets.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L465)   |  None  | str   | `glodrik-valkey-url`  | `None`  |  None |
| [glodrik_compose.services.worker.secrets.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L465)   |  None  | str   | `glodrik-worker-token`  | `None`  |  None |
| [glodrik_compose.services.worker.security_opt](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L468)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.security_opt.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L468)   |  None  | str   | `seccomp=./seccomp.json`  | `None`  |  None |
| [glodrik_compose.services.worker.security_opt.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L468)   |  None  | str   | `systempaths=unconfined`  | `None`  |  None |
| [glodrik_compose.services.worker.devices](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L469)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.devices.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L469)   |  None  | str   | `/dev/net/tun`  | `None`  |  None |
| [glodrik_compose.services.worker.tmpfs](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L470)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.tmpfs.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L470)   |  None  | str   | `/run/user/65532:rw,exec,mode=0700,uid=65532,gid=65532`  | `None`  |  None |
| [glodrik_compose.services.worker.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L471)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_compose.services.worker.volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L472)   |  None  | str   | `worker:/var/lib/glodrik`  | `None`  |  None |
| [glodrik_compose.services.worker.volumes.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L473)   |  None  | str   | `./registry-auth.json:/etc/glodrik/registry-auth.json:ro`  | `None`  |  None |
| [glodrik_compose.services.worker.volumes.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L474)   |  None  | str   | `./trusted-ca.pem:/etc/glodrik/trusted-ca.pem:ro`  | `None`  |  None |
| [glodrik_compose.services.worker.stop_grace_period](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L476)   |  None  | str   | `5m`  | `None`  |  None |
| [glodrik_compose.networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L478)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.web](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L479)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.web.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L479)   |  None  | str   | `glodrik-web`  | `None`  |  None |
| [glodrik_compose.networks.web.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L479)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_compose.networks.api](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L480)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.api.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L480)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_compose.networks.api.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L480)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_compose.networks.db](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L481)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.db.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L481)   |  None  | str   | `glodrik-db`  | `None`  |  None |
| [glodrik_compose.networks.db.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L481)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_compose.networks.valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L482)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.valkey.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L482)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_compose.networks.valkey.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L482)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_compose.networks.egress](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L483)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.egress.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L483)   |  None  | str   | `glodrik-egress`  | `None`  |  None |
| [glodrik_compose.networks.ingress](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L484)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.networks.ingress.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L484)   |  None  | str   | `glodrik-ingress`  | `None`  |  None |
| [glodrik_compose.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L486)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.postgres](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L487)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.postgres.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L487)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_compose.volumes.valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L488)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.valkey.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L488)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_compose.volumes.library](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L489)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.library.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L489)   |  None  | str   | `glodrik-library`  | `None`  |  None |
| [glodrik_compose.volumes.worker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L490)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.volumes.worker.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L490)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_compose.secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L492)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-postgres-password](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L493)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-postgres-password.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L493)   |  None  | str   | `./secrets/glodrik-postgres-password`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-valkey-auth](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L494)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-valkey-auth.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L494)   |  None  | str   | `./secrets/glodrik-valkey-auth`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-database-url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L495)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-database-url.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L495)   |  None  | str   | `./secrets/glodrik-database-url`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-valkey-url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L496)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-valkey-url.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L496)   |  None  | str   | `./secrets/glodrik-valkey-url`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-worker-token](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L497)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-worker-token.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L497)   |  None  | str   | `./secrets/glodrik-worker-token`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-secret-key](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L498)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-secret-key.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L498)   |  None  | str   | `./secrets/glodrik-secret-key`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-library-s3-credentials](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L499)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-library-s3-credentials.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L499)   |  None  | str   | `./secrets/glodrik-library-s3-credentials`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-host-request-secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L500)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-host-request-secret.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L500)   |  None  | str   | `./secrets/glodrik-host-request-secret`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-host-request-header](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L501)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-host-request-header.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L501)   |  None  | str   | `./secrets/glodrik-host-request-header`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-user-ca](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L502)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_compose.secrets.glodrik-user-ca.file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L502)   |  None  | str   | `./user_ca`  | `None`  |  None |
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
<b>glodrik_container_volumes.0:</b> None
<br>
<b>glodrik_container_volumes.0.name:</b> None
<br>
<b>glodrik_container_volumes.1:</b> None
<br>
<b>glodrik_container_volumes.1.name:</b> None
<br>
<b>glodrik_container_volumes.2:</b> None
<br>
<b>glodrik_container_volumes.2.name:</b> None
<br>
<b>glodrik_container_volumes.3:</b> None
<br>
<b>glodrik_container_volumes.3.name:</b> None
<br>
<b>glodrik_container_volumes_recreate:</b> None
<br>
<b>glodrik_containers:</b> Each entry needs name, description and container.<br>
Use Quadlet settings in container and the optional unit and service sections.<br>
With Docker, only the API's and the worker's Environment and the worker's AddHost are used, in glodrik_compose.<br>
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
<b>glodrik_containers.2.unit:</b> None
<br>
<b>glodrik_containers.2.unit.Requires:</b> None
<br>
<b>glodrik_containers.2.unit.After:</b> None
<br>
<b>glodrik_containers.2.container:</b> None
<br>
<b>glodrik_containers.2.container.Image:</b> None
<br>
<b>glodrik_containers.2.container.Network:</b> None
<br>
<b>glodrik_containers.2.container.Network.0:</b> None
<br>
<b>glodrik_containers.2.container.Network.1:</b> None
<br>
<b>glodrik_containers.2.container.Network.2:</b> None
<br>
<b>glodrik_containers.2.container.Network.3:</b> None
<br>
<b>glodrik_containers.2.container.UserNS:</b> None
<br>
<b>glodrik_containers.2.container.Environment:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_URL:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_CA_KEY:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_MANAGEMENT_EE:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_DIR:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_S3_BUCKET:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_S3_ENDPOINT:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_S3_REGION:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_S3_PREFIX:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_S3_CA_FILE:</b> None
<br>
<b>glodrik_containers.2.container.Environment.AWS_SHARED_CREDENTIALS_FILE:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_HOST_REQUEST_URL:</b> None
<br>
<b>glodrik_containers.2.container.Environment.GLODRIK_HOST_REQUEST_SECRET_FILE:</b> None
<br>
<b>glodrik_containers.2.container.Secret:</b> None
<br>
<b>glodrik_containers.2.container.Secret.0:</b> None
<br>
<b>glodrik_containers.2.container.Secret.1:</b> None
<br>
<b>glodrik_containers.2.container.Secret.2:</b> None
<br>
<b>glodrik_containers.2.container.Secret.3:</b> None
<br>
<b>glodrik_containers.2.container.Secret.4:</b> None
<br>
<b>glodrik_containers.2.container.Secret.5:</b> None
<br>
<b>glodrik_containers.2.container.Volume:</b> None
<br>
<b>glodrik_containers.2.container.Volume.0:</b> None
<br>
<b>glodrik_containers.2.container.Volume.1:</b> None
<br>
<b>glodrik_containers.2.container.Volume.2:</b> None
<br>
<b>glodrik_containers.2.service:</b> None
<br>
<b>glodrik_containers.2.service.ExecStartPost:</b> None
<br>
<b>glodrik_containers.2.service.TimeoutStartSec:</b> None
<br>
<b>glodrik_containers.3:</b> None
<br>
<b>glodrik_containers.3.name:</b> None
<br>
<b>glodrik_containers.3.description:</b> None
<br>
<b>glodrik_containers.3.unit:</b> None
<br>
<b>glodrik_containers.3.unit.Wants:</b> None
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
<b>glodrik_containers.3.container.Volume:</b> None
<br>
<b>glodrik_containers.3.container.Volume.0:</b> None
<br>
<b>glodrik_containers.3.container.Volume.1:</b> None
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
<b>glodrik_containers.4.unit.Requires:</b> None
<br>
<b>glodrik_containers.4.unit.After:</b> None
<br>
<b>glodrik_containers.4.container:</b> None
<br>
<b>glodrik_containers.4.container.Image:</b> None
<br>
<b>glodrik_containers.4.container.Entrypoint:</b> None
<br>
<b>glodrik_containers.4.container.Exec:</b> None
<br>
<b>glodrik_containers.4.container.Network:</b> None
<br>
<b>glodrik_containers.4.container.Environment:</b> None
<br>
<b>glodrik_containers.4.container.Environment.NGINX:</b> None
<br>
<b>glodrik_containers.4.container.Secret:</b> None
<br>
<b>glodrik_containers.4.container.Volume:</b> None
<br>
<b>glodrik_containers.4.container.Volume.0:</b> None
<br>
<b>glodrik_containers.4.container.Volume.1:</b> None
<br>
<b>glodrik_containers.4.container.Volume.2:</b> None
<br>
<b>glodrik_containers.4.container.Volume.3:</b> None
<br>
<b>glodrik_containers.4.service:</b> None
<br>
<b>glodrik_containers.4.service.ExecStartPre:</b> None
<br>
<b>glodrik_containers.5:</b> None
<br>
<b>glodrik_containers.5.name:</b> None
<br>
<b>glodrik_containers.5.description:</b> None
<br>
<b>glodrik_containers.5.unit:</b> None
<br>
<b>glodrik_containers.5.unit.Requires:</b> None
<br>
<b>glodrik_containers.5.unit.After:</b> None
<br>
<b>glodrik_containers.5.unit.Wants:</b> None
<br>
<b>glodrik_containers.5.container:</b> None
<br>
<b>glodrik_containers.5.container.Image:</b> None
<br>
<b>glodrik_containers.5.container.Network:</b> None
<br>
<b>glodrik_containers.5.container.Network.0:</b> None
<br>
<b>glodrik_containers.5.container.Network.1:</b> None
<br>
<b>glodrik_containers.5.container.AddHost:</b> None
<br>
<b>glodrik_containers.5.container.Environment:</b> None
<br>
<b>glodrik_containers.5.container.Environment.GLODRIK_API_URL:</b> None
<br>
<b>glodrik_containers.5.container.Environment.GLODRIK_BROKER_IMAGE:</b> None
<br>
<b>glodrik_containers.5.container.Environment.GLODRIK_MANAGEMENT_EE:</b> None
<br>
<b>glodrik_containers.5.container.Environment.REGISTRY_AUTH_FILE:</b> None
<br>
<b>glodrik_containers.5.container.Environment.GLODRIK_TRUSTED_CA:</b> None
<br>
<b>glodrik_containers.5.container.Secret:</b> None
<br>
<b>glodrik_containers.5.container.Secret.0:</b> None
<br>
<b>glodrik_containers.5.container.Secret.1:</b> None
<br>
<b>glodrik_containers.5.container.SecurityLabelType:</b> None
<br>
<b>glodrik_containers.5.container.Unmask:</b> None
<br>
<b>glodrik_containers.5.container.AddDevice:</b> None
<br>
<b>glodrik_containers.5.container.Tmpfs:</b> None
<br>
<b>glodrik_containers.5.container.Volume:</b> None
<br>
<b>glodrik_containers.5.container.Volume.0:</b> None
<br>
<b>glodrik_containers.5.container.Volume.1:</b> None
<br>
<b>glodrik_containers.5.container.Volume.2:</b> None
<br>
<b>glodrik_containers.5.container.StopTimeout:</b> None
<br>
<b>glodrik_containers.5.service:</b> None
<br>
<b>glodrik_containers.5.service.TimeoutStopSec:</b> None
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
<b>glodrik_compose.services.postgres.networks.0:</b> None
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
<b>glodrik_compose.services.postgres.secrets.0:</b> None
<br>
<b>glodrik_compose.services.postgres.volumes:</b> None
<br>
<b>glodrik_compose.services.postgres.volumes.0:</b> None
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
<b>glodrik_compose.services.valkey.networks.0:</b> None
<br>
<b>glodrik_compose.services.valkey.secrets:</b> None
<br>
<b>glodrik_compose.services.valkey.secrets.0:</b> None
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
<b>glodrik_compose.services.valkey.volumes.0:</b> None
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
<b>glodrik_compose.services.api.depends_on.postgres:</b> None
<br>
<b>glodrik_compose.services.api.depends_on.postgres.condition:</b> None
<br>
<b>glodrik_compose.services.api.depends_on.valkey:</b> None
<br>
<b>glodrik_compose.services.api.depends_on.valkey.condition:</b> None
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
<b>glodrik_compose.services.api.volumes.0:</b> None
<br>
<b>glodrik_compose.services.api.volumes.1:</b> None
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
<b>glodrik_compose.services.worker.depends_on.0:</b> None
<br>
<b>glodrik_compose.services.worker.depends_on.1:</b> None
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
<b>glodrik_compose.services.worker.volumes.0:</b> None
<br>
<b>glodrik_compose.services.worker.volumes.1:</b> None
<br>
<b>glodrik_compose.services.worker.volumes.2:</b> None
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
<br>
</details>


### Vars

Available variables are listed below, along with default values.

**Variables in vars/*.yml can not be overriden on host and group base!**



#### File: vars/main.yml

| Variable     | Required     | Type       | Default        | Choices    | Comments       |
|--------------|--------------|-------------|-------------|-------------|-------------|
| [glodrik_app_services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L9)   |  false  | list   | `[]`  | `None`  |  Glodrik service shutdown order |
| [glodrik_app_services.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L10)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_app_services.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L11)   |  None  | str   | `glodrik-frontend`  | `None`  |  None |
| [glodrik_app_services.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L12)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_maintenance_flag](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L17)   |  false  | str   | `/run/user/{{ glodrik_uid }}/glodrik/maintenance`  | `None`  |  File that makes the proxy show the maintenance page |
| [glodrik_url_host](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L21)   |  false  | str   | `{{ glodrik_url ¦ ansible.builtin.urlsplit('hostname') }}`  | `None`  |  Host name of glodrik_url |
| [glodrik_host_request_listener](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L25)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  The host request port's firewall entry |
| [glodrik_ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L31)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Ports the proxy opens, with the addresses that may connect |
| [glodrik_proxy_ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L36)   |  false  | str   | `{{ glodrik_ports ¦ map(attribute='port') }}`  | `None`  |  Ports the proxy listens on |
| [glodrik_home](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L40)   |  false  | str   | `/home/{{ glodrik_user }}`  | `None`  |  Home directory of the Glodrik account |
| [glodrik_environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L44)   |  false  | dict   | `{}`  | `None`  |  Environment for the container engine and systemd as the Glodrik account |
| [glodrik_environment.XDG_RUNTIME_DIR](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L45)   |  None  | str   | `/run/user/{{ glodrik_uid }}`  | `None`  |  None |
| [glodrik_environment.DBUS_SESSION_BUS_ADDRESS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L46)   |  None  | str   | `unix:path=/run/user/{{ glodrik_uid }}/bus`  | `None`  |  None |
| [glodrik_environment.DOCKER_HOST](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L47)   |  None  | str   | `{{ 'unix:///run/user/%s/docker.sock' % glodrik_uid if glodrik_container_engine == 'docker' else '' }}`  | `None`  |  None |
| [glodrik_tls_subject_alt_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L51)   |  false  | list   | `[]`  | `None`  |  Hostname or IP address on the generated HTTPS certificate |
| [glodrik_tls_subject_alt_name.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L52)   |  None  | str   | `{{ 'IP' if glodrik_name is match('^[0-9.]+$') else 'DNS' }}:{{ glodrik_name }}`  | `None`  |  None |
| [glodrik_network_names](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L56)   |  false  | str   | `{{ glodrik_container_networks ¦ map(attribute='name') }}`  | `None`  |  Names of Glodrik’s container networks |
| [glodrik_api_container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L60)   |  false  | str   | `{{ glodrik_containers ¦ selectattr('name', 'eq', 'glodrik-api') ¦ first }}`  | `None`  |  Container settings for the Glodrik API |
| [glodrik_worker_container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L64)   |  false  | str   | `{{ glodrik_containers ¦ selectattr('name', 'eq', 'glodrik-worker') ¦ first }}`  | `None`  |  Container settings for the Glodrik worker |
| [glodrik_api_networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L68)   |  false  | str   | `{{ glodrik_api_container['container']['Network'] ¦ map('splitext') ¦ map('first') }}`  | `None`  |  Names of the networks used by the Glodrik API |
| [glodrik_registry_logins](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L72)   |  false  | dict   | `{}`  | `None`  |  Saved registry logins of the Glodrik account by container engine |
| [glodrik_registry_logins.podman](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L73)   |  None  | str   | `{{ glodrik_home }}/.config/containers/auth.json`  | `None`  |  None |
| [glodrik_registry_logins.docker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L74)   |  None  | str   | `{{ glodrik_home }}/.docker/config.json`  | `None`  |  None |
| [glodrik_secrets_dir](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L78)   |  false  | str   | `{{ glodrik_home }}/.config/glodrik/secrets`  | `None`  |  Directory with the secrets (Docker only) |
| [glodrik_docker_secret_users](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L82)   |  false  | dict   | `{}`  | `None`  |  User IDs in the containers that read a secret, if not 65532 (Docker only) |
| [glodrik_docker_secret_users.glodrik-postgres-password](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L83)   |  None  | int   | `999`  | `None`  |  None |
| [glodrik_compose_app_services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L87)   |  false  | list   | `[]`  | `None`  |  Glodrik services of the Compose project in shutdown order (Docker only) |
| [glodrik_compose_app_services.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L88)   |  None  | str   | `worker`  | `None`  |  None |
| [glodrik_compose_app_services.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L89)   |  None  | str   | `frontend`  | `None`  |  None |
| [glodrik_compose_app_services.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L90)   |  None  | str   | `api`  | `None`  |  None |
| [glodrik_api_secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L94)   |  false  | dict   | `{}`  | `None`  |  Environment settings of the API with its secret files (Docker only) |
| [glodrik_api_secrets.GLODRIK_DATABASE_URL_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L95)   |  None  | str   | `/run/secrets/glodrik-database-url`  | `None`  |  None |
| [glodrik_api_secrets.GLODRIK_VALKEY_URL_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L96)   |  None  | str   | `/run/secrets/glodrik-valkey-url`  | `None`  |  None |
| [glodrik_api_secrets.GLODRIK_WORKER_TOKEN_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L97)   |  None  | str   | `/run/secrets/glodrik-worker-token`  | `None`  |  None |
| [glodrik_api_secrets.GLODRIK_SECRET_KEY_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L98)   |  None  | str   | `/run/secrets/glodrik-secret-key`  | `None`  |  None |
| [glodrik_api_secrets.GLODRIK_CA_KEY](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L99)   |  None  | str   | `/run/secrets/glodrik-user-ca`  | `None`  |  None |
| [glodrik_worker_secrets](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L103)   |  false  | dict   | `{}`  | `None`  |  Environment settings of the worker with its secret files (Docker only) |
| [glodrik_worker_secrets.GLODRIK_VALKEY_URL_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L104)   |  None  | str   | `/run/secrets/glodrik-valkey-url`  | `None`  |  None |
| [glodrik_worker_secrets.GLODRIK_WORKER_TOKEN_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L105)   |  None  | str   | `/run/secrets/glodrik-worker-token`  | `None`  |  None |
| [glodrik_admin_environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L109)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Environment settings used to create the initial admin account |
<details>
<summary><b>🖇️ Full Descriptions for vars in vars/main.yml</b></summary>
<br>
<b>glodrik_app_services:</b> Without the proxy, which shows the maintenance page meanwhile.
<br>
<b>glodrik_app_services.0:</b> None
<br>
<b>glodrik_app_services.1:</b> None
<br>
<b>glodrik_app_services.2:</b> None
<br>
<b>glodrik_maintenance_flag:</b> Also glodrikctl's, in the runtime directory, which is cleared at boot.
<br>
<b>glodrik_url_host:</b> None
<br>
<b>glodrik_host_request_listener:</b> None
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
<b>glodrik_tls_subject_alt_name:</b> None
<br>
<b>glodrik_tls_subject_alt_name.0:</b> None
<br>
<b>glodrik_network_names:</b> None
<br>
<b>glodrik_api_container:</b> None
<br>
<b>glodrik_worker_container:</b> None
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
<b>glodrik_compose_app_services:</b> None
<br>
<b>glodrik_compose_app_services.0:</b> None
<br>
<b>glodrik_compose_app_services.1:</b> None
<br>
<b>glodrik_compose_app_services.2:</b> None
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
<br>
</details>


## Tasks

Description of all tasks and used modules.


#### File: tasks/config.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create Glodrik’s configuration directories | ansible.builtin.file | False |
| Check for an existing signing key for gateway access | ansible.builtin.stat | False |
| Keep the existing signing key private, as ssh-keygen requires | ansible.builtin.file | True |
| Set up the signing key for gateway access | community.crypto.openssh_keypair | False |
| Check for an existing HTTPS certificate | ansible.builtin.stat | False |
| Create the HTTPS certificate key | community.crypto.openssl_privatekey | True |
| Prepare the HTTPS certificate for the configured hostname | community.crypto.openssl_csr_pipe | True |
| Create a self-signed HTTPS certificate | community.crypto.x509_certificate | True |
| Give the worker the certificates for Glodrik's own address | ansible.builtin.copy | True |
| Configure the worker without certificates for Glodrik's own address | ansible.builtin.copy | True |
| Give the API the CA certificates for the Library's S3 server | ansible.builtin.copy | True |
| Configure the API without CA certificates for the Library's S3 server | ansible.builtin.copy | True |
| Check for container registry credentials | ansible.builtin.stat | False |
| Configure the worker to use the saved registry credentials | ansible.builtin.copy | True |
| Configure the worker for downloads without registry credentials | ansible.builtin.copy | True |
| Configure the web proxy | ansible.builtin.template | False |
| Configure how the web proxy reaches the API | ansible.builtin.copy | False |
| Check whether the service configuration has changed | ansible.builtin.set_fact | False |

#### File: tasks/containers.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the Glodrik containers | ansible.builtin.include_tasks | False |
| Check whether the changes require a Glodrik restart | ansible.builtin.set_fact | False |
| Start and update the database | ansible.builtin.include_tasks | False |
| Create the initial admin account | ansible.builtin.include_tasks | True |
| Record that the initial admin setup is complete | ansible.builtin.copy | False |
| Start Glodrik | ansible.builtin.include_tasks | False |
| End the maintenance page | ansible.builtin.file | False |
| Wait for Glodrik to respond over HTTPS | ansible.builtin.uri | True |
| Wait for Glodrik to respond over HTTPS with the PROXY protocol | ansible.builtin.script | True |
| Record the container images of this successful installation | ansible.builtin.include_role | False |
| Record the installed Glodrik version | ansible.builtin.copy | False |

#### File: tasks/docker_admin.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create the initial admin account | community.docker.docker_compose_v2_run | False |

#### File: tasks/docker_database.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Show the maintenance page during the update | ansible.builtin.include_tasks | True |
| Restart the proxy with its new settings for the maintenance page | community.docker.docker_compose_v2 | True |
| Stop Glodrik services before applying the changes | community.docker.docker_compose_v2 | True |
| Start the database and job queue | community.docker.docker_compose_v2 | False |
| Check whether the database needs an update | community.docker.docker_compose_v2_run | True |
| Note whether the database needs an update | ansible.builtin.set_fact | False |
| Show the maintenance page during the database update | ansible.builtin.include_tasks | True |
| Stop Glodrik services before updating the database | community.docker.docker_compose_v2 | True |
| Update the Glodrik database | community.docker.docker_compose_v2_run | True |

#### File: tasks/docker_prepare.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the web proxies to find Glodrik services | ansible.builtin.copy | False |
| Configure the system calls the worker may use | ansible.builtin.copy | False |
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
| Give the API the signing key for gateway access | ansible.builtin.copy | False |

#### File: tasks/docker_start.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Start the Glodrik application services | community.docker.docker_compose_v2 | False |
| Start the proxy | community.docker.docker_compose_v2 | False |
| Download the container images the worker needs | community.docker.docker_compose_v2_exec | True |

#### File: tasks/main.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Read the installed Glodrik version | ansible.builtin.slurp | False |
| Make sure this installer isn't older than the installed Glodrik | ansible.builtin.assert | False |
| Install the packages for creating certificates | ansible.builtin.package | False |
| Open Glodrik’s ports | ansible.builtin.include_role | False |
| Download Glodrik’s container images | ansible.builtin.include_role | False |
| Set up configuration and certificates | ansible.builtin.include_tasks | False |
| Set up installation secrets | ansible.builtin.include_tasks | False |
| Configure and start Glodrik services | ansible.builtin.include_tasks | False |
| Show where Glodrik runs | ansible.builtin.debug | False |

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
| Show the maintenance page during the update | ansible.builtin.include_tasks | True |
| Restart the proxy with its new settings for the maintenance page | ansible.builtin.systemd_service | True |
| Stop Glodrik services before applying the changes | ansible.builtin.systemd_service | True |
| Start the database and job queue | ansible.builtin.systemd_service | False |
| Check whether the database needs an update | containers.podman.podman_container | True |
| Note whether the database needs an update | ansible.builtin.set_fact | False |
| Show the maintenance page during the database update | ansible.builtin.include_tasks | True |
| Stop Glodrik services before updating the database | ansible.builtin.systemd_service | True |
| Update the Glodrik database | containers.podman.podman_container | True |

#### File: tasks/podman_prepare.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the Glodrik container networks | ansible.builtin.include_role | False |
| Configure persistent storage for Glodrik | ansible.builtin.include_role | False |
| Read the container network settings | containers.podman.podman_network_info | False |
| Configure the web proxies to find Glodrik services | ansible.builtin.template | False |
| Configure the Glodrik HTTPS listener | ansible.builtin.template | False |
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

#### File: tasks/podman_start.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Start the Glodrik application services | ansible.builtin.systemd_service | False |
| Enable the HTTPS listener at boot, with its current ports | ansible.builtin.systemd_service | False |
| Start the proxy | ansible.builtin.systemd_service | False |
| Download the container images the worker needs | containers.podman.podman_container_exec | True |

#### File: tasks/preflight.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Check whether the initial admin account was already set up | ansible.builtin.stat | False |
| Validate the password for the initial admin account | ansible.builtin.assert | True |
| Require both keys for the Library's bucket or neither | ansible.builtin.assert | False |

#### File: tasks/secrets.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Read the secrets of the existing installation | ansible.builtin.include_tasks | False |
| Check for secrets from an older installation | ansible.builtin.slurp | False |
| Collect the secrets from an older installation or a backup | ansible.builtin.set_fact | False |
| Require the saved password for an existing database | ansible.builtin.assert | True |
| Keep the existing installation credentials and generate missing ones | ansible.builtin.set_fact | False |
| Put together the secrets required by Glodrik | ansible.builtin.set_fact | False |
| Store the secrets required by Glodrik | ansible.builtin.include_tasks | False |
| Remove legacy configuration files after migrating installation secrets | ansible.builtin.file | False |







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
