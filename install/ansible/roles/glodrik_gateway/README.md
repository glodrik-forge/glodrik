<!-- DOCSIBLE START -->


# 📃 Role documentation - glodrik_gateway

Brief documentation of role **glodrik_gateway**.



Installs or updates a Glodrik gateway with rootless Podman or Docker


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
**Description**: ['Installs or updates a Glodrik gateway with rootless Podman or Docker']


  - **glodrik_gateway_container_engine**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container engine that runs the gateway
  
      - **Choices**: 
    
          - podman
    
          - docker
    
  
  
  

  - **glodrik_gateway_user**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Dedicated Linux account for running the gateway
  
  
  

  - **glodrik_gateway_uid**
    - **Required**: True
    - **Type**: str
    - **Default**: none
    - **Description**: User ID of the gateway account
  
  
  

  - **glodrik_gateway_glodrik_host**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Glodrik machine (inventory name) that registers the gateway and has the key it trusts
  
  
  

  - **glodrik_gateway_update_only**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Only update an installed gateway
  
  
  

  - **glodrik_gateway_allow_from**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Addresses allowed to connect to the gateway on port 2222
  
  
  

  - **glodrik_gateway_register**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Register the gateway in Glodrik
  
  
  

  - **glodrik_gateway_name**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The gateway's name in Glodrik
  
  
  

  - **glodrik_gateway_address**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Address Glodrik's workers reach the gateway at
  
  
  

  - **glodrik_gateway_organization**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Organization that owns the gateway in Glodrik
  
  
  

  - **glodrik_gateway_team**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Team of the organization that owns the gateway in Glodrik
  
  
  

  - **glodrik_gateway_pull**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Download the container image (false uses the image already on the host)
  
  
  

  - **glodrik_gateway_image_auth_file**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Registry credentials file for the image download
  
  
  

  - **glodrik_gateway_image_ghcr_registry**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Registry and repository prefix for the gateway image
  
  
  

  - **glodrik_gateway_version**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Version of the gateway image
  
  
  

  - **glodrik_gateway_image**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Gateway image
  
  
  

  - **glodrik_gateway_debug_image**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Troubleshooting image for glodrikctl debug
  
  
  

  - **glodrik_gateway_containers**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Container settings for the gateway (Podman only)
  
  
  

  - **glodrik_gateway_compose**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Compose project of the gateway (Docker only)
  
  
  

  - **glodrik_gateway_glodrik_hosts**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Glodrik machines (inventory names) whose jobs use the gateway
  
  
  

  - **glodrik_gateway_home**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Home directory of the gateway account
  
  
  

  - **glodrik_gateway_environment**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Environment for the container engine and systemd as the gateway account
  
  
  

  - **glodrik_gateway_glodrik_engine**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Container engine on the Glodrik host
  
  
  

  - **glodrik_gateway_glodrik_user**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Glodrik account on the Glodrik host
  
  
  

  - **glodrik_gateway_glodrik_home**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Home directory of the Glodrik account on the Glodrik host
  
  
  

  - **glodrik_gateway_register_command**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Command that registers the gateway in Glodrik
  
  
  

  - **glodrik_gateway_machines**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: The Glodrik machines and this one, saved for updates of the gateway
  
  
  

  - **glodrik_gateway_settings_versioned**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Variables that follow the release
  
  
  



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
| [glodrik_gateway_container_engine](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L10)   |  false  | str   | `podman`  | `podman, docker`  |  Container engine that runs the gateway |
| [glodrik_gateway_user](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L14)   |  false  | str   | `glodrik`  | `None`  |  Dedicated Linux account for running the gateway |
| [glodrik_gateway_uid](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L19)   |  true  | str   | `{{ undef(hint='Set glodrik_gateway_uid to the user ID of glodrik_gateway_user.') }}`  | `None`  |  User ID of the gateway account |
| [glodrik_gateway_glodrik_host](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L24)   |  false  | str   | `{{ groups['glodrik'][0] }}`  | `None`  |  Glodrik machine (inventory name) that registers the gateway and has the key it trusts |
| [glodrik_gateway_update_only](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L29)   |  false  | bool   | `False`  | `None`  |  Only update an installed gateway |
| [glodrik_gateway_allow_from](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L34)   |  false  | list   | `[]`  | `None`  |  Addresses allowed to connect to the gateway on port 2222 |
| [glodrik_gateway_register](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L39)   |  false  | bool   | `True`  | `None`  |  Register the gateway in Glodrik |
| [glodrik_gateway_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L43)   |  false  | str   | `{{ inventory_hostname }}`  | `None`  |  The gateway's name in Glodrik |
| [glodrik_gateway_address](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L47)   |  false  | str   | `{{ ansible_facts['default_ipv4']['address'] }}`  | `None`  |  Address Glodrik's workers reach the gateway at |
| [glodrik_gateway_organization](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L51)   |  false  | str   | `Default`  | `None`  |  Organization that owns the gateway in Glodrik |
| [glodrik_gateway_team](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L56)   |  false  | str   | ``  | `None`  |  Team of the organization that owns the gateway in Glodrik |
| [glodrik_gateway_pull](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L60)   |  false  | bool   | `True`  | `None`  |  Download the container image (false uses the image already on the host) |
| [glodrik_gateway_image_auth_file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L65)   |  false  | str   | ``  | `None`  |  Registry credentials file for the image download |
| [glodrik_gateway_image_ghcr_registry](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L69)   |  false  | str   | `ghcr.io/glodrik-forge`  | `None`  |  Registry and repository prefix for the gateway image |
| [glodrik_gateway_version](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L74)   |  false  | str   | `{{ lookup('ansible.builtin.file', playbook_dir ~ '/VERSION') }}`  | `None`  |  Version of the gateway image |
| [glodrik_gateway_image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L78)   |  false  | str   | `{{ glodrik_gateway_image_ghcr_registry }}/glodrik-gateway:{{ glodrik_gateway_version }}`  | `None`  |  Gateway image |
| [glodrik_gateway_debug_image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L82)   |  false  | str   | `{{ glodrik_gateway_image_ghcr_registry }}/glodrik-debug:{{ glodrik_gateway_version }}`  | `None`  |  Troubleshooting image for glodrikctl debug |
| [glodrik_gateway_containers](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L90)   |  false  | list   | `[]`  | `None`  |  Container settings for the gateway (Podman only) |
| [glodrik_gateway_containers.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L91)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_gateway_containers.0.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L91)   |  None  | str   | `glodrik-gateway`  | `None`  |  None |
| [glodrik_gateway_containers.0.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L92)   |  None  | str   | `Glodrik's gateway`  | `None`  |  None |
| [glodrik_gateway_containers.0.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L93)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_gateway_containers.0.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L94)   |  None  | str   | `{{ glodrik_gateway_image }}`  | `None`  |  None |
| [glodrik_gateway_containers.0.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L95)   |  None  | str   | `host`  | `None`  |  None |
| [glodrik_gateway_containers.0.container.UserNS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L96)   |  None  | str   | `keep-id:uid=65532,gid=65532`  | `None`  |  None |
| [glodrik_gateway_containers.0.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L97)   |  None  | str   | `%h/.config/glodrik-gateway:/etc/glodrik-gateway:Z`  | `None`  |  None |
| [glodrik_gateway_containers.0.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L98)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_gateway_containers.0.service.ExecStartPost](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L101)   |  None  | str   | `-/usr/bin/sync --file-system %h/.local/share/containers/storage`  | `None`  |  None |
| [glodrik_gateway_containers.0.service.TimeoutStartSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L103)   |  None  | int   | `900`  | `None`  |  None |
| [glodrik_gateway_compose](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L107)   |  false  | dict   | `{}`  | `None`  |  Compose project of the gateway (Docker only) |
| [glodrik_gateway_compose.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L108)   |  None  | str   | `glodrik-gateway`  | `None`  |  None |
| [glodrik_gateway_compose.services](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L109)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_gateway_compose.services.gateway](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L110)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_gateway_compose.services.gateway.container_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L111)   |  None  | str   | `glodrik-gateway`  | `None`  |  None |
| [glodrik_gateway_compose.services.gateway.hostname](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L112)   |  None  | str   | `glodrik-gateway`  | `None`  |  None |
| [glodrik_gateway_compose.services.gateway.image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L113)   |  None  | str   | `{{ glodrik_gateway_image }}`  | `None`  |  None |
| [glodrik_gateway_compose.services.gateway.restart](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L114)   |  None  | str   | `always`  | `None`  |  None |
| [glodrik_gateway_compose.services.gateway.ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L115)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_gateway_compose.services.gateway.ports.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L115)   |  None  | str   | `2222:2222`  | `None`  |  None |
| [glodrik_gateway_compose.services.gateway.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L116)   |  None  | list   | `[]`  | `None`  |  None |
| [glodrik_gateway_compose.services.gateway.volumes.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L117)   |  None  | str   | `state:/etc/glodrik-gateway`  | `None`  |  None |
| [glodrik_gateway_compose.services.gateway.volumes.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L118)   |  None  | str   | `./user_ca.pub:/etc/glodrik-gateway/user_ca.pub:ro`  | `None`  |  None |
| [glodrik_gateway_compose.volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L119)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_gateway_compose.volumes.state](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L120)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_gateway_compose.volumes.state.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L120)   |  None  | str   | `glodrik-gateway`  | `None`  |  None |
<details>
<summary><b>🖇️ Full descriptions for vars in defaults/main.yml</b></summary>
<br>
<b>glodrik_gateway_container_engine:</b> With docker, Docker Engine, its Compose plugin and its rootless extras must be installed already.
<br>
<b>glodrik_gateway_user:</b> None
<br>
<b>glodrik_gateway_uid:</b> The playbook passes the ID of the account that glodrik_runtime set up.
<br>
<b>glodrik_gateway_glodrik_host:</b> All machines in the group glodrik may connect to the gateway.
<br>
<b>glodrik_gateway_update_only:</b> It keeps the key it trusts, its registration and the settings saved for updates (update.yml).
<br>
<b>glodrik_gateway_allow_from:</b> IPv4 or IPv6, with or without a prefix length. Empty for the IPv4 addresses of the Glodrik machines.
<br>
<b>glodrik_gateway_register:</b> The playbook creates it in Glodrik, or updates its address, so jobs can use it right away.
<br>
<b>glodrik_gateway_name:</b> None
<br>
<b>glodrik_gateway_address:</b> None
<br>
<b>glodrik_gateway_organization:</b> None
<br>
<b>glodrik_gateway_team:</b> Leave empty for the whole organization.
<br>
<b>glodrik_gateway_pull:</b> None
<br>
<b>glodrik_gateway_image_auth_file:</b> Podman only. Leave empty to use its default registry credentials.
<br>
<b>glodrik_gateway_image_ghcr_registry:</b> None
<br>
<b>glodrik_gateway_version:</b> From the installer's VERSION file, the release's version in its tarball and latest in the repository.
<br>
<b>glodrik_gateway_image:</b> None
<br>
<b>glodrik_gateway_debug_image:</b> None
<br>
<b>glodrik_gateway_containers:</b> Each entry needs name, description and container.<br>
Use Quadlet settings in container and the optional unit and service sections.<br>
<br>
<b>glodrik_gateway_containers.0:</b> None
<br>
<b>glodrik_gateway_containers.0.name:</b> None
<br>
<b>glodrik_gateway_containers.0.description:</b> None
<br>
<b>glodrik_gateway_containers.0.container:</b> None
<br>
<b>glodrik_gateway_containers.0.container.Image:</b> None
<br>
<b>glodrik_gateway_containers.0.container.Network:</b> None
<br>
<b>glodrik_gateway_containers.0.container.UserNS:</b> None
<br>
<b>glodrik_gateway_containers.0.container.Volume:</b> None
<br>
<b>glodrik_gateway_containers.0.service:</b> None
<br>
<b>glodrik_gateway_containers.0.service.ExecStartPost:</b> None
<br>
<b>glodrik_gateway_containers.0.service.TimeoutStartSec:</b> None
<br>
<b>glodrik_gateway_compose:</b> None
<br>
<b>glodrik_gateway_compose.name:</b> None
<br>
<b>glodrik_gateway_compose.services:</b> None
<br>
<b>glodrik_gateway_compose.services.gateway:</b> None
<br>
<b>glodrik_gateway_compose.services.gateway.container_name:</b> None
<br>
<b>glodrik_gateway_compose.services.gateway.hostname:</b> None
<br>
<b>glodrik_gateway_compose.services.gateway.image:</b> None
<br>
<b>glodrik_gateway_compose.services.gateway.restart:</b> None
<br>
<b>glodrik_gateway_compose.services.gateway.ports:</b> None
<br>
<b>glodrik_gateway_compose.services.gateway.ports.0:</b> None
<br>
<b>glodrik_gateway_compose.services.gateway.volumes:</b> None
<br>
<b>glodrik_gateway_compose.services.gateway.volumes.0:</b> None
<br>
<b>glodrik_gateway_compose.services.gateway.volumes.1:</b> None
<br>
<b>glodrik_gateway_compose.volumes:</b> None
<br>
<b>glodrik_gateway_compose.volumes.state:</b> None
<br>
<b>glodrik_gateway_compose.volumes.state.name:</b> None
<br>
<br>
</details>


