import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";

import BatchDialog from "./batch/BatchDialog";
import VectorCanvas from "./canvas/VectorCanvas";
import { Button, IconButton } from "./components/controls";
import QuestionDialog from "./components/QuestionDialog";
import Toast from "./components/Toast";
import TopBar from "./components/TopBar";
import ComputerDialog from "./computer/ComputerDialog";
import DatasetDialog from "./datasets/DatasetDialog";
import ExportDialog from "./export/ExportDialog";
import { useT } from "./i18n";
import LayersPanel from "./panels/LayersPanel";
import ReconstructPanel from "./panels/ReconstructPanel";
import ProjectsDialog from "./projects/ProjectList";
import { checkEngine } from "./services/api";
import { closeApp, onCloseRequested, reportUnsaved, restartEngine } from "./services/desktop";
import SettingsDialog from "./settings/SettingsDialog";
import { handleKey } from "./shortcuts";
import StartScreen from "./start/StartScreen";
import { ACCEPT, isUnsaved, leave, openFile, startAutosave, useProject } from "./stores/project";
import { useSettings } from "./stores/settings";
import { showError } from "./stores/toast";
import { useUi } from "./stores/ui";
import { useWorkspace } from "./stores/workspace";
import { Tools, ZoomBar } from "./toolbar/Toolbar";
import { dailyCheck } from "./updates";

const FAST_POLL_MS = 700;
const SLOW_POLL_MS = 10_000;

/** Ask after the engine: often while it starts, rarely once it runs. */
function useEngine() {
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let active = true;
    async function poll() {
      const status = await checkEngine().catch(() => "failed" as const);
      if (!active) return;
      const before = useUi.getState().engine;
      useUi.getState().setEngine(status);
      if (status === "ready" && before !== "ready") {
        await useSettings.getState().sync().catch(showError);
        void dailyCheck();
      }
      if (active) timer = setTimeout(poll, status === "ready" ? SLOW_POLL_MS : FAST_POLL_MS);
    }
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, []);
}

/** Tell the shell about unsaved work, and answer when it asks before closing. */
function useClosing() {
  useEffect(() => {
    let last: boolean | null = null;
    const report = () => {
      const unsaved = isUnsaved();
      if (unsaved !== last) reportUnsaved(unsaved);
      last = unsaved;
    };
    const stops = [
      useWorkspace.subscribe(report),
      useProject.subscribe(report),
      onCloseRequested(() => void leave().then((done) => done && closeApp())),
      startAutosave(),
    ];
    return () => stops.forEach((stop) => stop());
  }, []);
}

export default function App() {
  const { t } = useT();
  const { dialog, close, engine } = useUi();
  const picker = useRef<HTMLInputElement>(null);
  const [tab, setTab] = useState<"reconstruct" | "layers">("reconstruct");
  const [panel, setPanel] = useState(false);
  const [dropping, setDropping] = useState(false);
  const empty = useWorkspace((state) => state.artwork === null && state.source === null);
  const hasSource = useWorkspace((state) => state.source !== null);
  const hasArtwork = useWorkspace((state) => state.artwork !== null);
  const documentId = useProject((state) => state.document);

  useEngine();
  useClosing();
  const pick = useCallback(() => picker.current?.click(), []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => handleKey(event, pick);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pick]);

  // A picture starts with the reconstruction, a drawing with its layers.
  useEffect(() => {
    setTab(hasSource && !useWorkspace.getState().artwork ? "reconstruct" : "layers");
    setPanel(hasSource && !useWorkspace.getState().artwork);
  }, [documentId, hasSource]);
  useEffect(() => {
    if (hasArtwork) {
      setTab("layers");
      setPanel(false);
    }
  }, [hasArtwork]);

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDropping(false);
    const file = event.dataTransfer.files[0];
    if (file && !dialog) void openFile(file);
  }

  return (
    <div
      className="app"
      onDragOver={(event) => {
        event.preventDefault();
        if (!dialog && event.dataTransfer.types.includes("Files")) setDropping(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDropping(false);
      }}
      onDrop={onDrop}
    >
      <TopBar onOpen={pick} />
      <input
        ref={picker}
        type="file"
        hidden
        accept={ACCEPT}
        data-testid="open-file"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void openFile(file);
        }}
      />
      {engine !== "ready" && (
        <div className={`banner banner-${engine}`} role="status">
          {engine === "starting" && <span className="spinner" aria-hidden="true" />}
          <p>{t(engine === "starting" ? "engine.starting" : "engine.failed")}</p>
          {engine === "failed" && (
            <Button
              onClick={() => {
                useUi.getState().setEngine("starting");
                restartEngine().catch(showError);
              }}
            >
              {t("engine.restart")}
            </Button>
          )}
        </div>
      )}
      {empty ? (
        <StartScreen onOpen={pick} />
      ) : (
        <main className="work" data-panel={panel || undefined}>
          <h1 className="sr-only">{t("canvas.label")}</h1>
          <Tools />
          <div className="stage">
            <VectorCanvas />
            <ZoomBar />
          </div>
          <IconButton
            className="panel-toggle"
            icon="panel"
            label={t(panel ? "panel.hide" : "panel.show")}
            aria-expanded={panel}
            onClick={() => setPanel(!panel)}
          />
          <aside className="panel" aria-label={t("panel.title")}>
            <div className="segmented tabs" role="group" aria-label={t("panel.title")}>
              {(["reconstruct", "layers"] as const).map((id) => (
                <button key={id} type="button" aria-pressed={tab === id} onClick={() => setTab(id)}>
                  {t(`panel.${id}`)}
                </button>
              ))}
            </div>
            <div className="panel-body" key={tab} tabIndex={-1}>
              {tab === "reconstruct" ? <ReconstructPanel /> : <LayersPanel />}
            </div>
          </aside>
        </main>
      )}
      {dropping && <div className="drop">{t("start.drop_here")}</div>}
      {dialog === "settings" && <SettingsDialog onClose={close} />}
      {dialog === "projects" && <ProjectsDialog onClose={close} />}
      {dialog === "export" && <ExportDialog onClose={close} />}
      {dialog === "batch" && <BatchDialog onClose={close} />}
      {dialog === "datasets" && <DatasetDialog onClose={close} />}
      {dialog === "computer" && <ComputerDialog onClose={close} />}
      <QuestionDialog />
      <Toast />
    </div>
  );
}
