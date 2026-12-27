<!-- DOCSIBLE START -->


# 📃 Role documentation - glodrik_runtime

Brief documentation of role **glodrik_runtime**.



Prepares a host for Glodrik's containers and runs them with rootless Podman or Docker


| Role information                | Value           |
|--------------------- |-----------------|
| Last dev update      | 2026-12-27 |
| Last release         | 2026-12-20 |
| README update        | 2026-12-27 |
| Version              | 0.2.2 |
| Category             | Ansible |
| Sub category         | Installation |
| Git Repository       | https://github.com/glodrik-forge/glodrik |




<details>
<summary><b>🧩 Argument Specifications in meta/argument_specs</b></summary>

### Key: main 
**Description**: ["Prepares a host for Glodrik's containers and runs them with rootless Podman or Docker"]


  - **glodrik_runtime_component**
    - **Required**: True
    - **Type**: str
    - **Default**: none
    - **Description**: Glodrik component that the containers belong to
  
  
  

  - **glodrik_runtime_engine**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container engine
  
      - **Choices**: 
    
          - podman
    
          - docker
    
  
  
  

  - **glodrik_runtime_user**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Dedicated Linux account that runs the containers
  
  
  

  - **glodrik_runtime_uid**
    - **Required**: False
    - **Type**: int
    - **Default**: none
    - **Description**: User ID of the service account
  
  
  

  - **glodrik_runtime_docker_daemon**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Settings of the account's rootless Docker daemon (Docker only)
  
  
  

  - **glodrik_runtime_compose**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Compose project (Docker only)
  
  
  

  - **glodrik_runtime_ports**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: TCP ports to open in firewalld or ufw, whichever is active
  
  
  

  - **glodrik_runtime_images**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Container images to download
  
  
  

  - **glodrik_runtime_debug_image**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Troubleshooting image for glodrikctl debug
  
  
  

  - **glodrik_runtime_proxy**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container that glodrikctl stop leaves running, to show the maintenance page
  
  
  

  - **glodrik_runtime_pull**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Download container images (false uses images already on the host)
  
  
  

  - **glodrik_runtime_image_auth_file**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Registry credentials file for image downloads
  
  
  

  - **glodrik_runtime_networks**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Container networks (Podman only)
  
  
  

  - **glodrik_runtime_volumes**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Persistent storage volumes (Podman only)
  
  
  

  - **glodrik_runtime_volumes_recreate**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Remove changed or unlisted storage volumes (deletes their data)
  
  
  

  - **glodrik_runtime_containers**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Containers (Podman only)
  
  
  

  - **glodrik_runtime_units_changed**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Other user units of the component changed and need loading too
  
  
  

  - **glodrik_runtime_settings_pattern**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Variables to save for updates
  
  
  

  - **glodrik_runtime_settings_skipped**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Variables not to save for updates
  
  
  

  - **glodrik_runtime_settings_secret**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Variables with secrets, whose names are saved without the values
  
  
  

  - **glodrik_runtime_settings_versioned**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Variables that follow the release
  
  
  

  - **glodrik_runtime_settings_extra**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: More settings to save for updates
  
  
  

  - **glodrik_runtime_settings_machines**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: The installation's machines, to save for updates
  
  
  

  - **glodrik_runtime_home**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Home directory of the service account
  
  
  

  - **glodrik_runtime_environment**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Environment for the container engine and systemd as the service account
  
  
  

  - **glodrik_runtime_config_dir**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Directory for the component's settings
  
  
  

  - **glodrik_runtime_quadlet_dir**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Directory for the container, network and storage definitions
  
  
  

  - **glodrik_runtime_directories**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Directories for settings and container definitions by container engine
  
  
  

  - **glodrik_runtime_other_engine_files**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Files that show an installation with the other container engine
  
  
  

  - **glodrik_runtime_docker_packages**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Docker packages from the distribution's repositories, by distribution
  
  
  

  - **glodrik_runtime_docker_rootless_dir**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Directory of dockerd-rootless.sh, which starts the rootless Docker daemon
  
  
  

  - **glodrik_runtime_docker_kernel_modules**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Kernel modules that rootless Docker needs
  
  
  

  - **glodrik_runtime_marker**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Line that marks the component's definitions
  
  
  

  - **glodrik_runtime_lowest_port**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Lowest port to open
  
  
  

  - **glodrik_runtime_public_ports**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Ports open to everyone
  
  
  

  - **glodrik_runtime_port_sources**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Ports with the addresses that may connect to them
  
  
  

  - **glodrik_runtime_images_state**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: File with the image IDs of the last successful run
  
  
  

  - **glodrik_runtime_settings_dir**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Directory of the settings saved for updates
  
  
  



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
| [glodrik_runtime_component](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L9)   |  true  | str   | ``  | `None`  |  Glodrik component that the containers belong to |
| [glodrik_runtime_engine](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L15)   |  false  | str   | `podman`  | `podman, docker`  |  Container engine |
| [glodrik_runtime_user](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L19)   |  false  | str   | `glodrik`  | `None`  |  Dedicated Linux account that runs the containers |
| [glodrik_runtime_uid](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L24)   |  false  | int   | `1000`  | `None`  |  User ID of the service account |
| [glodrik_runtime_docker_daemon](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L32)   |  false  | dict   | `{}`  | `None`  |  Settings of the account's rootless Docker daemon (Docker only) |
| [glodrik_runtime_docker_daemon.userland-proxy](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L33)   |  None  | bool   | `False`  | `None`  |  None |
| [glodrik_runtime_compose](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L37)   |  false  | dict   | `{}`  | `None`  |  Compose project (Docker only) |
| [glodrik_runtime_ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L45)   |  false  | list   | `[]`  | `None`  |  TCP ports to open in firewalld or ufw, whichever is active |
| [glodrik_runtime_images](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L49)   |  false  | list   | `[]`  | `None`  |  Container images to download |
| [glodrik_runtime_debug_image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L54)   |  false  | str   | ``  | `None`  |  Troubleshooting image for glodrikctl debug |
| [glodrik_runtime_proxy](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L59)   |  false  | str   | ``  | `None`  |  Container that glodrikctl stop leaves running, to show the maintenance page |
| [glodrik_runtime_pull](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L63)   |  false  | bool   | `True`  | `None`  |  Download container images (false uses images already on the host) |
| [glodrik_runtime_image_auth_file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L68)   |  false  | str   | ``  | `None`  |  Registry credentials file for image downloads |
| [glodrik_runtime_networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L73)   |  false  | list   | `[]`  | `None`  |  Container networks (Podman only) |
| [glodrik_runtime_volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L78)   |  false  | list   | `[]`  | `None`  |  Persistent storage volumes (Podman only) |
| [glodrik_runtime_volumes_recreate](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L82)   |  false  | bool   | `False`  | `None`  |  Remove changed or unlisted storage volumes (deletes their data) |
| [glodrik_runtime_containers](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L91)   |  false  | list   | `[]`  | `None`  |  Containers (Podman only) |
| [glodrik_runtime_units_changed](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L95)   |  false  | bool   | `False`  | `None`  |  Other user units of the component changed and need loading too |
| [glodrik_runtime_settings_pattern](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L100)   |  false  | str   | `glodrik_`  | `None`  |  Variables to save for updates |
| [glodrik_runtime_settings_skipped](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L104)   |  false  | list   | `[]`  | `None`  |  Variables not to save for updates |
| [glodrik_runtime_settings_secret](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L108)   |  false  | list   | `[]`  | `None`  |  Variables with secrets, whose names are saved without the values |
| [glodrik_runtime_settings_versioned](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L113)   |  false  | list   | `[]`  | `None`  |  Variables that follow the release |
| [glodrik_runtime_settings_extra](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L117)   |  false  | dict   | `{}`  | `None`  |  More settings to save for updates |
| [glodrik_runtime_settings_machines](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L122)   |  false  | list   | `[]`  | `None`  |  The installation's machines, to save for updates |
<details>
<summary><b>🖇️ Full descriptions for vars in defaults/main.yml</b></summary>
<br>
<b>glodrik_runtime_component:</b> Such as glodrik or glodrik-gateway. Its settings are in ~/.config/<component>.
<br>
<b>glodrik_runtime_engine:</b> With docker, Docker Engine, its Compose plugin and its rootless extras must be installed already.
<br>
<b>glodrik_runtime_user:</b> None
<br>
<b>glodrik_runtime_uid:</b> The containers' tasks run with this account's runtime directory.
<br>
<b>glodrik_runtime_docker_daemon:</b> Without the userland proxy, the audit log has the users' addresses instead of the container network's. Before<br>
Docker 29, the playbook keeps the userland proxy: without it, rootless Docker publishes no ports.<br>
<br>
<b>glodrik_runtime_docker_daemon.userland-proxy:</b> None
<br>
<b>glodrik_runtime_compose:</b> None
<br>
<b>glodrik_runtime_ports:</b> Each entry needs port. With sources, only these addresses (IPv4 or IPv6, with or without a prefix length) may<br>
connect; without, everyone may.<br>
<br>
<b>glodrik_runtime_images:</b> None
<br>
<b>glodrik_runtime_debug_image:</b> One of glodrik_runtime_images.
<br>
<b>glodrik_runtime_proxy:</b> With its socket. Empty stops all.
<br>
<b>glodrik_runtime_pull:</b> None
<br>
<b>glodrik_runtime_image_auth_file:</b> Podman only. Leave empty to use its default registry credentials.
<br>
<b>glodrik_runtime_networks:</b> Each entry needs a name. Optional keys are internal, driver, subnet, gateway, ip_range, dns and routes.
<br>
<b>glodrik_runtime_volumes:</b> Each entry needs a name. Optional settings include driver, type, device, options and labels.
<br>
<b>glodrik_runtime_volumes_recreate:</b> None
<br>
<b>glodrik_runtime_containers:</b> Each entry needs name, description and container.<br>
Use Quadlet settings in container and the optional unit and service sections.<br>
The networks and volumes entry points stop and remove the containers not listed first, so give them the list too.<br>
<br>
<b>glodrik_runtime_units_changed:</b> None
<br>
<b>glodrik_runtime_settings_pattern:</b> A regular expression. Those of them that the inventory or the command line sets are saved.
<br>
<b>glodrik_runtime_settings_skipped:</b> None
<br>
<b>glodrik_runtime_settings_secret:</b> None
<br>
<b>glodrik_runtime_settings_versioned:</b> If the inventory sets one, updates need the inventory. Saved without the value.
<br>
<b>glodrik_runtime_settings_extra:</b> None
<br>
<b>glodrik_runtime_settings_machines:</b> Each with name, groups, glodrik_name and address.
<br>
<br>
</details>