### Vars

Available variables are listed below, along with default values.

**Variables in vars/*.yml can not be overriden on host and group base!**



#### File: vars/main.yml

| Variable     | Required     | Type       | Default        | Choices    | Comments       |
|--------------|--------------|-------------|-------------|-------------|-------------|
| [glodrik_gateway_glodrik_hosts](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L8)   |  false  | str   | `{{ groups['glodrik'] ¦ default([glodrik_gateway_glodrik_host]) }}`  | `None`  |  Glodrik machines (inventory names) whose jobs use the gateway |
| [glodrik_gateway_home](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L12)   |  false  | str   | `/home/{{ glodrik_gateway_user }}`  | `None`  |  Home directory of the gateway account |
| [glodrik_gateway_environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L16)   |  false  | dict   | `{}`  | `None`  |  Environment for the container engine and systemd as the gateway account |
| [glodrik_gateway_environment.XDG_RUNTIME_DIR](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L17)   |  None  | str   | `/run/user/{{ glodrik_gateway_uid }}`  | `None`  |  None |
| [glodrik_gateway_environment.DBUS_SESSION_BUS_ADDRESS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L18)   |  None  | str   | `unix:path=/run/user/{{ glodrik_gateway_uid }}/bus`  | `None`  |  None |
| [glodrik_gateway_environment.DOCKER_HOST](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L19)   |  None  | str   | `<multiline value: folded_strip>`  | `None`  |  None |
| [glodrik_gateway_glodrik_engine](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L25)   |  false  | str   | `<multiline value: folded_strip>`  | `None`  |  Container engine on the Glodrik host |
| [glodrik_gateway_glodrik_user](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L30)   |  false  | str   | `{{ hostvars[glodrik_gateway_glodrik_host]['glodrik_user'] ¦ default('glodrik') }}`  | `None`  |  Glodrik account on the Glodrik host |
| [glodrik_gateway_glodrik_home](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L34)   |  false  | str   | `/home/{{ glodrik_gateway_glodrik_user }}`  | `None`  |  Home directory of the Glodrik account on the Glodrik host |
| [glodrik_gateway_register_command](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L38)   |  false  | list   | `[]`  | `None`  |  Command that registers the gateway in Glodrik |
| [glodrik_gateway_register_command.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L39)   |  None  | str   | `python3.15`  | `None`  |  None |
| [glodrik_gateway_register_command.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L40)   |  None  | str   | `-m`  | `None`  |  None |
| [glodrik_gateway_register_command.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L41)   |  None  | str   | `glodrik_api`  | `None`  |  None |
| [glodrik_gateway_register_command.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L42)   |  None  | str   | `ensure-gateway`  | `None`  |  None |
| [glodrik_gateway_register_command.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L43)   |  None  | str   | `{{ glodrik_gateway_name }}`  | `None`  |  None |
| [glodrik_gateway_register_command.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L44)   |  None  | str   | `--address`  | `None`  |  None |
| [glodrik_gateway_register_command.6](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L45)   |  None  | str   | `{{ glodrik_gateway_address }}`  | `None`  |  None |
| [glodrik_gateway_register_command.7](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L46)   |  None  | str   | `--organization`  | `None`  |  None |
| [glodrik_gateway_register_command.8](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L47)   |  None  | str   | `{{ glodrik_gateway_organization }}`  | `None`  |  None |
| [glodrik_gateway_register_command.9](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L48)   |  None  | str   | `--team`  | `None`  |  None |
| [glodrik_gateway_register_command.10](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L49)   |  None  | str   | `{{ glodrik_gateway_team }}`  | `None`  |  None |
| [glodrik_gateway_machines](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L53)   |  false  | str   | `<multiline value: literal_strip>`  | `None`  |  The Glodrik machines and this one, saved for updates of the gateway |
| [glodrik_gateway_settings_versioned](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L68)   |  false  | list   | `[]`  | `None`  |  Variables that follow the release |
| [glodrik_gateway_settings_versioned.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L69)   |  None  | str   | `glodrik_gateway_version`  | `None`  |  None |
| [glodrik_gateway_settings_versioned.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L70)   |  None  | str   | `glodrik_gateway_image`  | `None`  |  None |
| [glodrik_gateway_settings_versioned.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L71)   |  None  | str   | `glodrik_gateway_debug_image`  | `None`  |  None |
| [glodrik_gateway_settings_versioned.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L72)   |  None  | str   | `glodrik_gateway_containers`  | `None`  |  None |
| [glodrik_gateway_settings_versioned.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L73)   |  None  | str   | `glodrik_gateway_compose`  | `None`  |  None |
<details>
<summary><b>🖇️ Full Descriptions for vars in vars/main.yml</b></summary>
<br>
<b>glodrik_gateway_glodrik_hosts:</b> None
<br>
<b>glodrik_gateway_home:</b> None
<br>
<b>glodrik_gateway_environment:</b> None
<br>
<b>glodrik_gateway_environment.XDG_RUNTIME_DIR:</b> None
<br>
<b>glodrik_gateway_environment.DBUS_SESSION_BUS_ADDRESS:</b> None
<br>
<b>glodrik_gateway_environment.DOCKER_HOST:</b> None
<br>
<b>glodrik_gateway_glodrik_engine:</b> None
<br>
<b>glodrik_gateway_glodrik_user:</b> None
<br>
<b>glodrik_gateway_glodrik_home:</b> None
<br>
<b>glodrik_gateway_register_command:</b> None
<br>
<b>glodrik_gateway_register_command.0:</b> None
<br>
<b>glodrik_gateway_register_command.1:</b> None
<br>
<b>glodrik_gateway_register_command.2:</b> None
<br>
<b>glodrik_gateway_register_command.3:</b> None
<br>
<b>glodrik_gateway_register_command.4:</b> None
<br>
<b>glodrik_gateway_register_command.5:</b> None
<br>
<b>glodrik_gateway_register_command.6:</b> None
<br>
<b>glodrik_gateway_register_command.7:</b> None
<br>
<b>glodrik_gateway_register_command.8:</b> None
<br>
<b>glodrik_gateway_register_command.9:</b> None
<br>
<b>glodrik_gateway_register_command.10:</b> None
<br>
<b>glodrik_gateway_machines:</b> None
<br>
<b>glodrik_gateway_settings_versioned:</b> None
<br>
<b>glodrik_gateway_settings_versioned.0:</b> None
<br>
<b>glodrik_gateway_settings_versioned.1:</b> None
<br>
<b>glodrik_gateway_settings_versioned.2:</b> None
<br>
<b>glodrik_gateway_settings_versioned.3:</b> None
<br>
<b>glodrik_gateway_settings_versioned.4:</b> None
<br>
<br>
</details>


## Tasks

Description of all tasks and used modules.


#### File: tasks/docker_prepare.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the gateway container | ansible.builtin.include_role | False |

#### File: tasks/docker_register.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Register the gateway in Glodrik | community.docker.docker_compose_v2_exec | False |

#### File: tasks/docker_start.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Start the gateway | community.docker.docker_compose_v2 | False |

#### File: tasks/gateway.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Read Glodrik's public key for gateway access | ansible.builtin.slurp | True |
| Accept connections signed by Glodrik | ansible.builtin.copy | True |
| Configure the gateway container | ansible.builtin.include_tasks | False |
| Check whether the changes require a gateway restart | ansible.builtin.set_fact | False |
| Start the gateway | ansible.builtin.include_tasks | False |
| Record the container image of this successful installation | ansible.builtin.include_role | False |

#### File: tasks/main.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Look up the Glodrik machines' addresses | ansible.builtin.setup | True |
| Note the Glodrik machines' addresses | ansible.builtin.set_fact | False |
| Make sure the gateway runs on another machine than Glodrik | ansible.builtin.assert | False |
| Open the gateway's port | ansible.builtin.include_role | False |
| Download the gateway's container image | ansible.builtin.include_role | False |
| Configure and start the gateway | ansible.builtin.include_tasks | False |
| Save the settings for updates without the inventory | ansible.builtin.include_role | True |
| Find the Glodrik account on the Glodrik host | ansible.builtin.getent | True |
| Register the gateway in Glodrik | ansible.builtin.include_tasks | True |

#### File: tasks/podman_prepare.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the gateway container | ansible.builtin.include_role | False |

#### File: tasks/podman_register.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Register the gateway in Glodrik | containers.podman.podman_container_exec | False |

#### File: tasks/podman_start.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Start the gateway | ansible.builtin.systemd_service | False |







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
