/**
 * What the user does with a picture: open, reconstruct, save, open again.
 *
 * Projects live in the engine. `workspace.version` grows with every change, so
 * comparing it with `savedVersion` tells whether something is unsaved.
 */
import { create } from "zustand";

import { artworkFromSvg } from "../canvas/svgImport";
import { composeScene, loadImage } from "../canvas/scene";
import { t } from "../i18n";
import { createProject, openScene, reconstructImage, saveScene } from "../services/api";
import { AppError } from "../services/errors";
import { artworkFromResult, traceOptions } from "../reconstruct";
import { setting, useSettings } from "./settings";
import { showError, showToast } from "./toast";
import { ask } from "./ui";
import { useWorkspace, type Artwork, type LayerNote, type Source } from "./workspace";

const RASTER = ["image/png", "image/jpeg", "image/webp"];
export const ACCEPT = [...RASTER, "image/svg+xml", ".svg"].join(",");
const MAX_FILE_BYTES = 30 * 1024 * 1024;

interface ProjectState {
  id: string | null;
  name: string;
  savedVersion: number;
  saving: boolean;
  reconstructing: boolean;
  /** Grows with every opened document; answers for an older one are ignored. */
  document: number;
  setName: (name: string) => void;
}

export const useProject = create<ProjectState>((set) => ({
  id: null,
  name: "",
  savedVersion: 0,
  saving: false,
  reconstructing: false,
  document: 0,
  setName: (name) => {
    set({ name });
    // A new name has to be saved too.
    useWorkspace.setState((state) => ({ version: state.version + 1 }));
  },
}));

export function isUnsaved(): boolean {
  const { artwork, version } = useWorkspace.getState();
  return artwork !== null && version !== useProject.getState().savedVersion;
}

function start(artwork: Artwork | null, source: Source | null, name: string, id: string | null): void {
  useWorkspace.getState().load(artwork, source);
  useProject.setState((state) => ({
    id,
    name,
    reconstructing: false,
    document: state.document + 1,
    savedVersion: id ? useWorkspace.getState().version : 0,
  }));
}

let running: Promise<boolean> | null = null;

async function store(): Promise<boolean> {
  const { artwork, source, version } = useWorkspace.getState();
  const { document, name, id: known } = useProject.getState();
  if (!artwork) return true;
  useProject.setState({ saving: true });
  try {
    const title = name.trim() || t("project.untitled");
    const id = known ?? (await createProject(title)).project_id;
    await saveScene(id, {
      name: title,
      svg: composeScene(artwork),
      scene: {
        width: artwork.width,
        height: artwork.height,
        layers: artwork.shapes,
        notes: artwork.notes.map((note) => ({ ...note })),
      },
      source_image: source?.image ?? null,
    });
    if (useProject.getState().document === document) {
      useProject.setState({ id, savedVersion: version });
    }
    return true;
  } catch (error) {
    showError(error);
    return false;
  } finally {
    useProject.setState({ saving: false });
  }
}

/** Save now. Saves never overlap, so a project cannot be created twice. */
export async function save(): Promise<boolean> {
  while (running) await running;
  running = store();
  try {
    return await running;
  } finally {
    running = null;
  }
}

/** Before the canvas is replaced. False: the user wants to stay. */
export async function leave(): Promise<boolean> {
  if (!isUnsaved()) return true;
  if (setting("general.autosave") && (await save())) return true;
  const answer = await ask({
    title: t("unsaved.title"),
    text: t("unsaved.text", { name: useProject.getState().name || t("project.untitled") }),
    action: t("common.save"),
    other: t("unsaved.discard"),
  });
  if (answer === "action") return save();
  return answer === "other";
}

export async function closeProject(): Promise<void> {
  if (await leave()) start(null, null, "", null);
}

export function readAsDataUrl(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new AppError("file_unreadable"));
    reader.readAsDataURL(file);
  });
}

