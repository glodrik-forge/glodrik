<!-- DOCSIBLE START -->


# 📃 Role documentation - glodrik

Brief documentation of role **glodrik**.



Installs or updates Glodrik on one machine with rootless podman and Quadlets


| Role information                | Value           |
|--------------------- |-----------------|
| Last dev update      | 2026-12-12 |
| Last release         | 2026-12-14 |
| README update        | 2026-12-14 |
| Version              | 0.2.0 |
| Category             | Ansible |
| Sub category         | Installation |
| Git Repository       | https://github.com/glodrik-forge/glodrik |




<details>
<summary><b>🧩 Argument Specifications in meta/argument_specs</b></summary>

### Key: main 
**Description**: ['Installs or updates Glodrik on one machine with rootless podman and Quadlets']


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
  
  
  

  - **glodrik_secrets_driver**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Podman secret storage driver
  
  
  

  - **glodrik_secrets_driver_opts**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Options for the selected secret storage driver
  
  
  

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
  
  
  

  - **glodrik_image_nginx**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: nginx HTTPS proxy image
  
  
  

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
    - **Description**: Container networks for Glodrik services
  
  
  

  - **glodrik_container_volumes**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Persistent storage volumes for Glodrik services
  
  
  

  - **glodrik_container_volumes_recreate**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Remove changed or unlisted storage volumes (deletes their data)
  
  
  

  - **glodrik_containers**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Container settings for Glodrik services
  
  
  

  - **glodrik_app_services**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Glodrik service shutdown order
  
  
  

  - **glodrik_url_host**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Host name of glodrik_url
  
  
  

  - **glodrik_home**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Home directory of the Glodrik account
  
  
  

  - **glodrik_environment**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Environment for Podman and systemd as the Glodrik account
  
  
  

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
  
  
  

  - **glodrik_api_networks**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Names of the networks used by the Glodrik API
  
  
  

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
| [glodrik_user](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L8)   |  false  | str   | `glodrik`  | `None`  |  Dedicated Linux account for running Glodrik |
| [glodrik_uid](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L13)   |  true  | str   | `{{ undef(hint='Set glodrik_uid to the user ID of glodrik_user.') }}`  | `None`  |  User ID of the Glodrik account |
| [glodrik_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L17)   |  false  | str   | `{{ inventory_hostname }}`  | `None`  |  Hostname or IPv4 address for Glodrik |
| [glodrik_pull](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L21)   |  false  | bool   | `True`  | `None`  |  Download container images (false uses images already on the host) |
| [glodrik_admin_password](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L26)   |  false  | str   | `{{ lookup('ansible.builtin.env', 'GLODRIK_ADMIN_PASSWORD') }}`  | `None`  |  Initial admin password (at least 12 characters) |
| [glodrik_port](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L30)   |  false  | int   | `8443`  | `None`  |  HTTPS port for Glodrik |
| [glodrik_url](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L34)   |  false  | str   | `https://{{ glodrik_name }}:{{ glodrik_port }}`  | `None`  |  Public URL users open to reach Glodrik |
| [glodrik_local_names](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L41)   |  false  | list   | `[]`  | `None`  |  Names the worker's jobs reach on this machine |
| [glodrik_local_names.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L41)   |  false  | str   | `{{ glodrik_url_host if glodrik_url_host == glodrik_name and glodrik_url_host is not ansible.builtin.match('^[0-9.]+$¦.*:') else '' }}`  | `None`  |  Names the worker's jobs reach on this machine |
| [glodrik_trusted_certificates](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L51)   |  false  | str   | `{{ glodrik_home }}/.config/glodrik/tls/tls.crt`  | `None`  |  Certificates the worker's jobs trust for Glodrik's own address |
| [glodrik_secrets_driver](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L56)   |  false  | str   | ``  | `None`  |  Podman secret storage driver |
| [glodrik_secrets_driver_opts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L60)   |  false  | dict   | `{}`  | `None`  |  Options for the selected secret storage driver |
| [glodrik_image_auth_file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L65)   |  false  | str   | ``  | `None`  |  Registry credentials file for installer image downloads |
| [glodrik_image_ghcr_registry](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L69)   |  false  | str   | `ghcr.io/glodrik-forge`  | `None`  |  Registry and repository prefix for Glodrik images |
| [glodrik_image_hummingbird_registry](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L73)   |  false  | str   | `quay.io/hummingbird`  | `None`  |  Registry and repository prefix for PostgreSQL, Valkey and nginx images |
| [glodrik_version](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L78)   |  false  | str   | `{{ lookup('ansible.builtin.file', playbook_dir ~ '/VERSION') }}`  | `None`  |  Version of Glodrik's images |
| [glodrik_image_postgresql](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L82)   |  false  | str   | `{{ glodrik_image_hummingbird_registry }}/postgresql:19`  | `None`  |  PostgreSQL database image |
| [glodrik_image_valkey](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L86)   |  false  | str   | `{{ glodrik_image_hummingbird_registry }}/valkey:9`  | `None`  |  Valkey job queue image |
| [glodrik_image_nginx](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L90)   |  false  | str   | `{{ glodrik_image_hummingbird_registry }}/nginx:1`  | `None`  |  nginx HTTPS proxy image |
| [glodrik_images](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L94)   |  false  | list   | `[]`  | `None`  |  Container images to download on the Glodrik host |
| [glodrik_images.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L95)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-api:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_images.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L96)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-worker:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_images.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L97)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_images.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L98)   |  None  | str   | `{{ glodrik_image_postgresql }}`  | `None`  |  None |
| [glodrik_images.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L99)   |  None  | str   | `{{ glodrik_image_valkey }}`  | `None`  |  None |
| [glodrik_images.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L100)   |  None  | str   | `{{ glodrik_image_nginx }}`  | `None`  |  None |
| [glodrik_image_broker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L104)   |  false  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-broker:{{ glodrik_version }}`  | `None`  |  SSH connection broker image for jobs |
| [glodrik_image_management_ee](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L108)   |  false  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-management-ee:{{ glodrik_version }}`  | `None`  |  Default execution environment image for sync jobs |
| [glodrik_images_worker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L112)   |  false  | list   | `[]`  | `None`  |  Container images to download for the worker |
| [glodrik_images_worker.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L113)   |  None  | str   | `{{ glodrik_image_broker }}`  | `None`  |  None |
| [glodrik_images_worker.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L114)   |  None  | str   | `{{ glodrik_image_management_ee }}`  | `None`  |  None |
| [glodrik_container_networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L119)   |  false  | list   | `[]`  | `None`  |  Container networks for Glodrik services |
| [glodrik_container_networks.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L120)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.0.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L120)   |  None  | str   | `glodrik-web`  | `None`  |  None |
| [glodrik_container_networks.0.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L121)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L122)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.1.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L122)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_container_networks.1.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L123)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L124)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.2.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L124)   |  None  | str   | `glodrik-db`  | `None`  |  None |
| [glodrik_container_networks.2.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L125)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L126)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.3.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L126)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_container_networks.3.internal](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L127)   |  None  | bool   | `True`  | `None`  |  None |
| [glodrik_container_networks.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L128)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_networks.4.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L128)   |  None  | str   | `glodrik-egress`  | `None`  |  None |
| [glodrik_container_volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L133)   |  false  | list   | `[]`  | `None`  |  Persistent storage volumes for Glodrik services |
| [glodrik_container_volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L134)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_volumes.0.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L134)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_container_volumes.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L135)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_volumes.1.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L135)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_container_volumes.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L136)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_volumes.2.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L136)   |  None  | str   | `glodrik-library`  | `None`  |  None |
| [glodrik_container_volumes.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L137)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_container_volumes.3.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L137)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_container_volumes_recreate](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L141)   |  false  | bool   | `False`  | `None`  |  Remove changed or unlisted storage volumes (deletes their data) |
| [glodrik_containers](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L149)   |  false  | list   | `[]`  | `None`  |  Container settings for Glodrik services |
| [glodrik_containers.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L150)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L150)   |  None  | str   | `glodrik-postgres`  | `None`  |  None |
| [glodrik_containers.0.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L151)   |  None  | str   | `Glodrik's database`  | `None`  |  None |
| [glodrik_containers.0.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L152)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L153)   |  None  | str   | `{{ glodrik_image_postgresql }}`  | `None`  |  None |
| [glodrik_containers.0.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L154)   |  None  | str   | `glodrik-db.network`  | `None`  |  None |
| [glodrik_containers.0.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L155)   |  None  | str   | `glodrik-postgres.volume:/var/lib/postgresql/data`  | `None`  |  None |
| [glodrik_containers.0.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L156)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.container.Environment.POSTGRES_USER](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L157)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_containers.0.container.Environment.POSTGRES_DB](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L158)   |  None  | str   | `glodrik`  | `None`  |  None |
| [glodrik_containers.0.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L159)   |  None  | str   | `glodrik-postgres-password,type=env,target=POSTGRES_PASSWORD`  | `None`  |  None |
| [glodrik_containers.0.container.HealthCmd](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L161)   |  None  | str   | `pg_isready -q -h 127.0.0.1 -U glodrik -d glodrik`  | `None`  |  None |
| [glodrik_containers.0.container.HealthInterval](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L162)   |  None  | str   | `5s`  | `None`  |  None |
| [glodrik_containers.0.container.HealthStartPeriod](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L163)   |  None  | str   | `60s`  | `None`  |  None |
| [glodrik_containers.0.container.Notify](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L164)   |  None  | str   | `healthy`  | `None`  |  None |
| [glodrik_containers.0.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L165)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.0.service.TimeoutStartSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L166)   |  None  | int   | `900`  | `None`  |  None |
| [glodrik_containers.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L168)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.1.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L168)   |  None  | str   | `glodrik-valkey`  | `None`  |  None |
| [glodrik_containers.1.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L169)   |  None  | str   | `Glodrik's job queue`  | `None`  |  None |
| [glodrik_containers.1.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L170)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.1.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L171)   |  None  | str   | `{{ glodrik_image_valkey }}`  | `None`  |  None |
| [glodrik_containers.1.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L172)   |  None  | str   | `glodrik-valkey.network`  | `None`  |  None |
| [glodrik_containers.1.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L173)   |  None  | str   | `glodrik-valkey.volume:/data:U`  | `None`  |  None |
| [glodrik_containers.1.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L175)   |  None  | str   | `glodrik-valkey-auth`  | `None`  |  None |
| [glodrik_containers.1.container.Exec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L176)   |  None  | str   | `/run/secrets/glodrik-valkey-auth --dir /data --appendonly yes`  | `None`  |  None |
| [glodrik_containers.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L178)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L178)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_containers.2.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L179)   |  None  | str   | `Glodrik's API`  | `None`  |  None |
| [glodrik_containers.2.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L180)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.unit.Requires](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L181)   |  None  | str   | `glodrik-postgres.service glodrik-valkey.service`  | `None`  |  None |
| [glodrik_containers.2.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L182)   |  None  | str   | `glodrik-postgres.service glodrik-valkey.service`  | `None`  |  None |
| [glodrik_containers.2.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L183)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L184)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-api:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.2.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L185)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.2.container.Network.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L186)   |  None  | str   | `glodrik-api.network`  | `None`  |  None |
| [glodrik_containers.2.container.Network.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L187)   |  None  | str   | `glodrik-db.network`  | `None`  |  None |
| [glodrik_containers.2.container.Network.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L188)   |  None  | str   | `glodrik-valkey.network`  | `None`  |  None |
| [glodrik_containers.2.container.Network.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L189)   |  None  | str   | `glodrik-egress.network`  | `None`  |  None |
| [glodrik_containers.2.container.UserNS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L190)   |  None  | str   | `keep-id:uid=65532,gid=65532`  | `None`  |  None |
| [glodrik_containers.2.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L191)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_URL](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L192)   |  None  | str   | `{{ glodrik_url }}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_CA_KEY](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L193)   |  None  | str   | `/etc/glodrik/ca/user_ca`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_MANAGEMENT_EE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L194)   |  None  | str   | `{{ glodrik_image_management_ee }}`  | `None`  |  None |
| [glodrik_containers.2.container.Environment.GLODRIK_LIBRARY_DIR](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L195)   |  None  | str   | `/var/lib/glodrik/library`  | `None`  |  None |
| [glodrik_containers.2.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L196)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L197)   |  None  | str   | `glodrik-database-url,type=env,target=GLODRIK_DATABASE_URL`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L198)   |  None  | str   | `glodrik-valkey-url,type=env,target=GLODRIK_VALKEY_URL`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L199)   |  None  | str   | `glodrik-worker-token,type=env,target=GLODRIK_WORKER_TOKEN`  | `None`  |  None |
| [glodrik_containers.2.container.Secret.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L200)   |  None  | str   | `glodrik-secret-key,type=env,target=GLODRIK_SECRET_KEY`  | `None`  |  None |
| [glodrik_containers.2.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L201)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.2.container.Volume.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L202)   |  None  | str   | `%h/.config/glodrik/ca:/etc/glodrik/ca:ro,Z`  | `None`  |  None |
| [glodrik_containers.2.container.Volume.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L203)   |  None  | str   | `glodrik-library.volume:/var/lib/glodrik/library:U`  | `None`  |  None |
| [glodrik_containers.2.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L204)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.2.service.TimeoutStartSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L206)   |  None  | int   | `900`  | `None`  |  None |
| [glodrik_containers.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L208)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L208)   |  None  | str   | `glodrik-frontend`  | `None`  |  None |
| [glodrik_containers.3.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L209)   |  None  | str   | `Glodrik's web UI`  | `None`  |  None |
| [glodrik_containers.3.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L210)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.unit.Wants](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L211)   |  None  | str   | `glodrik-api.service`  | `None`  |  None |
| [glodrik_containers.3.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L212)   |  None  | str   | `glodrik-api.service`  | `None`  |  None |
| [glodrik_containers.3.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L213)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.3.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L214)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-frontend:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.3.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L215)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.3.container.Network.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L216)   |  None  | str   | `glodrik-web.network`  | `None`  |  None |
| [glodrik_containers.3.container.Network.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L217)   |  None  | str   | `glodrik-api.network`  | `None`  |  None |
| [glodrik_containers.3.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L218)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.3.container.Volume.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L219)   |  None  | str   | `%h/.config/glodrik/api-upstream.conf:/etc/nginx/glodrik/api-upstream.conf:ro,z`  | `None`  |  None |
| [glodrik_containers.3.container.Volume.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L220)   |  None  | str   | `%h/.config/glodrik/resolver-glodrik-api.conf:/etc/nginx/glodrik/resolver.conf:ro,z`  | `None`  |  None |
| [glodrik_containers.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L222)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L222)   |  None  | str   | `glodrik-proxy`  | `None`  |  None |
| [glodrik_containers.4.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L223)   |  None  | str   | `Glodrik's reverse proxy (HTTPS)`  | `None`  |  None |
| [glodrik_containers.4.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L224)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.unit.Wants](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L225)   |  None  | str   | `glodrik-frontend.service`  | `None`  |  None |
| [glodrik_containers.4.unit.Requires](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L226)   |  None  | str   | `glodrik-proxy.socket`  | `None`  |  None |
| [glodrik_containers.4.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L227)   |  None  | str   | `glodrik-frontend.service glodrik-proxy.socket`  | `None`  |  None |
| [glodrik_containers.4.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L228)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L229)   |  None  | str   | `{{ glodrik_image_nginx }}`  | `None`  |  None |
| [glodrik_containers.4.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L230)   |  None  | str   | `glodrik-web.network`  | `None`  |  None |
| [glodrik_containers.4.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L232)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.4.container.Environment.NGINX](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L233)   |  None  | str   | `3;4;`  | `None`  |  None |
| [glodrik_containers.4.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L234)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.4.container.Volume.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L235)   |  None  | str   | `%h/.config/glodrik/nginx.conf:/etc/nginx/nginx.conf:ro,Z`  | `None`  |  None |
| [glodrik_containers.4.container.Volume.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L236)   |  None  | str   | `%h/.config/glodrik/resolver-glodrik-web.conf:/etc/nginx/glodrik/resolver.conf:ro,z`  | `None`  |  None |
| [glodrik_containers.4.container.Volume.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L237)   |  None  | str   | `%h/.config/glodrik/tls:/etc/nginx/tls:ro,Z`  | `None`  |  None |
| [glodrik_containers.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L239)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L239)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_containers.5.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L240)   |  None  | str   | `Glodrik's worker`  | `None`  |  None |
| [glodrik_containers.5.unit](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L241)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.unit.Requires](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L242)   |  None  | str   | `glodrik-valkey.service`  | `None`  |  None |
| [glodrik_containers.5.unit.After](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L243)   |  None  | str   | `glodrik-valkey.service glodrik-api.service`  | `None`  |  None |
| [glodrik_containers.5.unit.Wants](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L244)   |  None  | str   | `glodrik-api.service`  | `None`  |  None |
| [glodrik_containers.5.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L245)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L246)   |  None  | str   | `{{ glodrik_image_ghcr_registry }}/glodrik-worker:{{ glodrik_version }}`  | `None`  |  None |
| [glodrik_containers.5.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L247)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.5.container.Network.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L248)   |  None  | str   | `glodrik-valkey.network`  | `None`  |  None |
| [glodrik_containers.5.container.Network.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L249)   |  None  | str   | `glodrik-egress.network`  | `None`  |  None |
| [glodrik_containers.5.container.AddHost](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L250)   |  None  | str   | `{{ glodrik_local_names ¦ select ¦ product(['host-gateway']) ¦ map('join', ':') ¦ list }}`  | `None`  |  None |
| [glodrik_containers.5.container.Environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L251)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.GLODRIK_API_URL](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L252)   |  None  | str   | `http://glodrik-api:8000`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.GLODRIK_BROKER_IMAGE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L253)   |  None  | str   | `{{ glodrik_image_broker }}`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.GLODRIK_MANAGEMENT_EE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L254)   |  None  | str   | `{{ glodrik_image_management_ee }}`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.REGISTRY_AUTH_FILE](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L256)   |  None  | str   | `/etc/glodrik/registry-auth.json`  | `None`  |  None |
| [glodrik_containers.5.container.Environment.GLODRIK_TRUSTED_CA](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L257)   |  None  | str   | `/etc/glodrik/trusted-ca.pem`  | `None`  |  None |
| [glodrik_containers.5.container.Secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L258)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.5.container.Secret.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L259)   |  None  | str   | `glodrik-valkey-url,type=env,target=GLODRIK_VALKEY_URL`  | `None`  |  None |
| [glodrik_containers.5.container.Secret.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L260)   |  None  | str   | `glodrik-worker-token,type=env,target=GLODRIK_WORKER_TOKEN`  | `None`  |  None |
| [glodrik_containers.5.container.SecurityLabelType](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L264)   |  None  | str   | `container_engine_t`  | `None`  |  None |
| [glodrik_containers.5.container.Unmask](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L265)   |  None  | str   | `ALL`  | `None`  |  None |
| [glodrik_containers.5.container.AddDevice](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L266)   |  None  | str   | `/dev/net/tun`  | `None`  |  None |
| [glodrik_containers.5.container.Tmpfs](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L267)   |  None  | str   | `/run/user/65532:rw,mode=0700,U`  | `None`  |  None |
| [glodrik_containers.5.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L268)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_containers.5.container.Volume.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L269)   |  None  | str   | `glodrik-worker.volume:/var/lib/glodrik`  | `None`  |  None |
| [glodrik_containers.5.container.Volume.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L270)   |  None  | str   | `%h/.config/glodrik/registry-auth.json:/etc/glodrik/registry-auth.json:ro,Z`  | `None`  |  None |
| [glodrik_containers.5.container.Volume.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L271)   |  None  | str   | `%h/.config/glodrik/trusted-ca.pem:/etc/glodrik/trusted-ca.pem:ro,Z`  | `None`  |  None |
| [glodrik_containers.5.container.StopTimeout](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L273)   |  None  | int   | `300`  | `None`  |  None |
| [glodrik_containers.5.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L274)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_containers.5.service.TimeoutStopSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/defaults/main.yml#L275)   |  None  | int   | `330`  | `None`  |  None |
<details>
<summary><b>🖇️ Full descriptions for vars in defaults/main.yml</b></summary>
<br>
<b>glodrik_user:</b> None
<br>
<b>glodrik_uid:</b> The playbook passes the ID of the account that glodrik_runtime set up.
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
<b>glodrik_local_names:</b> Mapped to this machine for the worker and its jobs, as rootless podman's containers can't reach
<br>
<b>glodrik_local_names.0:</b> Mapped to this machine for the worker and its jobs, as rootless podman's containers can't reach
<br>
<b>glodrik_trusted_certificates:</b> A PEM file on this machine with Glodrik's HTTPS certificate or the CAs that signed it, for jobs
<br>
<b>glodrik_secrets_driver:</b> Leave empty to use Podman’s default secret storage.
<br>
<b>glodrik_secrets_driver_opts:</b> None
<br>
<b>glodrik_image_auth_file:</b> Leave empty to use Podman’s default registry credentials.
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
<b>glodrik_image_nginx:</b> None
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
<b>glodrik_containers.2.container.Volume:</b> None
<br>
<b>glodrik_containers.2.container.Volume.0:</b> None
<br>
<b>glodrik_containers.2.container.Volume.1:</b> None
<br>
<b>glodrik_containers.2.service:</b> None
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
<b>glodrik_containers.4.container.Network:</b> None
<br>
<b>glodrik_containers.4.container.Environment:</b> None
<br>
<b>glodrik_containers.4.container.Environment.NGINX:</b> None
<br>
<b>glodrik_containers.4.container.Volume:</b> None
<br>
<b>glodrik_containers.4.container.Volume.0:</b> None
<br>
<b>glodrik_containers.4.container.Volume.1:</b> None
<br>
<b>glodrik_containers.4.container.Volume.2:</b> None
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
<br>
</details>


