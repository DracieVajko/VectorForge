import { useCallback, useEffect, useRef, useState } from "react";

import Dialog from "../components/Dialog";
import { Button, Empty, ErrorNote } from "../components/controls";
import { named, useT } from "../i18n";
import { artworkFromResult, traceOptions } from "../reconstruct";
import {
  approveJob,
  cancelJob,
  createImageJob,
  deleteJob,
  fetchJob,
  fetchJobs,
  resumeJob,
  type JobSummary,
  type Reconstruction,
} from "../services/api";
import { AppError, describe, type Problem } from "../services/errors";
import { openArtwork, readPicture } from "../stores/project";
import { useSettings } from "../stores/settings";
import { showError } from "../stores/toast";
import { ask } from "../stores/ui";

const POLL_MS = 1500;
/** Only this workflow makes a picture that the canvas can show. */
const IMAGE_WORKFLOW = "image-to-vector";
const RUNNING = ["queued", "running", "cancelling"];

/** Many pictures at once, reconstructed by the engine in the background. */
export default function BatchDialog({ onClose }: { onClose: () => void }) {
  const { t, tn, date } = useT();
  const picker = useRef<HTMLInputElement>(null);
  const [jobs, setJobs] = useState<JobSummary[] | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [adding, setAdding] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const { jobs: found } = await fetchJobs();
      setJobs([...found].sort((a, b) => b.created_at.localeCompare(a.created_at)));
      setProblem(null);
    } catch (error) {
      setProblem(describe(error));
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = setInterval(() => void refresh(), POLL_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  async function add(files: File[]) {
    setAdding(true);
    const options = traceOptions(useSettings.getState().values);
    for (const file of files) {
      try {
        await createImageJob(await readPicture(file), file.name.replace(/\.[^.]+$/, ""), options);
      } catch (error) {
        showError(error);
      }
    }
    setAdding(false);
    await refresh();
  }

  async function act(action: () => Promise<unknown>) {
    try {
      await action();
    } catch (error) {
      showError(error);
    }
    await refresh();
  }

  async function open(job: JobSummary) {
    await act(async () => {
      const { nodes } = await fetchJob(job.id);
      const output = nodes?.reconstruct?.result?.output as Reconstruction | undefined;
      if (!output) throw new AppError("no_result");
      if (await openArtwork(artworkFromResult(output), job.name)) onClose();
    });
  }

  async function remove(job: JobSummary) {
    const answer = await ask({
      title: t("batch.delete_title"),
      text: t("batch.delete_text", { name: job.name }),
      action: t("common.delete"),
      danger: true,
    });
    if (answer === "action") await act(() => deleteJob(job.id));
  }

  return (
    <Dialog
      title={t("batch.title")}
      onClose={onClose}
      wide
      footer={
        <Button kind="primary" icon="plus" busy={adding} onClick={() => picker.current?.click()}>
          {t("batch.add")}
        </Button>
      }
    >
      <p className="hint">{t("batch.about")}</p>
      <input
        ref={picker}
        type="file"
        hidden
        multiple
        accept="image/png,image/jpeg,image/webp"
        data-testid="batch-files"
        onChange={(event) => {
          const files = Array.from(event.target.files ?? []);
          event.target.value = "";
          if (files.length > 0) void add(files);
        }}
      />
      {problem && <ErrorNote {...problem} title={t("common.details")} />}
      {jobs?.length === 0 && (
        <Empty icon="batch">
          <p>{t("batch.none")}</p>
        </Empty>
      )}
      {jobs && jobs.length > 0 && (
        <ul className="list" aria-label={tn("count.pictures", jobs.length)}>
          {jobs.map((job) => {
            const running = RUNNING.includes(job.status);
            return (
              <li key={job.id}>
                <div className="list-main">
                  <strong>{job.name}</strong>
                  <span className={`status status-${job.status}`}>
                    {running && <span className="spinner" aria-hidden="true" />}
                    {named("job", job.status)}
                  </span>
                  <span className="hint">{date(job.created_at)}</span>
                  {job.error && <span className="hint">{job.error}</span>}
                </div>
                <div className="row">
                  {job.status === "completed" && job.workflow_id === IMAGE_WORKFLOW && (
                    <Button icon="open" onClick={() => void open(job)}>
                      {t("batch.open")}
                    </Button>
                  )}
                  {job.pending_approval && (
                    <>
                      <Button onClick={() => void act(() => approveJob(job.id, true))}>
                        {t("batch.approve")}
                      </Button>
                      <Button onClick={() => void act(() => approveJob(job.id, false))}>
                        {t("batch.reject")}
                      </Button>
                    </>
                  )}
                  {["failed", "interrupted"].includes(job.status) && (
                    <Button onClick={() => void act(() => resumeJob(job.id))}>{t("batch.retry")}</Button>
                  )}
                  {running ? (
                    <Button
                      disabled={job.status === "cancelling"}
                      onClick={() => void act(() => cancelJob(job.id))}
                    >
                      {t("common.stop")}
                    </Button>
                  ) : (
                    <Button kind="danger" icon="trash" onClick={() => void remove(job)}>
                      {t("common.delete")}
                    </Button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Dialog>
  );
}
