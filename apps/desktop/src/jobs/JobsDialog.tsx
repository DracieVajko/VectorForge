import { useEffect, useState } from "react";

import Dialog from "../components/Dialog";
import {
  approveJob,
  cancelJob,
  deleteJob,
  fetchJob,
  fetchJobEvents,
  fetchJobs,
  resumeJob,
  type Job,
  type JobEvent,
  type JobSummary,
} from "../services/api";

const STATUS_COLOUR: Record<string, string> = {
  completed: "text-emerald-300",
  running: "text-sky-300",
  queued: "text-sky-300",
  cancelling: "text-amber-300",
  paused: "text-amber-300",
  interrupted: "text-amber-300",
  failed: "text-red-300",
  rejected: "text-red-300",
  cancelled: "text-[var(--vf-muted)]",
};

function statusColour(status: string): string {
  return STATUS_COLOUR[status] ?? "text-[var(--vf-muted)]";
}

function shortId(id: string): string {
  return id.length > 14 ? `${id.slice(0, 14)}…` : id;
}

function nodeOrder(job: Job): string[] {
  const raw = job.definition.nodes;
  if (Array.isArray(raw)) {
    const ids = raw
      .map((node) => (node && typeof node === "object" ? (node as { id?: unknown }).id : null))
      .filter((id): id is string => typeof id === "string");
    if (ids.length) return ids;
  }
  return Object.keys(job.nodes ?? {});
}

function formatTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleTimeString();
}

/**
 * Persistent workflow jobs: list, inspect checkpoints and events, approve or
 * reject a gate, cancel, resume an interrupted/failed run, or delete a
 * finished one. Polls while open; the sidecar is the source of truth.
 */