### Vars

Available variables are listed below, along with default values.

**Variables in vars/*.yml can not be overriden on host and group base!**



#### File: vars/main.yml

| Variable     | Required     | Type       | Default        | Choices    | Comments       |
|--------------|--------------|-------------|-------------|-------------|-------------|
| [glodrik_runtime_home](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L8)   |  false  | str   | `/home/{{ glodrik_runtime_user }}`  | `None`  |  Home directory of the service account |
| [glodrik_runtime_environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L12)   |  false  | dict   | `{}`  | `None`  |  Environment for the container engine and systemd as the service account |
| [glodrik_runtime_environment.XDG_RUNTIME_DIR](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L13)   |  None  | str   | `/run/user/{{ glodrik_runtime_uid }}`  | `None`  |  None |
| [glodrik_runtime_environment.DBUS_SESSION_BUS_ADDRESS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L14)   |  None  | str   | `unix:path=/run/user/{{ glodrik_runtime_uid }}/bus`  | `None`  |  None |
| [glodrik_runtime_environment.DOCKER_HOST](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L15)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_runtime_config_dir](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L20)   |  false  | str   | `{{ glodrik_runtime_home }}/.config/{{ glodrik_runtime_component }}`  | `None`  |  Directory for the component's settings |
| [glodrik_runtime_quadlet_dir](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L24)   |  false  | str   | `{{ glodrik_runtime_home }}/.config/containers/systemd`  | `None`  |  Directory for the container, network and storage definitions |
| [glodrik_runtime_directories](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L28)   |  false  | dict   | `{}`  | `None`  |  Directories for settings and container definitions by container engine |
| [glodrik_runtime_directories.podman](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L29)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_runtime_directories.podman.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L30)   |  None  | str   | `{{ glodrik_runtime_config_dir }}`  | `None`  |  None |
| [glodrik_runtime_directories.podman.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L31)   |  None  | str   | `{{ glodrik_runtime_quadlet_dir }}`  | `None`  |  None |
| [glodrik_runtime_directories.podman.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L32)   |  None  | str   | `{{ glodrik_runtime_home }}/.config/containers/storage.conf.d`  | `None`  |  None |
| [glodrik_runtime_directories.docker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L33)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_runtime_directories.docker.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L34)   |  None  | str   | `{{ glodrik_runtime_config_dir }}`  | `None`  |  None |
| [glodrik_runtime_directories.docker.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L35)   |  None  | str   | `{{ glodrik_runtime_home }}/.config/docker`  | `None`  |  None |
| [glodrik_runtime_directories.docker.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L36)   |  None  | str   | `{{ glodrik_runtime_home }}/.config/systemd/user`  | `None`  |  None |
| [glodrik_runtime_other_engine_files](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L40)   |  false  | dict   | `{}`  | `None`  |  Files that show an installation with the other container engine |
| [glodrik_runtime_other_engine_files.podman](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L41)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_runtime_other_engine_files.podman.path](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L42)   |  None  | str   | `{{ glodrik_runtime_config_dir }}`  | `None`  |  None |
| [glodrik_runtime_other_engine_files.podman.pattern](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L43)   |  None  | str   | `compose.yml`  | `None`  |  None |
| [glodrik_runtime_other_engine_files.docker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L44)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_runtime_other_engine_files.docker.path](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L45)   |  None  | str   | `{{ glodrik_runtime_quadlet_dir }}`  | `None`  |  None |
| [glodrik_runtime_other_engine_files.docker.pattern](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L46)   |  None  | str   | `glodrik-*.container`  | `None`  |  None |
| [glodrik_runtime_docker_packages](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L51)   |  false  | dict   | `{}`  | `None`  |  Docker packages from the distribution's repositories, by distribution |
| [glodrik_runtime_docker_packages.Debian](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L52)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_runtime_docker_packages.Debian.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L53)   |  None  | str   | `docker.io`  | `None`  |  None |
| [glodrik_runtime_docker_packages.Debian.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L54)   |  None  | str   | `docker-cli`  | `None`  |  None |
| [glodrik_runtime_docker_packages.Debian.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L55)   |  None  | str   | `docker-compose`  | `None`  |  None |
| [glodrik_runtime_docker_packages.Debian.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L56)   |  None  | str   | `rootlesskit`  | `None`  |  None |
| [glodrik_runtime_docker_packages.Ubuntu](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L57)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_runtime_docker_packages.Ubuntu.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L58)   |  None  | str   | `docker.io`  | `None`  |  None |
| [glodrik_runtime_docker_packages.Ubuntu.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L59)   |  None  | str   | `docker-compose-v2`  | `None`  |  None |
| [glodrik_runtime_docker_packages.Ubuntu.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L60)   |  None  | str   | `rootlesskit`  | `None`  |  None |
| [glodrik_runtime_docker_rootless_dir](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L64)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Directory of dockerd-rootless.sh, which starts the rootless Docker daemon |
| [glodrik_runtime_docker_kernel_modules](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L70)   |  false  | list   | `[]`  | `None`  |  Kernel modules that rootless Docker needs |
| [glodrik_runtime_docker_kernel_modules.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L71)   |  None  | str   | `nf_tables`  | `None`  |  None |
| [glodrik_runtime_docker_kernel_modules.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L72)   |  None  | str   | `br_netfilter`  | `None`  |  None |
| [glodrik_runtime_marker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L76)   |  false  | str   | `X-Glodrik-Component={{ glodrik_runtime_component }}`  | `None`  |  Line that marks the component's definitions |
| [glodrik_runtime_lowest_port](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L80)   |  false  | str   | `{{ glodrik_runtime_ports ¦ map(attribute='port') ¦ map('int') ¦ min ¦ default(1024) }}`  | `None`  |  Lowest port to open |
| [glodrik_runtime_public_ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L84)   |  false  | str   | `{{ glodrik_runtime_ports ¦ rejectattr('sources', 'defined') ¦ map(attribute='port') }}`  | `None`  |  Ports open to everyone |
| [glodrik_runtime_port_sources](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L88)   |  false  | str   | `{{ glodrik_runtime_ports ¦ subelements('sources', skip_missing=true) }}`  | `None`  |  Ports with the addresses that may connect to them |
| [glodrik_runtime_images_state](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L92)   |  false  | str   | `{{ glodrik_runtime_config_dir }}/images`  | `None`  |  File with the image IDs of the last successful run |
| [glodrik_runtime_settings_dir](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L97)   |  false  | str   | `/etc/glodrik-installer`  | `None`  |  Directory of the settings saved for updates |
<details>
<summary><b>🖇️ Full Descriptions for vars in vars/main.yml</b></summary>
<br>
<b>glodrik_runtime_home:</b> None
<br>
<b>glodrik_runtime_environment:</b> None
<br>
<b>glodrik_runtime_environment.XDG_RUNTIME_DIR:</b> None
<br>
<b>glodrik_runtime_environment.DBUS_SESSION_BUS_ADDRESS:</b> None
<br>
<b>glodrik_runtime_environment.DOCKER_HOST:</b> None
<br>
<b>glodrik_runtime_config_dir:</b> None
<br>
<b>glodrik_runtime_quadlet_dir:</b> None
<br>
<b>glodrik_runtime_directories:</b> None
<br>
<b>glodrik_runtime_directories.podman:</b> None
<br>
<b>glodrik_runtime_directories.podman.0:</b> None
<br>
<b>glodrik_runtime_directories.podman.1:</b> None
<br>
<b>glodrik_runtime_directories.podman.2:</b> None
<br>
<b>glodrik_runtime_directories.docker:</b> None
<br>
<b>glodrik_runtime_directories.docker.0:</b> None
<br>
<b>glodrik_runtime_directories.docker.1:</b> None
<br>
<b>glodrik_runtime_directories.docker.2:</b> None
<br>
<b>glodrik_runtime_other_engine_files:</b> None
<br>
<b>glodrik_runtime_other_engine_files.podman:</b> None
<br>
<b>glodrik_runtime_other_engine_files.podman.path:</b> None
<br>
<b>glodrik_runtime_other_engine_files.podman.pattern:</b> None
<br>
<b>glodrik_runtime_other_engine_files.docker:</b> None
<br>
<b>glodrik_runtime_other_engine_files.docker.path:</b> None
<br>
<b>glodrik_runtime_other_engine_files.docker.pattern:</b> None
<br>
<b>glodrik_runtime_docker_packages:</b> Elsewhere, Docker must be installed already.
<br>
<b>glodrik_runtime_docker_packages.Debian:</b> None
<br>
<b>glodrik_runtime_docker_packages.Debian.0:</b> None
<br>
<b>glodrik_runtime_docker_packages.Debian.1:</b> None
<br>
<b>glodrik_runtime_docker_packages.Debian.2:</b> None
<br>
<b>glodrik_runtime_docker_packages.Debian.3:</b> None
<br>
<b>glodrik_runtime_docker_packages.Ubuntu:</b> None
<br>
<b>glodrik_runtime_docker_packages.Ubuntu.0:</b> None
<br>
<b>glodrik_runtime_docker_packages.Ubuntu.1:</b> None
<br>
<b>glodrik_runtime_docker_packages.Ubuntu.2:</b> None
<br>
<b>glodrik_runtime_docker_rootless_dir:</b> None
<br>
<b>glodrik_runtime_docker_kernel_modules:</b> None
<br>
<b>glodrik_runtime_docker_kernel_modules.0:</b> None
<br>
<b>glodrik_runtime_docker_kernel_modules.1:</b> None
<br>
<b>glodrik_runtime_marker:</b> None
<br>
<b>glodrik_runtime_lowest_port:</b> None
<br>
<b>glodrik_runtime_public_ports:</b> None
<br>
<b>glodrik_runtime_port_sources:</b> None
<br>
<b>glodrik_runtime_images_state:</b> None
<br>
<b>glodrik_runtime_settings_dir:</b> Root's, and the same whichever account runs the containers.
<br>
<br>
</details>


## Tasks

Description of all tasks and used modules.


#### File: tasks/compose.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the Compose project | ansible.builtin.copy | False |
| Note whether the containers need a restart for their new settings | ansible.builtin.set_fact | False |

#### File: tasks/containers.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the containers | ansible.builtin.include_tasks | False |

#### File: tasks/docker_account.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Set up rootless Docker for the service account | ansible.builtin.include_tasks | False |
| Read the user IDs of the service account's containers | ansible.builtin.slurp | False |
| Note the first user ID of the service account's containers | ansible.builtin.set_fact | False |

#### File: tasks/docker_daemon.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the Docker daemon | ansible.builtin.copy | False |
| Create the service of the rootless Docker daemon | ansible.builtin.template | False |
| Run the rootless Docker daemon now and at boot | ansible.builtin.systemd_service | False |

#### File: tasks/docker_images.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Download the container images | community.docker.docker_image_pull | True |
| Check which container images are available | community.docker.docker_image_info | False |

#### File: tasks/docker_packages.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Install Docker, its Compose plugin and rootlesskit from the distribution | ansible.builtin.package | True |
| Look for Docker, its Compose plugin and its rootless extras | ansible.builtin.command | False |
| Make sure Docker is installed | ansible.builtin.assert | False |
| Install the packages for managing containers | ansible.builtin.package | False |
| Load the kernel modules for rootless Docker at boot | ansible.builtin.copy | False |
| Load the kernel modules before Docker starts | ansible.builtin.meta | False |

#### File: tasks/images.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Download the container images | ansible.builtin.include_tasks | False |
| Compare the container images with those of the last run | ansible.builtin.include_tasks | False |
| Tell glodrikctl the component, the container engine, the troubleshooting image and the proxy | ansible.builtin.template | False |

#### File: tasks/images_compare.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Verify all required container images are available | ansible.builtin.assert | False |
| Read the image versions of the last successful run | ansible.builtin.slurp | False |
| Check whether the container images have changed | ansible.builtin.set_fact | False |

#### File: tasks/images_record.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Record the container images of this successful run | ansible.builtin.copy | False |

#### File: tasks/main.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Find an installation with the other container engine | ansible.builtin.find | False |
| Make sure the container engine of an existing installation stays the same | ansible.builtin.assert | False |
| Install the container engine or check that it is there | ansible.builtin.include_tasks | False |
| Create the service account {{ glodrik_runtime_user }} | ansible.builtin.user | False |
| Keep the services running after sign-out | ansible.builtin.command | False |
| Create the directories for settings and container definitions | ansible.builtin.file | False |
| Install glodrikctl, which shows, starts and stops the containers | ansible.builtin.copy | False |
| Set up the container engine for the service account | ansible.builtin.include_tasks | False |

#### File: tasks/networks.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the container networks | ansible.builtin.include_tasks | False |

#### File: tasks/podman_account.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure Podman for interactive sign-ins | ansible.builtin.template | False |
| Reach the network-online target at boot, which rootless Quadlet services wait for | ansible.builtin.file | False |
| Reach the network-online target now | ansible.builtin.systemd_service | False |
| Read the Podman version | ansible.builtin.command | False |
| Skip the disk sync of each copied file on a container's first start | ansible.builtin.copy | False |

#### File: tasks/podman_containers.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Stop and remove the containers no longer configured | ansible.builtin.include_tasks | False |
| Configure the containers | ansible.builtin.template | False |
| Load the changed container definitions | ansible.builtin.systemd_service | True |
| Note whether the containers need a restart for their new settings | ansible.builtin.set_fact | False |

#### File: tasks/podman_containers_retired.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Find the containers configured before | ansible.builtin.find | False |
| Look for containers that are no longer configured | ansible.builtin.set_fact | False |
| Stop the containers no longer configured | ansible.builtin.systemd_service | False |
| Remove the containers no longer configured | ansible.builtin.file | False |

#### File: tasks/podman_images.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Download the container images | containers.podman.podman_image | True |
| Check which container images are available | containers.podman.podman_image_info | False |

#### File: tasks/podman_packages.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Install Podman | ansible.builtin.package | False |

#### File: tasks/podman_quadlet_objects.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Stop and remove the containers no longer configured, which may use what goes | ansible.builtin.include_tasks | False |
| Find existing definitions for container {{ _glodrik_runtime_kind ~ 's' }} | ansible.builtin.find | False |
| Configure container {{ _glodrik_runtime_kind ~ 's' }} | ansible.builtin.template | False |
| Look for changed or no longer configured {{ _glodrik_runtime_kind ~ 's' }} | ansible.builtin.set_fact | False |
| Stop services before replacing or removing affected {{ _glodrik_runtime_kind ~ 's' }} | ansible.builtin.systemd_service | True |
| Remove networks being replaced or retired | containers.podman.podman_network | True |
| Remove storage volumes and their data when replacement is enabled | containers.podman.podman_volume | True |
| Report storage volumes that keep their existing settings | ansible.builtin.debug | True |
| Remove unused definitions for container {{ _glodrik_runtime_kind ~ 's' }} | ansible.builtin.file | False |
| Reload service definitions after network or storage changes | ansible.builtin.systemd_service | True |
| Check which container networks are available | containers.podman.podman_network_info | True |
| Check which storage volumes are available | containers.podman.podman_volume_info | True |
| Note which networks and storage volumes exist | ansible.builtin.set_fact | False |
| Start or restore the configured container {{ _glodrik_runtime_kind ~ 's' }} | ansible.builtin.systemd_service | False |

#### File: tasks/ports.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Check whether firewalld is running | ansible.builtin.command | False |
| Check whether ufw is active | ansible.builtin.command | False |
| Allow unprivileged services to listen on port {{ glodrik_runtime_lowest_port }} | ansible.posix.sysctl | True |
| Allow connections from everywhere through firewalld | ansible.posix.firewalld | True |
| Allow connections from the listed addresses through firewalld | ansible.posix.firewalld | True |
| Allow connections from everywhere through ufw | ansible.builtin.command | True |
| Allow connections from the listed addresses through ufw | ansible.builtin.command | True |

#### File: tasks/settings.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create the directory of the settings for updates | ansible.builtin.file | False |
| Save the inventory's settings for updates without it | ansible.builtin.copy | False |

#### File: tasks/volumes.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the persistent storage | ansible.builtin.include_tasks | False |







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