### Vars

Available variables are listed below, along with default values.

**Variables in vars/*.yml can not be overriden on host and group base!**



#### File: vars/main.yml

| Variable     | Required     | Type       | Default        | Choices    | Comments       |
|--------------|--------------|-------------|-------------|-------------|-------------|
| [glodrik_app_services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L8)   |  false  | list   | `[]`  | `None`  |  Glodrik service shutdown order |
| [glodrik_app_services.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L9)   |  None  | str   | `glodrik-worker`  | `None`  |  None |
| [glodrik_app_services.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L10)   |  None  | str   | `glodrik-proxy.socket`  | `None`  |  None |
| [glodrik_app_services.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L10)   |  None  | str   | `glodrik-proxy`  | `None`  |  None |
| [glodrik_app_services.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L12)   |  None  | str   | `glodrik-frontend`  | `None`  |  None |
| [glodrik_app_services.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L13)   |  None  | str   | `glodrik-api`  | `None`  |  None |
| [glodrik_url_host](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L17)   |  false  | str   | `{{ glodrik_url ¦ ansible.builtin.urlsplit('hostname') }}`  | `None`  |  Host name of glodrik_url |
| [glodrik_home](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L21)   |  false  | str   | `/home/{{ glodrik_user }}`  | `None`  |  Home directory of the Glodrik account |
| [glodrik_environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L25)   |  false  | dict   | `{}`  | `None`  |  Environment for Podman and systemd as the Glodrik account |
| [glodrik_environment.XDG_RUNTIME_DIR](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L26)   |  None  | str   | `/run/user/{{ glodrik_uid }}`  | `None`  |  None |
| [glodrik_environment.DBUS_SESSION_BUS_ADDRESS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L27)   |  None  | str   | `unix:path=/run/user/{{ glodrik_uid }}/bus`  | `None`  |  None |
| [glodrik_tls_subject_alt_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L31)   |  false  | list   | `[]`  | `None`  |  Hostname or IP address on the generated HTTPS certificate |
| [glodrik_tls_subject_alt_name.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L32)   |  None  | str   | `{{ 'IP' if glodrik_name is match('^[0-9.]+$') else 'DNS' }}:{{ glodrik_name }}`  | `None`  |  None |
| [glodrik_network_names](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L36)   |  false  | str   | `{{ glodrik_container_networks ¦ map(attribute='name') }}`  | `None`  |  Names of Glodrik’s container networks |
| [glodrik_api_container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L40)   |  false  | str   | `{{ glodrik_containers ¦ selectattr('name', 'eq', 'glodrik-api') ¦ first }}`  | `None`  |  Container settings for the Glodrik API |
| [glodrik_api_networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L44)   |  false  | str   | `{{ glodrik_api_container['container']['Network'] ¦ map('splitext') ¦ map('first') }}`  | `None`  |  Names of the networks used by the Glodrik API |
| [glodrik_admin_environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik/vars/main.yml#L48)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Environment settings used to create the initial admin account |
<details>
<summary><b>🖇️ Full Descriptions for vars in vars/main.yml</b></summary>
<br>
<b>glodrik_app_services:</b> None
<br>
<b>glodrik_app_services.0:</b> None
<br>
<b>glodrik_app_services.1:</b> None
<br>
<b>glodrik_app_services.2:</b> None
<br>
<b>glodrik_app_services.3:</b> None
<br>
<b>glodrik_app_services.4:</b> None
<br>
<b>glodrik_url_host:</b> None
<br>
<b>glodrik_home:</b> None
<br>
<b>glodrik_environment:</b> None
<br>
<b>glodrik_environment.XDG_RUNTIME_DIR:</b> None
<br>
<b>glodrik_environment.DBUS_SESSION_BUS_ADDRESS:</b> None
<br>
<b>glodrik_tls_subject_alt_name:</b> None
<br>
<b>glodrik_tls_subject_alt_name.0:</b> None
<br>
<b>glodrik_network_names:</b> None
<br>
<b>glodrik_api_container:</b> None
<br>
<b>glodrik_api_networks:</b> None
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
| Set up the signing key for gateway access | community.crypto.openssh_keypair | False |
| Check for an existing HTTPS certificate | ansible.builtin.stat | False |
| Create the HTTPS certificate key | community.crypto.openssl_privatekey | True |
| Prepare the HTTPS certificate for the configured hostname | community.crypto.openssl_csr_pipe | True |
| Create a self-signed HTTPS certificate | community.crypto.x509_certificate | True |
| Give the worker the certificates for Glodrik's own address | ansible.builtin.copy | True |
| Configure the worker without certificates for Glodrik's own address | ansible.builtin.copy | True |
| Check for container registry credentials | ansible.builtin.stat | False |
| Configure the worker to use the saved registry credentials | ansible.builtin.copy | True |
| Configure the worker for downloads without registry credentials | ansible.builtin.copy | True |
| Configure the web proxy | ansible.builtin.template | False |
| Configure how the web proxy reaches the API | ansible.builtin.copy | False |
| Check whether the service configuration has changed | ansible.builtin.set_fact | False |

#### File: tasks/containers.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the Glodrik container networks | ansible.builtin.include_role | False |
| Configure persistent storage for Glodrik | ansible.builtin.include_role | False |
| Read the container network settings | containers.podman.podman_network_info | False |
| Configure the web proxies to find Glodrik services | ansible.builtin.template | False |
| Configure the Glodrik HTTPS listener | ansible.builtin.template | False |
| Configure the Glodrik containers | ansible.builtin.include_role | False |
| Check whether the changes require a Glodrik restart | ansible.builtin.set_fact | False |
| Stop Glodrik services before applying the changes | ansible.builtin.systemd_service | True |
| Start the database and job queue | ansible.builtin.systemd_service | False |
| Check whether the database needs an update | containers.podman.podman_container | True |
| Note whether the database needs an update | ansible.builtin.set_fact | False |
| Stop Glodrik services before updating the database | ansible.builtin.systemd_service | True |
| Update the Glodrik database | containers.podman.podman_container | True |
| Check whether the initial admin account was already set up | ansible.builtin.stat | False |
| Validate the password for the initial admin account | ansible.builtin.assert | True |
| Create the initial admin account | containers.podman.podman_container | True |
| Record that the initial admin setup is complete | ansible.builtin.copy | False |
| Start the Glodrik application services | ansible.builtin.systemd_service | False |
| Enable the HTTPS listener at boot | ansible.builtin.systemd_service | False |
| Download the container images the worker needs | containers.podman.podman_container_exec | True |
| Wait for Glodrik to respond over HTTPS | ansible.builtin.uri | False |
| Record the container images of this successful installation | ansible.builtin.include_role | False |
| Record the installed Glodrik version | ansible.builtin.copy | False |

#### File: tasks/main.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Read the installed Glodrik version | ansible.builtin.slurp | False |
| Make sure this installer isn't older than the installed Glodrik | ansible.builtin.assert | False |
| Install the packages for creating certificates | ansible.builtin.package | False |
| Open Glodrik’s port | ansible.builtin.include_role | False |
| Download Glodrik’s container images | ansible.builtin.include_role | False |
| Set up configuration and certificates | ansible.builtin.include_tasks | False |
| Set up installation secrets | ansible.builtin.include_tasks | False |
| Configure and start Glodrik services | ansible.builtin.include_tasks | False |

#### File: tasks/secrets.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Load existing installation secrets | containers.podman.podman_secret_info | False |
| Check for secrets from an older installation | ansible.builtin.slurp | False |
| Collect the secrets of the existing installation | ansible.builtin.set_fact | False |
| Check for an existing database if its password is missing | containers.podman.podman_volume_info | True |
| Require the saved password for an existing database | ansible.builtin.assert | True |
| Keep the existing installation credentials and generate missing ones | ansible.builtin.set_fact | False |
| Store the secrets required by Glodrik | containers.podman.podman_secret | False |
| Remove legacy configuration files after migrating installation secrets | ansible.builtin.file | False |







## Dependencies

This role requires the following other roles (see meta/defaults.yml):

None.
## Author Information
René Koch

#### License

AGPL-3.0-or-later

#### Minimum Ansible Version

2.17

#### Platforms

- **EL**:
  - 10

<!-- DOCSIBLE END -->
