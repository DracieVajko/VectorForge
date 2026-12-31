/**
 * Client for the local Python sidecar.
 *
 * In the desktop app the Tauri shell starts the sidecar and hands the UI its
 * port and per-session token through the `sidecar_info` command. In a plain
 * browser (Vite dev) the `VITE_SIDECAR_*` variables below are used instead.
 * See docs/14 and docs/15.
 *
 * Types are generated from the backend OpenAPI schema, never maintained by
 * hand:
 *   backend/.venv/Scripts/python scripts/tools/export_openapi.py
 *   npx openapi-typescript openapi.json -o src/services/api-types.ts
 */
import { invoke } from "@tauri-apps/api/core";

import type { components } from "./api-types";
import { isDesktopShell } from "./desktop";
import { AppError } from "./errors";

type Schemas = components["schemas"];

export type HardwareProfile = Schemas["HardwareResponse"];
export type ModelEntry = Schemas["ModelEntryOut"];
export type ModelsResponse = Schemas["ModelsResponse"];
export type ProjectSummary = Schemas["ProjectSummaryOut"];
export type Capabilities = Schemas["CapabilitiesResponse"];
export type SceneResponse = Schemas["SceneResponse"];
export type TraceOptions = Partial<Omit<Schemas["ReconstructRequest"], "image">>;
export type ReconstructResponse = Schemas["ReconstructResponse"];
export type Job = Schemas["JobOut"];
export type JobSummary = Schemas["JobSummaryOut"];
export type DatasetSummary = Schemas["DatasetSummaryOut"];
export type Dataset = Schemas["DatasetOut"];
export type DatasetSample = Schemas["DatasetSampleOut"];
export type TrainingBundle = Schemas["TrainingResponse"];

export interface JobEvent {
  seq: number;
  ts: string;
  type: string;
  node_id?: string;
  status?: string;
  error?: string | null;
  attempt?: number;
  [key: string]: unknown;
}

export type EngineStatus = "starting" | "ready" | "failed";

type SidecarInfo = { status: EngineStatus; port: number; token: string | null };
type Runtime = { baseUrl: string; token?: string };

const DEV_RUNTIME: Runtime = {
  baseUrl: import.meta.env.VITE_SIDECAR_URL ?? "http://127.0.0.1:8765",
  token: import.meta.env.VITE_SIDECAR_TOKEN,
};

let runtime: Runtime | null = null;

/** Ask the shell where the engine is, then ask the engine itself. */
export async function checkEngine(): Promise<EngineStatus> {
  if (isDesktopShell()) {
    const info = await invoke<SidecarInfo>("sidecar_info");
    if (info.status !== "ready" || !info.token) {
      runtime = null;
      return info.status === "ready" ? "starting" : info.status;
    }
    runtime = { baseUrl: `http://127.0.0.1:${info.port}`, token: info.token };
  } else {
    runtime = DEV_RUNTIME;
  }
  try {
    const response = await fetch(`${runtime.baseUrl}/health`);
    return response.ok ? "ready" : "failed";
  } catch {
    return "failed";
  }
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  if (!runtime && (await checkEngine()) !== "ready") throw new AppError("engine_offline");
  const { baseUrl, token } = runtime ?? DEV_RUNTIME;
  let response: Response;
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...init,
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        "Content-Type": "application/json",
      },
    });
  } catch (error) {
    throw new AppError("engine_offline", String(error));
  }
  if (response.ok) return response;
  const text = await response.text().catch(() => "");
  let code = "unknown";
  let detail = text;
  try {
    const body = JSON.parse(text) as { code?: unknown; detail?: unknown };
    if (typeof body.code === "string") code = body.code;
    else if (response.status === 422) code = "invalid";
    detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
  } catch {
    // Not JSON: keep the plain text as the detail.
  }
  throw new AppError(code, `${response.status} ${path}: ${detail}`);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await send(path, init);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
}

export function loadSettings(): Promise<Required<Schemas["StoredSettings"]>> {
  return request("/api/v1/settings");
}

export function saveSettings(settings: Schemas["StoredSettings"]): Promise<unknown> {
  return request("/api/v1/settings", { method: "PUT", body: JSON.stringify(settings) });
}

export function fetchCapabilities(): Promise<Capabilities> {
  return request("/api/v1/capabilities");
}

/** Convert the canvas to a finished file. */
export async function exportArtwork(body: Schemas["ExportRequest"]): Promise<Blob> {
  return (await send("/api/v1/export", { method: "POST", body: JSON.stringify(body) })).blob();
}

export async function createManual(body: Schemas["ArtworkManualRequest"]): Promise<Blob> {
  return (await send("/api/v1/manual", { method: "POST", body: JSON.stringify(body) })).blob();
}

export function createProject(name: string): Promise<{ project_id: string }> {
  return post("/api/v1/projects", { name });
}

