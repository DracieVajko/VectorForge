/**
 * Client for the local Python sidecar.
 *
 * The Tauri shell passes the sidecar port and per-session token at runtime;
 * the defaults below are for development only. See docs/14 and docs/15.
 */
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
  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    throw new Error(`sidecar ${path} failed: ${response.status} ${detail}`);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export interface Health {
  status: string;
  service: string;
  version: string;
}

export interface HardwareProfile {
  cpu: string;
  cores: number;
  ram_gb: number;
  gpus: { name: string; vram_gb: number; backend: string }[];
  npu: boolean;
  storage_free_gb: number;
  max_vram_gb: number;
}

export interface ModelEntry {
  id: string;
  name: string;
  category: string;
  capabilities: string[];
  license: string;
  size_bytes: number;
  min_ram_gb: number;
  min_vram_gb: number;
  description: string;
}

export interface ModelsResponse {
  available: ModelEntry[];
  compatible: string[];
  installed: { id: string; size_bytes: number; installed_at: string }[];
  installed_error: string | null;
}

export interface ProjectSummary {
  project_id: string;
  name: string;
  updated_at: string;
  object_count: number;
}

export interface ProjectDocument {
  project_id: string;
  name: string;
  objects: unknown[];
  relationships: unknown[];
  constraints: unknown[];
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

export function validateWorkflow(definition: unknown): Promise<{ valid: boolean; order: string[] }> {
  return request("/api/v1/workflows/validate", {
    method: "POST",
    body: JSON.stringify(definition),
  });
}

export { BASE_URL };
