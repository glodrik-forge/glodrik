<!-- DOCSIBLE START -->


# 📃 Role documentation - glodrik_gateway

Brief documentation of role **glodrik_gateway**.



Installs or updates a Glodrik gateway with rootless podman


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
**Description**: ['Installs or updates a Glodrik gateway with rootless podman']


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
    - **Description**: Glodrik host (inventory name) whose jobs may use the gateway
  
  
  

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
  
  
  

  - **glodrik_gateway_containers**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Container settings for the gateway
  
  
  

  - **glodrik_gateway_home**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Home directory of the gateway account
  
  
  

  - **glodrik_gateway_environment**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Environment for Podman and systemd as the gateway account
  
  
  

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
| [glodrik_gateway_user](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L8)   |  false  | str   | `glodrik`  | `None`  |  Dedicated Linux account for running the gateway |
| [glodrik_gateway_uid](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L13)   |  true  | str   | `{{ undef(hint='Set glodrik_gateway_uid to the user ID of glodrik_gateway_user.') }}`  | `None`  |  User ID of the gateway account |
| [glodrik_gateway_glodrik_host](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L17)   |  false  | str   | `{{ groups['glodrik'][0] }}`  | `None`  |  Glodrik host (inventory name) whose jobs may use the gateway |
| [glodrik_gateway_allow_from](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L22)   |  false  | list   | `[]`  | `None`  |  Addresses allowed to connect to the gateway on port 2222 |
| [glodrik_gateway_register](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L27)   |  false  | bool   | `True`  | `None`  |  Register the gateway in Glodrik |
| [glodrik_gateway_name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L31)   |  false  | str   | `{{ inventory_hostname }}`  | `None`  |  The gateway's name in Glodrik |
| [glodrik_gateway_address](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L35)   |  false  | str   | `{{ ansible_facts['default_ipv4']['address'] }}`  | `None`  |  Address Glodrik's workers reach the gateway at |
| [glodrik_gateway_organization](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L39)   |  false  | str   | `Default`  | `None`  |  Organization that owns the gateway in Glodrik |
| [glodrik_gateway_team](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L44)   |  false  | str   | ``  | `None`  |  Team of the organization that owns the gateway in Glodrik |
| [glodrik_gateway_pull](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L48)   |  false  | bool   | `True`  | `None`  |  Download the container image (false uses the image already on the host) |
| [glodrik_gateway_image_auth_file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L53)   |  false  | str   | ``  | `None`  |  Registry credentials file for the image download |
| [glodrik_gateway_image_ghcr_registry](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L57)   |  false  | str   | `ghcr.io/glodrik-forge`  | `None`  |  Registry and repository prefix for the gateway image |
| [glodrik_gateway_version](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L62)   |  false  | str   | `{{ lookup('ansible.builtin.file', playbook_dir ~ '/VERSION') }}`  | `None`  |  Version of the gateway image |
| [glodrik_gateway_image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L66)   |  false  | str   | `{{ glodrik_gateway_image_ghcr_registry }}/glodrik-gateway:{{ glodrik_gateway_version }}`  | `None`  |  Gateway image |
| [glodrik_gateway_containers](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L74)   |  false  | list   | `[]`  | `None`  |  Container settings for the gateway |
| [glodrik_gateway_containers.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L75)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_gateway_containers.0.name](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L75)   |  None  | str   | `glodrik-gateway`  | `None`  |  None |
| [glodrik_gateway_containers.0.description](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L76)   |  None  | str   | `Glodrik's gateway`  | `None`  |  None |
| [glodrik_gateway_containers.0.container](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L77)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_gateway_containers.0.container.Image](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L78)   |  None  | str   | `{{ glodrik_gateway_image }}`  | `None`  |  None |
| [glodrik_gateway_containers.0.container.Network](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L79)   |  None  | str   | `host`  | `None`  |  None |
| [glodrik_gateway_containers.0.container.UserNS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L80)   |  None  | str   | `keep-id:uid=65532,gid=65532`  | `None`  |  None |
| [glodrik_gateway_containers.0.container.Volume](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L81)   |  None  | str   | `%h/.config/glodrik-gateway:/etc/glodrik-gateway:Z`  | `None`  |  None |
| [glodrik_gateway_containers.0.service](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L82)   |  None  | dict   | `{}`  | `None`  |  None |
| [glodrik_gateway_containers.0.service.TimeoutStartSec](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/defaults/main.yml#L84)   |  None  | int   | `900`  | `None`  |  None |
<details>
<summary><b>🖇️ Full descriptions for vars in defaults/main.yml</b></summary>
<br>
<b>glodrik_gateway_user:</b> None
<br>
<b>glodrik_gateway_uid:</b> The playbook passes the ID of the account that glodrik_runtime set up.
<br>
<b>glodrik_gateway_glodrik_host:</b> None
<br>
<b>glodrik_gateway_allow_from:</b> IPv4 or IPv6, with or without a prefix length. Leave empty to allow only the Glodrik host's IPv4 address.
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
<b>glodrik_gateway_image_auth_file:</b> Leave empty to use Podman’s default registry credentials.
<br>
<b>glodrik_gateway_image_ghcr_registry:</b> None
<br>
<b>glodrik_gateway_version:</b> From the installer's VERSION file, the release's version in its tarball and latest in the repository.
<br>
<b>glodrik_gateway_image:</b> None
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
<b>glodrik_gateway_containers.0.service.TimeoutStartSec:</b> None
<br>
<br>
</details>


### Vars

Available variables are listed below, along with default values.

**Variables in vars/*.yml can not be overriden on host and group base!**



#### File: vars/main.yml

| Variable     | Required     | Type       | Default        | Choices    | Comments       |
|--------------|--------------|-------------|-------------|-------------|-------------|
| [glodrik_gateway_home](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L8)   |  false  | str   | `/home/{{ glodrik_gateway_user }}`  | `None`  |  Home directory of the gateway account |
| [glodrik_gateway_environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L12)   |  false  | dict   | `{}`  | `None`  |  Environment for Podman and systemd as the gateway account |
| [glodrik_gateway_environment.XDG_RUNTIME_DIR](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L13)   |  None  | str   | `/run/user/{{ glodrik_gateway_uid }}`  | `None`  |  None |
| [glodrik_gateway_environment.DBUS_SESSION_BUS_ADDRESS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L14)   |  None  | str   | `unix:path=/run/user/{{ glodrik_gateway_uid }}/bus`  | `None`  |  None |
| [glodrik_gateway_glodrik_user](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L18)   |  false  | str   | `{{ hostvars[glodrik_gateway_glodrik_host]['glodrik_user'] ¦ default('glodrik') }}`  | `None`  |  Glodrik account on the Glodrik host |
| [glodrik_gateway_glodrik_home](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L22)   |  false  | str   | `/home/{{ glodrik_gateway_glodrik_user }}`  | `None`  |  Home directory of the Glodrik account on the Glodrik host |
| [glodrik_gateway_register_command](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L26)   |  false  | list   | `[]`  | `None`  |  Command that registers the gateway in Glodrik |
| [glodrik_gateway_register_command.0](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L27)   |  None  | str   | `python3.15`  | `None`  |  None |
| [glodrik_gateway_register_command.1](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L28)   |  None  | str   | `-m`  | `None`  |  None |
| [glodrik_gateway_register_command.2](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L29)   |  None  | str   | `glodrik_api`  | `None`  |  None |
| [glodrik_gateway_register_command.3](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L30)   |  None  | str   | `ensure-gateway`  | `None`  |  None |
| [glodrik_gateway_register_command.4](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L31)   |  None  | str   | `{{ glodrik_gateway_name }}`  | `None`  |  None |
| [glodrik_gateway_register_command.5](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L32)   |  None  | str   | `--address`  | `None`  |  None |
| [glodrik_gateway_register_command.6](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L33)   |  None  | str   | `{{ glodrik_gateway_address }}`  | `None`  |  None |
| [glodrik_gateway_register_command.7](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L34)   |  None  | str   | `--organization`  | `None`  |  None |
| [glodrik_gateway_register_command.8](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L35)   |  None  | str   | `{{ glodrik_gateway_organization }}`  | `None`  |  None |
| [glodrik_gateway_register_command.9](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L36)   |  None  | str   | `--team`  | `None`  |  None |
| [glodrik_gateway_register_command.10](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_gateway/vars/main.yml#L37)   |  None  | str   | `{{ glodrik_gateway_team }}`  | `None`  |  None |
<details>
<summary><b>🖇️ Full Descriptions for vars in vars/main.yml</b></summary>
<br>
<b>glodrik_gateway_home:</b> None
<br>
<b>glodrik_gateway_environment:</b> None
<br>
<b>glodrik_gateway_environment.XDG_RUNTIME_DIR:</b> None
<br>
<b>glodrik_gateway_environment.DBUS_SESSION_BUS_ADDRESS:</b> None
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
<br>
</details>


## Tasks

Description of all tasks and used modules.


#### File: tasks/gateway.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Read Glodrik's public key for gateway access | ansible.builtin.slurp | False |
| Accept connections signed by Glodrik | ansible.builtin.copy | False |
| Configure the gateway container | ansible.builtin.include_role | False |
| Check whether the changes require a gateway restart | ansible.builtin.set_fact | False |
| Start the gateway | ansible.builtin.systemd_service | False |
| Record the container image of this successful installation | ansible.builtin.include_role | False |

#### File: tasks/main.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Look up the Glodrik host's address | ansible.builtin.setup | True |
| Note the Glodrik host's address | ansible.builtin.set_fact | False |
| Make sure the gateway runs on another machine than Glodrik | ansible.builtin.assert | False |
| Open the gateway's port | ansible.builtin.include_role | False |
| Download the gateway's container image | ansible.builtin.include_role | False |
| Configure and start the gateway | ansible.builtin.include_tasks | False |
| Find the Glodrik account on the Glodrik host | ansible.builtin.getent | True |
| Register the gateway in Glodrik | containers.podman.podman_container_exec | True |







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
