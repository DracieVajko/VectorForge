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

type Schemas = components["schemas"];

export type Health = Schemas["HealthResponse"];
export type HardwareProfile = Schemas["HardwareResponse"];
export type ModelEntry = Schemas["ModelEntryOut"];
export type ModelsResponse = Schemas["ModelsResponse"];
export type ProjectSummary = Schemas["ProjectSummaryOut"];
export type ProjectDocument = Schemas["ProjectDocumentOut"];
export type WorkflowValidation = Schemas["WorkflowValidationResponse"];
export type ReconstructRequest = Schemas["ReconstructRequest"];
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

type SidecarInfo = { port: number; token: string | null };

type Runtime = { baseUrl: string; token?: string };

const DEV_SIDECAR_URL = import.meta.env.VITE_SIDECAR_URL ?? "http://127.0.0.1:8765";
const DEV_SESSION_TOKEN = import.meta.env.VITE_SIDECAR_TOKEN;

let runtime: Promise<Runtime> | null = null;

function inTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

async function loadRuntime(): Promise<Runtime> {
  const fallback: Runtime = { baseUrl: DEV_SIDECAR_URL, token: DEV_SESSION_TOKEN };
  if (!inTauri()) return fallback;
  // The shell starts the sidecar during setup, while the window may already
  // exist, so poll for the port and token instead of racing the shell. The
  // shell waits up to 45 s for the sidecar; allow a little more.
  for (let attempt = 0; attempt < 240; attempt += 1) {
    try {
      const info = await invoke<SidecarInfo | null>("sidecar_info");
      if (info?.token) {
        return { baseUrl: `http://127.0.0.1:${info.port}`, token: info.token };
      }
    } catch {
      // The command is not ready yet; keep waiting.
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  return fallback;
}

function runtimeInfo(): Promise<Runtime> {
  runtime ??= loadRuntime();
  return runtime;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const { baseUrl, token } = await runtimeInfo();
  const response = await fetch(`${baseUrl}${path}`, {
    ...init,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (response.status === 401) {
    throw new Error(
      "Sidecar rejected the session token (401). In development, restart the backend and " +
        "make sure VITE_SIDECAR_TOKEN matches VECTORFORGE_SESSION_TOKEN. In the desktop app, " +
        "restart VectorForge.",
    );
  }
  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    throw new Error(`sidecar ${path} failed: ${response.status} ${detail}`);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function checkSidecarHealth(): Promise<Health> {
  return request<Health>("/health");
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

export function createProject(name: string): Promise<{ project_id: string; name: string }> {
  return request("/api/v1/projects", { method: "POST", body: JSON.stringify({ name }) });
}

export function fetchProject(projectId: string): Promise<ProjectDocument> {
  return request(`/api/v1/projects/${encodeURIComponent(projectId)}`);
}

export function validateWorkflow(definition: unknown): Promise<WorkflowValidation> {
  return request("/api/v1/workflows/validate", {
    method: "POST",
    body: JSON.stringify(definition),
  });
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
  options: Partial<Omit<ReconstructRequest, "image">> = {},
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

export function createJob(workflow: unknown, projectId = "project"): Promise<Job> {
  return request("/api/v1/jobs", {
    method: "POST",
    body: JSON.stringify({ workflow, project_id: projectId }),
  });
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
