/**
 * Client for the local Python sidecar.
 *
 * The Tauri shell passes the sidecar port and per-session token at runtime;
 * the defaults below are for development only. See docs/14 and docs/15.
 *
 * Types are generated from the backend OpenAPI schema, never maintained by
 * hand:
 *   backend/.venv/Scripts/python scripts/export_openapi.py
 *   npx openapi-typescript openapi.json -o src/services/api-types.ts
 */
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

const BASE_URL = import.meta.env.VITE_SIDECAR_URL ?? "http://127.0.0.1:8765";
const SESSION_TOKEN = import.meta.env.VITE_SIDECAR_TOKEN;

function headers(): HeadersInit {
  return SESSION_TOKEN ? { Authorization: `Bearer ${SESSION_TOKEN}` } : {};
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: { ...headers(), "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (response.status === 401) {
    throw new Error(
      "Sidecar rejected the session token (401). Restart the backend and make sure " +
        "VITE_SIDECAR_TOKEN matches VECTORFORGE_SESSION_TOKEN.",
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

export type { ReconstructResponse as Reconstruction };
export type ColorLayer = NonNullable<ReconstructResponse["layers"]>[number];

export { BASE_URL };
