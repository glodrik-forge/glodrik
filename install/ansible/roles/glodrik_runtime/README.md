<!-- DOCSIBLE START -->


# 📃 Role documentation - glodrik_runtime

Brief documentation of role **glodrik_runtime**.



Prepares a host for Glodrik's containers and runs them with rootless podman and Quadlets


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
**Description**: ["Prepares a host for Glodrik's containers and runs them with rootless podman and Quadlets"]


  - **glodrik_runtime_component**
    - **Required**: True
    - **Type**: str
    - **Default**: none
    - **Description**: Glodrik component that the containers belong to
  
  
  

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
  
  
  

  - **glodrik_runtime_ports**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: TCP ports to open in firewalld
  
  
  

  - **glodrik_runtime_images**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Container images to download
  
  
  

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
    - **Description**: Container networks
  
  
  

  - **glodrik_runtime_volumes**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Persistent storage volumes
  
  
  

  - **glodrik_runtime_volumes_recreate**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Remove changed or unlisted storage volumes (deletes their data)
  
  
  

  - **glodrik_runtime_containers**
    - **Required**: False
    - **Type**: list
    - **Default**: none
    - **Description**: Containers
  
  
  

  - **glodrik_runtime_units_changed**
    - **Required**: False
    - **Type**: bool
    - **Default**: none
    - **Description**: Other user units of the component changed and need loading too
  
  
  

  - **glodrik_runtime_home**
    - **Required**: False
    - **Type**: str
    - **Default**: none
    - **Description**: Home directory of the service account
  
  
  

  - **glodrik_runtime_environment**
    - **Required**: False
    - **Type**: dict
    - **Default**: none
    - **Description**: Environment for Podman and systemd as the service account
  
  
  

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
| [glodrik_runtime_user](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L13)   |  false  | str   | `glodrik`  | `None`  |  Dedicated Linux account that runs the containers |
| [glodrik_runtime_uid](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L18)   |  false  | int   | `1000`  | `None`  |  User ID of the service account |
| [glodrik_runtime_ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L26)   |  false  | list   | `[]`  | `None`  |  TCP ports to open in firewalld |
| [glodrik_runtime_images](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L30)   |  false  | list   | `[]`  | `None`  |  Container images to download |
| [glodrik_runtime_pull](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L34)   |  false  | bool   | `True`  | `None`  |  Download container images (false uses images already on the host) |
| [glodrik_runtime_image_auth_file](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L39)   |  false  | str   | ``  | `None`  |  Registry credentials file for image downloads |
| [glodrik_runtime_networks](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L44)   |  false  | list   | `[]`  | `None`  |  Container networks |
| [glodrik_runtime_volumes](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L49)   |  false  | list   | `[]`  | `None`  |  Persistent storage volumes |
| [glodrik_runtime_volumes_recreate](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L53)   |  false  | bool   | `False`  | `None`  |  Remove changed or unlisted storage volumes (deletes their data) |
| [glodrik_runtime_containers](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L61)   |  false  | list   | `[]`  | `None`  |  Containers |
| [glodrik_runtime_units_changed](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/defaults/main.yml#L65)   |  false  | bool   | `False`  | `None`  |  Other user units of the component changed and need loading too |
<details>
<summary><b>🖇️ Full descriptions for vars in defaults/main.yml</b></summary>
<br>
<b>glodrik_runtime_component:</b> Such as glodrik or glodrik-gateway. Its settings are in ~/.config/<component>.
<br>
<b>glodrik_runtime_user:</b> None
<br>
<b>glodrik_runtime_uid:</b> The containers' tasks run with this account's runtime directory.
<br>
<b>glodrik_runtime_ports:</b> Each entry needs port. With sources, only these addresses (IPv4 or IPv6, with or without a prefix length) may<br>
connect; without, everyone may.<br>
<br>
<b>glodrik_runtime_images:</b> None
<br>
<b>glodrik_runtime_pull:</b> None
<br>
<b>glodrik_runtime_image_auth_file:</b> Leave empty to use Podman’s default registry credentials.
<br>
<b>glodrik_runtime_networks:</b> Each entry needs a name. Optional keys are internal, driver, subnet, gateway, ip_range, dns and routes.
<br>
<b>glodrik_runtime_volumes:</b> Each entry needs a name. Optional settings include driver, type, device, options and labels.
<br>
<b>glodrik_runtime_volumes_recreate:</b> None
<br>
<b>glodrik_runtime_containers:</b> Each entry needs name, description and container.<br>
Use Quadlet settings in container and the optional unit and service sections.<br>
<br>
<b>glodrik_runtime_units_changed:</b> None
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
| [glodrik_runtime_environment](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L12)   |  false  | dict   | `{}`  | `None`  |  Environment for Podman and systemd as the service account |
| [glodrik_runtime_environment.XDG_RUNTIME_DIR](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L13)   |  None  | str   | `/run/user/{{ glodrik_runtime_uid }}`  | `None`  |  None |
| [glodrik_runtime_environment.DBUS_SESSION_BUS_ADDRESS](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L14)   |  None  | str   | `unix:path=/run/user/{{ glodrik_runtime_uid }}/bus`  | `None`  |  None |
| [glodrik_runtime_config_dir](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L18)   |  false  | str   | `{{ glodrik_runtime_home }}/.config/{{ glodrik_runtime_component }}`  | `None`  |  Directory for the component's settings |
| [glodrik_runtime_quadlet_dir](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L22)   |  false  | str   | `{{ glodrik_runtime_home }}/.config/containers/systemd`  | `None`  |  Directory for the container, network and storage definitions |
| [glodrik_runtime_marker](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L26)   |  false  | str   | `X-Glodrik-Component={{ glodrik_runtime_component }}`  | `None`  |  Line that marks the component's definitions |
| [glodrik_runtime_lowest_port](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L30)   |  false  | str   | `{{ glodrik_runtime_ports ¦ map(attribute='port') ¦ map('int') ¦ min ¦ default(1024) }}`  | `None`  |  Lowest port to open |
| [glodrik_runtime_public_ports](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L34)   |  false  | str   | `{{ glodrik_runtime_ports ¦ rejectattr('sources', 'defined') ¦ map(attribute='port') }}`  | `None`  |  Ports open to everyone |
| [glodrik_runtime_port_sources](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L38)   |  false  | str   | `{{ glodrik_runtime_ports ¦ subelements('sources', skip_missing=true) }}`  | `None`  |  Ports with the addresses that may connect to them |
| [glodrik_runtime_images_state](https://github.com/glodrik-forge/glodrik/blob/main/install/ansible/roles/glodrik_runtime/vars/main.yml#L42)   |  false  | str   | `{{ glodrik_runtime_config_dir }}/images`  | `None`  |  File with the image IDs of the last successful run |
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
<b>glodrik_runtime_config_dir:</b> None
<br>
<b>glodrik_runtime_quadlet_dir:</b> None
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
<br>
</details>


## Tasks

Description of all tasks and used modules.


#### File: tasks/containers.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the containers | ansible.builtin.include_tasks | False |

#### File: tasks/images.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Download the container images | ansible.builtin.include_tasks | False |

#### File: tasks/images_record.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Record the container images of this successful run | ansible.builtin.include_tasks | False |

#### File: tasks/main.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Install Podman | ansible.builtin.package | False |
| Create the service account {{ glodrik_runtime_user }} | ansible.builtin.user | False |
| Keep the services running after sign-out | ansible.builtin.command | False |
| Configure Podman for interactive sign-ins | ansible.builtin.template | False |
| Create the directories for settings and container definitions | ansible.builtin.include_tasks | False |

#### File: tasks/networks.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Configure the container networks | ansible.builtin.include_tasks | False |

#### File: tasks/podman_containers.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Find the containers configured before | ansible.builtin.find | False |
| Configure the containers | ansible.builtin.template | False |
| Look for containers that are no longer configured | ansible.builtin.set_fact | False |
| Stop the containers no longer configured | ansible.builtin.systemd_service | False |
| Remove the containers no longer configured | ansible.builtin.file | False |
| Load the changed container definitions | ansible.builtin.systemd_service | True |
| Note whether the containers need a restart for their new settings | ansible.builtin.set_fact | False |

#### File: tasks/podman_directories.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Create the directories for settings and container definitions | ansible.builtin.file | False |

#### File: tasks/podman_images.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Download the container images | containers.podman.podman_image | True |
| Check which container images are available | containers.podman.podman_image_info | False |
| Verify all required container images are available | ansible.builtin.assert | False |
| Read the image versions of the last successful run | ansible.builtin.slurp | False |
| Check whether the container images have changed | ansible.builtin.set_fact | False |

#### File: tasks/podman_images_record.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
| Record the container images of this successful run | ansible.builtin.copy | False |

#### File: tasks/podman_quadlet_objects.yml

| Name | Module | Has Conditions |
| ---- | ------ | --------- |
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
| Allow unprivileged services to listen on port {{ glodrik_runtime_lowest_port }} | ansible.posix.sysctl | True |
| Allow connections from everywhere through firewalld | ansible.posix.firewalld | True |
| Allow connections from the listed addresses through firewalld | ansible.posix.firewalld | True |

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

2.17

#### Platforms

- **EL**:
  - 10

<!-- DOCSIBLE END -->
