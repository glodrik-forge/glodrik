/** One icon per kind of object, wherever a kind is shown: the navigation and search. A kind's icon
 * is chosen here only, so it can't differ between places. */
import CubeIcon from "@patternfly/react-icons/dist/esm/icons/cube-icon";
import DesktopIcon from "@patternfly/react-icons/dist/esm/icons/desktop-icon";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/outlined-folder-icon";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import LayerGroupIcon from "@patternfly/react-icons/dist/esm/icons/layer-group-icon";
import PlayIcon from "@patternfly/react-icons/dist/esm/icons/play-icon";
import ServerIcon from "@patternfly/react-icons/dist/esm/icons/server-icon";
import type { SearchKind } from "./api";

export const KIND_ICONS: Record<SearchKind, typeof CubeIcon> = {
  template: LayerGroupIcon, project: FolderIcon, inventory: ServerIcon, host: DesktopIcon, credential: KeyIcon,
  execution_environment: CubeIcon, job: PlayIcon,
};
