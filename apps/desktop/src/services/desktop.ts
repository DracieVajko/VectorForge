/**
 * Commands of the desktop shell (`src-tauri/src/lib.rs`).
 *
 * In a plain browser (development) files are downloaded the usual way and the
 * commands that need the operating system do nothing.
 */
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

import { AppError } from "./errors";

export interface UpdateInfo {
  current: string;
  latest: string;
  newer: boolean;
  installable: boolean;
}

export type Place = "releases" | "help" | "ocr" | "data";

export function isDesktopShell(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

/** Shell commands fail with `{ code, detail }` or with plain text. */
async function call<T>(command: string, args?: Record<string, unknown>): Promise<T> {
  try {
    return await invoke<T>(command, args);
  } catch (error) {
    if (error && typeof error === "object" && "code" in error) {
      const { code, detail } = error as { code: string; detail?: string };
      throw new AppError(code, detail ?? "");
    }
    throw new AppError("unknown", String(error));
  }
}

function quietly(command: string, args?: Record<string, unknown>): void {
  if (isDesktopShell()) void invoke(command, args).catch(() => undefined);
}

export function setWindowTheme(theme: string): void {
  quietly("set_window_theme", { theme });
}

export function reportUnsaved(unsaved: boolean): void {
  quietly("set_unsaved", { unsaved });
}

export function closeApp(): void {
  quietly("close_app");
}

export function restartEngine(): Promise<void> {
  return isDesktopShell() ? call("restart_sidecar") : Promise.resolve();
}

export function onCloseRequested(handler: () => void): () => void {
  if (!isDesktopShell()) return () => undefined;
  const stop = listen("close-requested", handler);
  return () => void stop.then((unlisten) => unlisten());
}

export function checkUpdate(): Promise<UpdateInfo> {
  return isDesktopShell() ? call("check_update") : Promise.reject(new AppError("desktop_only"));
}

export function installUpdate(): Promise<void> {
  return call("install_update");
}

export function openPlace(place: Place): Promise<void> {
  if (isDesktopShell()) return call("open_place", { place });
  return Promise.reject(new AppError("desktop_only"));
}

export function showSavedFile(): Promise<void> {
  return call("show_saved_file");
}

function toBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(new AppError("file_unreadable"));
    reader.readAsDataURL(blob);
  });
}

export interface SaveRequest {
  blob: Blob;
  name: string;
  extension: string;
  /** Title of the system's save dialog. */
  title: string;
  /** false: straight into the Downloads folder. */
  ask: boolean;
}

/** Returns where the file is, or null when the user cancelled. */
export async function saveFile({ blob, name, extension, title, ask }: SaveRequest) {
  if (isDesktopShell()) {
    const data = await toBase64(blob);
    return call<string | null>("save_file", { name, extension, data, title, ask });
  }
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${name}.${extension}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return link.download;
}