/** The picture as a data URL, or an error the user understands. */
export async function readPicture(file: File): Promise<string> {
  if (!RASTER.includes(file.type)) throw new AppError("file_type", file.type);
  if (file.size > MAX_FILE_BYTES) throw new AppError("image_too_large", `${file.size} B`);
  return readAsDataUrl(file);
}

export async function openFile(file: File): Promise<void> {
  try {
    const name = file.name.replace(/\.[^.]+$/, "");
    if (file.type === "image/svg+xml" || /\.svg$/i.test(file.name)) {
      if (file.size > MAX_FILE_BYTES) throw new AppError("image_too_large", `${file.size} B`);
      const artwork = artworkFromSvg(await file.text(), (tag, n) =>
        t("layer.imported", { tag, number: n }),
      );
      if (await leave()) start(artwork, null, name, null);
      return;
    }
    const image = await readPicture(file);
    const { naturalWidth: width, naturalHeight: height } = await loadImage(image);
    if (!(await leave())) return;
    start(null, { image, width, height }, name, null);
    if (setting("automation.mode") === "autopilot") await reconstruct();
  } catch (error) {
    showError(error);
  }
}

export async function openSample(): Promise<void> {
  try {
    const response = await fetch("./sample.png");
    const file = new File([await response.blob()], `${t("start.sample_name")}.png`, {
      type: "image/png",
    });
    await openFile(file);
  } catch (error) {
    showError(error);
  }
}

/** Turn the opened picture into layers with the current settings. */
export async function reconstruct(): Promise<void> {
  const { source, artwork } = useWorkspace.getState();
  if (!source || useProject.getState().reconstructing) return;
  if (artwork?.shapes.some((shape) => shape.method === "drawing") || artwork?.notes.length) {
    const answer = await ask({
      title: t("replace.title"),
      text: t("replace.text"),
      action: t("replace.action"),
    });
    if (answer !== "action") return;
  }
  const { document } = useProject.getState();
  useProject.setState({ reconstructing: true });
  try {
    const result = await reconstructImage(source.image, traceOptions(useSettings.getState().values));
    if (useProject.getState().document !== document) return;
    useWorkspace.getState().setArtwork(artworkFromResult(result));
  } catch (error) {
    if (useProject.getState().document === document) showError(error);
  } finally {
    if (useProject.getState().document === document) {
      useProject.setState({ reconstructing: false });
    }
  }
}

export async function openProject(id: string): Promise<boolean> {
  try {
    if (!(await leave())) return false;
    const { scene, name, source_image: image } = await openScene(id);
    let source: Source | null = null;
    if (image) {
      const { naturalWidth: width, naturalHeight: height } = await loadImage(image);
      source = { image, width, height };
    }
    const artwork: Artwork = {
      width: scene.width,
      height: scene.height,
      shapes: scene.layers ?? [],
      notes: (scene.notes ?? []) as unknown as LayerNote[],
    };
    start(artwork, source, name, id);
    return true;
  } catch (error) {
    showError(error);
    return false;
  }
}

/** Show a finished background job on the canvas as a new, unsaved project. */
export async function openArtwork(artwork: Artwork, name: string): Promise<boolean> {
  if (!(await leave())) return false;
  start(artwork, null, name, null);
  return true;
}

/** The open project was deleted; what is on the canvas can be saved again. */
export function forgetProject(id: string): void {
  if (useProject.getState().id === id) useProject.setState({ id: null, savedVersion: 0 });
}

/** Save some time after the first change that is not saved yet. */
export function startAutosave(): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const stop = useWorkspace.subscribe(({ version }, previous) => {
    if (version === previous.version || timer || !setting("general.autosave")) return;
    timer = setTimeout(() => {
      timer = undefined;
      if (setting("general.autosave") && isUnsaved()) void save();
    }, setting("general.autosave_interval") * 1000);
  });
  return () => {
    stop();
    clearTimeout(timer);
  };
}

export async function saveNow(): Promise<void> {
  if (await save()) showToast(t("project.saved"));
}
