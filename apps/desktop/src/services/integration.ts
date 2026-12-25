/**
 * Desktop shell integration: system search entries and start-at-login.
 *
 * These commands live in the Tauri shell (`src-tauri/src/integration.rs`).
 * A plain browser (Vite dev) has no OS integration, so `fetchIntegrationStatus`
 * returns `null` and the Settings panel explains that it is desktop-only.
 */
import { invoke } from "@tauri-apps/api/core";

export interface IntegrationStatus {
  platform: string;
  executable: string;
  searchRegistered: boolean;
  searchEntry: string | null;
  searchSupported: boolean;
  searchManaged: boolean;
  searchNote: string | null;
  startupEnabled: boolean;
  startupEntry: string | null;
  startupSupported: boolean;
}

export function isDesktopShell(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

export async function fetchIntegrationStatus(): Promise<IntegrationStatus | null> {
  if (!isDesktopShell()) return null;
  return invoke<IntegrationStatus>("integration_status");
}

export async function setSearchRegistration(enabled: boolean): Promise<IntegrationStatus> {
  return invoke<IntegrationStatus>("set_search_registration", { enabled });
}

export async function setStartAtLogin(enabled: boolean): Promise<IntegrationStatus> {
  return invoke<IntegrationStatus>("set_start_at_login", { enabled });
}
