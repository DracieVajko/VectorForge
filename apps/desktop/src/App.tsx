import LayersPanel from "./panels/LayersPanel";
import InspectorPanel from "./inspector/InspectorPanel";
import VectorCanvas from "./canvas/VectorCanvas";
import StatusBar from "./components/StatusBar";
import TopBar from "./components/TopBar";
import Toast from "./components/Toast";
import SettingsDialog from "./settings/SettingsDialog";
import ModelCenterDialog from "./model-center/ModelCenterDialog";
import JobsDialog from "./jobs/JobsDialog";
import DatasetDialog from "./datasets/DatasetDialog";
import { useUi } from "./stores/ui";

/**
 * Workspace shell: layers (left), canvas (center), inspector (right),
 * plus modal dialogs (settings, model center, jobs, datasets).
 */
export default function App() {
  const activeDialog = useUi((s) => s.activeDialog);
  const closeDialog = useUi((s) => s.closeDialog);

  return (
    <div className="vf-animate-shell flex h-full flex-col">
      <TopBar />
      <div className="flex min-h-0 flex-1">
        <LayersPanel />
        <VectorCanvas />
        <InspectorPanel />
      </div>
      <StatusBar />
      <Toast />
      {activeDialog === "settings" && <SettingsDialog onClose={closeDialog} />}
      {activeDialog === "model-center" && <ModelCenterDialog onClose={closeDialog} />}
      {activeDialog === "jobs" && <JobsDialog onClose={closeDialog} />}
      {activeDialog === "datasets" && <DatasetDialog onClose={closeDialog} />}
    </div>
  );
}