export function saveScene(
  projectId: string,
  body: Schemas["SaveSceneRequest"],
): Promise<SceneResponse> {
  return request(`/api/v1/projects/${encodeURIComponent(projectId)}/scene`, {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export function openScene(projectId: string): Promise<SceneResponse> {
  return request(`/api/v1/projects/${encodeURIComponent(projectId)}/scene`);
}

export function deleteProject(projectId: string): Promise<void> {
  return request(`/api/v1/projects/${encodeURIComponent(projectId)}`, { method: "DELETE" });
}

export function createImageJob(image: string, name: string, options: TraceOptions): Promise<Job> {
  return post("/api/v1/jobs/image", { image, name, options });
}

export function fetchHardware(): Promise<HardwareProfile> {
  return request<HardwareProfile>("/api/v1/hardware");
}

export function fetchModels(): Promise<ModelsResponse> {
  return request<ModelsResponse>("/api/v1/models");
}

export function fetchProjects(): Promise<{ projects: ProjectSummary[] }> {
  return request<{ projects: ProjectSummary[] }>("/api/v1/projects");
}

export interface InstalledModelRecord {
  id: string;
  path: string;
  sha256: string;
  size_bytes: number;
  installed_at: string;
}

export function installModel(modelId: string): Promise<InstalledModelRecord> {
  return request(`/api/v1/models/${encodeURIComponent(modelId)}/install`, {
    method: "POST",
  });
}

export function removeModel(modelId: string): Promise<void> {
  return request(`/api/v1/models/${encodeURIComponent(modelId)}`, {
    method: "DELETE",
  });
}

/** Send an image as a data URL and get the reconstructed SVG back. */
export function reconstructImage(
  imageDataUrl: string,
  options: TraceOptions = {},
): Promise<ReconstructResponse> {
  return request<ReconstructResponse>("/api/v1/reconstruct", {
    method: "POST",
    body: JSON.stringify({ image: imageDataUrl, ...options }),
  });
}

export function fetchJobs(): Promise<{ jobs: JobSummary[]; warnings: string[] }> {
  return request("/api/v1/jobs");
}

export function fetchJob(jobId: string): Promise<Job> {
  return request(`/api/v1/jobs/${encodeURIComponent(jobId)}`);
}

export function cancelJob(jobId: string): Promise<Job> {
  return request(`/api/v1/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST" });
}

export function approveJob(jobId: string, approve: boolean): Promise<Job> {
  return request(`/api/v1/jobs/${encodeURIComponent(jobId)}/approve`, {
    method: "POST",
    body: JSON.stringify({ approve }),
  });
}

export function resumeJob(jobId: string): Promise<Job> {
  return request(`/api/v1/jobs/${encodeURIComponent(jobId)}/resume`, { method: "POST" });
}

export function deleteJob(jobId: string): Promise<void> {
  return request(`/api/v1/jobs/${encodeURIComponent(jobId)}`, { method: "DELETE" });
}

export function fetchJobEvents(
  jobId: string,
  after = 0,
): Promise<{ events: JobEvent[]; next_after: number }> {
  return request(
    `/api/v1/jobs/${encodeURIComponent(jobId)}/events?after=${after}&limit=200`,
  );
}

export function fetchDatasets(): Promise<{ datasets: DatasetSummary[]; warnings: string[] }> {
  return request("/api/v1/datasets");
}

export function createDataset(name: string, description = ""): Promise<Dataset> {
  return request("/api/v1/datasets", {
    method: "POST",
    body: JSON.stringify({ name, description }),
  });
}

export function fetchDataset(datasetId: string): Promise<Dataset> {
  return request(`/api/v1/datasets/${encodeURIComponent(datasetId)}`);
}

export function addDatasetSample(
  datasetId: string,
  image: string,
  svg: string,
  prompt: string,
): Promise<DatasetSample> {
  return request(`/api/v1/datasets/${encodeURIComponent(datasetId)}/samples`, {
    method: "POST",
    body: JSON.stringify({ image, svg, prompt }),
  });
}

export function deleteDatasetSample(datasetId: string, sampleId: string): Promise<void> {
  return request(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/samples/${encodeURIComponent(sampleId)}`,
    { method: "DELETE" },
  );
}

export function exportDataset(
  datasetId: string,
): Promise<{ dataset_id: string; path: string; samples: number; rows: unknown[] }> {
  return request(`/api/v1/datasets/${encodeURIComponent(datasetId)}/export`, {
    method: "POST",
  });
}

export function generateTraining(
  datasetId: string,
  options: Partial<Schemas["TrainingRequest"]> = {},
): Promise<TrainingBundle> {
  return request(`/api/v1/datasets/${encodeURIComponent(datasetId)}/training`, {
    method: "POST",
    body: JSON.stringify(options),
  });
}

export function deleteDataset(datasetId: string): Promise<void> {
  return request(`/api/v1/datasets/${encodeURIComponent(datasetId)}`, {
    method: "DELETE",
  });
}

export type { ReconstructResponse as Reconstruction };
export type ColorLayer = NonNullable<ReconstructResponse["layers"]>[number];

export interface TempSize {
  files: number;
  bytes: number;
  skipped?: number;
  busy?: boolean;
}

/** Size of the app's own temporary files; `busy` while a task runs. */
export function fetchTempSize(): Promise<TempSize> {
  return request("/api/v1/temp");
}

/** Remove the app's own temporary files; returns what was freed. */
export function cleanTemp(): Promise<TempSize> {
  return post("/api/v1/temp/clean");
}