export default function JobsDialog({ onClose }: { onClose: () => void }) {
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<Job | null>(null);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let active = true;
    let timer: number | undefined;

    async function tick() {
      try {
        const payload = await fetchJobs();
        if (!active) return;
        setJobs(payload.jobs);
        setWarnings(payload.warnings);
        setLoading(false);
        const nextId =
          selectedId && payload.jobs.some((job) => job.id === selectedId)
            ? selectedId
            : (payload.jobs[0]?.id ?? null);
        if (nextId !== selectedId) {
          setSelectedId(nextId);
          if (!nextId) {
            setDetail(null);
            setEvents([]);
          }
          return;
        }
        if (nextId) {
          const [job, eventPayload] = await Promise.all([
            fetchJob(nextId),
            fetchJobEvents(nextId),
          ]);
          if (!active) return;
          setDetail(job);
          setEvents(eventPayload.events);
        } else {
          setDetail(null);
          setEvents([]);
        }
        setError(null);
      } catch (caught: unknown) {
        if (active) {
          setLoading(false);
          setError(caught instanceof Error ? caught.message : "sidecar unavailable");
        }
      }
      if (active) timer = window.setTimeout(tick, 1500);
    }

    void tick();
    return () => {
      active = false;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [selectedId, nonce]);

  async function run(label: string, action: (id: string) => Promise<unknown>) {
    if (!selectedId) return;
    setBusy(label);
    setError(null);
    try {
      await action(selectedId);
      setNonce((value) => value + 1);
    } catch (caught: unknown) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(null);
    }
  }

  const total = detail?.progress?.total ?? 0;
  const completed = detail?.progress?.completed ?? 0;
  const percent = total ? Math.round((completed / total) * 100) : 0;
  const order = detail ? nodeOrder(detail) : [];

  return (
    <Dialog title="Workflow Jobs" onClose={onClose} wide>
      <div className="p-4">
        {loading && <div className="p-6 text-sm text-[var(--vf-muted)]">Loading jobs…</div>}

        {!loading && jobs.length === 0 && (
          <div className="space-y-2 p-6 text-sm">
            <div>No workflow jobs yet.</div>
            <div className="text-xs text-[var(--vf-muted)]">
              Jobs are created through <code>POST /api/v1/jobs</code> or by a pipeline that
              starts a reconstruction run. They persist under the app data folder and resume
              from the last completed node after a restart.
            </div>
            {warnings.length > 0 && (
              <ul className="list-disc pl-5 text-xs text-amber-300">
                {warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {!loading && jobs.length > 0 && (
          <div className="grid gap-4 md:grid-cols-[260px_1fr]">
            <div className="space-y-1">
              {jobs.map((job) => (
                <button
                  key={job.id}
                  onClick={() => setSelectedId(job.id)}
                  aria-label={`Select job ${job.id}`}
                  className={`w-full rounded border px-2 py-1.5 text-left text-xs ${
                    job.id === selectedId
                      ? "border-[var(--vf-accent)] bg-white/10"
                      : "border-[var(--vf-border)] hover:bg-white/5"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono">{shortId(job.id)}</span>
                    <span className={statusColour(job.status)}>{job.status}</span>
                  </div>
                  <div className="mt-0.5 text-[var(--vf-muted)]">
                    {job.workflow_id || "workflow"} · {job.progress?.completed ?? 0}/
                    {job.progress?.total ?? 0}
                  </div>
                </button>
              ))}
              {warnings.length > 0 && (
                <div className="pt-2 text-[11px] text-amber-300">
                  {warnings.length} unreadable job file(s) skipped.
                </div>
              )}
            </div>

            <div className="min-w-0 space-y-4">
              {error && (
                <div className="rounded border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">
                  {error}
                </div>
              )}

              {detail && (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="font-mono text-xs text-[var(--vf-muted)]">
                        {detail.id}
                      </div>
                      <div className="text-sm font-semibold">
                        {detail.workflow_id || "workflow"} ·{" "}
                        <span className={statusColour(detail.status)}>{detail.status}</span>
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {detail.status === "paused" && detail.pending_approval && (
                        <>
                          <button
                            onClick={() => run("approve", (id) => approveJob(id, true))}
                            disabled={busy !== null}
                            className="rounded bg-emerald-600 px-2 py-1 text-xs text-white disabled:opacity-50"
                          >
                            Approve
                          </button>
                          <button
                            onClick={() => run("reject", (id) => approveJob(id, false))}
                            disabled={busy !== null}
                            className="rounded border border-red-500/50 px-2 py-1 text-xs text-red-300 disabled:opacity-50"
                          >
                            Reject
                          </button>
                        </>
                      )}
                      {(detail.status === "interrupted" || detail.status === "failed") && (
                        <button
                          onClick={() => run("resume", resumeJob)}
                          disabled={busy !== null}
                          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs disabled:opacity-50"
                        >
                          Resume
                        </button>
                      )}
                      {["queued", "running", "paused", "cancelling", "interrupted"].includes(
                        detail.status,
                      ) && (
                        <button
                          onClick={() => run("cancel", cancelJob)}
                          disabled={busy !== null}
                          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs disabled:opacity-50"
                        >
                          Cancel
                        </button>
                      )}
                      {["completed", "failed", "cancelled", "rejected"].includes(
                        detail.status,
                      ) && (
                        <button
                          onClick={() => run("delete", deleteJob)}
                          disabled={busy !== null}
                          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] disabled:opacity-50"
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  </div>

                  <div>
                    <div className="mb-1 flex justify-between text-[11px] text-[var(--vf-muted)]">
                      <span>
                        {completed}/{total} nodes completed
                      </span>
                      <span>{percent}%</span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded bg-white/10">
                      <div
                        className="h-full bg-[var(--vf-accent)]"
                        style={{ width: `${percent}%` }}
                      />
                    </div>
                  </div>

                  <div className="overflow-hidden rounded border border-[var(--vf-border)]">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-white/5 text-[var(--vf-muted)]">
                        <tr>
                          <th className="px-2 py-1.5">Node</th>
                          <th className="px-2 py-1.5">Status</th>
                          <th className="px-2 py-1.5">Attempts</th>
                          <th className="px-2 py-1.5">Detail</th>
                        </tr>
                      </thead>
                      <tbody>
                        {order.map((nodeId) => {
                          const node = detail.nodes?.[nodeId];
                          if (!node) return null;
                          const warningsForNode = Array.isArray(node.result?.warnings)
                            ? (node.result.warnings as string[])
                            : [];
                          return (
                            <tr key={nodeId} className="border-t border-[var(--vf-border)]">
                              <td className="px-2 py-1.5 font-mono">{nodeId}</td>
                              <td className={`px-2 py-1.5 ${statusColour(node.status)}`}>
                                {node.status}
                              </td>
                              <td className="px-2 py-1.5 text-[var(--vf-muted)]">
                                {node.attempts}
                              </td>
                              <td className="px-2 py-1.5 text-[var(--vf-muted)]">
                                {node.error
                                  ? node.error
                                  : warningsForNode.length
                                    ? warningsForNode.join("; ")
                                    : "—"}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>

                  <div>
                    <div className="mb-1 text-[11px] text-[var(--vf-muted)]">
                      Events ({events.length})
                    </div>
                    <div className="max-h-48 overflow-y-auto rounded border border-[var(--vf-border)] bg-black/20 p-2 font-mono text-[11px]">
                      {events.length === 0 && (
                        <div className="text-[var(--vf-muted)]">No events yet.</div>
                      )}
                      {events.map((event) => (
                        <div key={event.seq} className="whitespace-pre-wrap py-0.5">
                          <span className="text-[var(--vf-muted)]">
                            {String(event.seq).padStart(3, "0")} {formatTime(event.ts)}
                          </span>{" "}
                          <span className={statusColour(String(event.status ?? ""))}>
                            {event.type}
                          </span>
                          {event.node_id ? ` · ${event.node_id}` : ""}
                          {event.error ? ` · ${event.error}` : ""}
                        </div>
                      ))}
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
        )}
      </div>
    </Dialog>
  );
}
