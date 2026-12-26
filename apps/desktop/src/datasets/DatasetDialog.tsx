import { useCallback, useEffect, useState, type FormEvent } from "react";

import { composeScene } from "../canvas/scene";
import Dialog from "../components/Dialog";
import { Button, Empty, ErrorNote, Field, IconButton } from "../components/controls";
import { useT } from "../i18n";
import {
  addDatasetSample,
  createDataset,
  deleteDataset,
  deleteDatasetSample,
  exportDataset,
  fetchDataset,
  fetchDatasets,
  generateTraining,
  type Dataset,
  type DatasetSummary,
} from "../services/api";
import { isDesktopShell, openPlace } from "../services/desktop";
import { describe, type Problem } from "../services/errors";
import { showError } from "../stores/toast";
import { ask } from "../stores/ui";
import { useWorkspace } from "../stores/workspace";

const BASE_MODEL = "unsloth/Qwen2.5-VL-7B-Instruct";

/** Pairs of picture and vector for people who train their own model. */
export default function DatasetDialog({ onClose }: { onClose: () => void }) {
  const { t, tn } = useT();
  const artwork = useWorkspace((state) => state.artwork);
  const source = useWorkspace((state) => state.source);
  const [sets, setSets] = useState<DatasetSummary[] | null>(null);
  const [open, setOpen] = useState<Dataset | null>(null);
  const [name, setName] = useState("");
  const [prompt, setPrompt] = useState("Convert this picture to a clean, editable SVG.");
  const [model, setModel] = useState(BASE_MODEL);
  const [epochs, setEpochs] = useState(1);
  const [busy, setBusy] = useState(false);
  const [files, setFiles] = useState<string[]>([]);
  const [problem, setProblem] = useState<Problem | null>(null);

  const refresh = useCallback(async (id?: string) => {
    const { datasets } = await fetchDatasets();
    setSets(datasets);
    const chosen = datasets.find((entry) => entry.id === id) ?? datasets[0];
    setOpen(chosen ? await fetchDataset(chosen.id) : null);
  }, []);

  useEffect(() => {
    refresh().catch((error: unknown) => setProblem(describe(error)));
  }, [refresh]);

  /** Run one action, then show what the engine has now. */
  async function run(action: () => Promise<string | undefined>) {
    setBusy(true);
    setFiles([]);
    setProblem(null);
    try {
      await refresh(await action());
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setBusy(false);
    }
  }

  function create(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    void run(async () => {
      const { id } = await createDataset(name.trim());
      setName("");
      return id;
    });
  }

  async function remove(set: Dataset) {
    const answer = await ask({
      title: t("datasets.delete_title"),
      text: t("datasets.delete_text", { name: set.name }),
      action: t("common.delete"),
      danger: true,
    });
    if (answer !== "action") return;
    await run(async () => {
      await deleteDataset(set.id);
      return undefined;
    });
  }

  const samples = open?.samples ?? [];
  return (
    <Dialog title={t("datasets.title")} onClose={onClose} wide>
      <div className="stack">
        <p className="hint">{t("datasets.about")}</p>
        <form className="row row-form" onSubmit={create}>
          <Field label={t("datasets.new")}>
            {(ids) => (
              <input {...ids} className="input" maxLength={100} value={name} onChange={(event) => setName(event.target.value)} />
            )}
          </Field>
          <Button type="submit" icon="plus" disabled={busy || !name.trim()}>
            {t("datasets.create")}
          </Button>
        </form>
        {problem && <ErrorNote {...problem} title={t("common.details")} />}
        {sets?.length === 0 && <Empty icon="datasets"><p>{t("datasets.none")}</p></Empty>}
        {open && sets && (
          <>
            <Field label={t("datasets.open")} inline>
              {(ids) => (
                <select
                  {...ids}
                  className="input"
                  value={open.id}
                  onChange={(event) => void run(async () => event.target.value)}
                >
                  {sets.map((entry) => (
                    <option key={entry.id} value={entry.id}>
                      {`${entry.name} (${entry.samples})`}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label={t("datasets.prompt")} hint={t("datasets.prompt_hint")}>
              {(ids) => (
                <input {...ids} className="input" maxLength={2000} value={prompt} onChange={(event) => setPrompt(event.target.value)} />
              )}
            </Field>
            <div className="row">
              <Button
                icon="plus"
                kind="primary"
                disabled={busy || !artwork || !source}
                onClick={() =>
                  artwork &&
                  source &&
                  void run(async () => {
                    await addDatasetSample(open.id, source.image, composeScene(artwork), prompt);
                    return open.id;
                  })
                }
              >
                {t("datasets.add")}
              </Button>
              <Button kind="danger" icon="trash" disabled={busy} onClick={() => void remove(open)}>
                {t("datasets.delete")}
              </Button>
            </div>
            {(!artwork || !source) && <p className="hint">{t("datasets.add_hint")}</p>}
            <h3>{tn("count.pairs", samples.length)}</h3>
            <ul className="list">
              {samples.map((sample, index) => (
                <li key={sample.id}>
                  <div className="list-main">
                    <strong>{t("datasets.pair", { number: index + 1 })}</strong>
                    <span className="hint">{`${sample.width} × ${sample.height} px · ${sample.prompt}`}</span>
                  </div>
                  <IconButton
                    icon="trash"
                    label={t("datasets.pair_delete", { number: index + 1 })}
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        await deleteDatasetSample(open.id, sample.id);
                        return open.id;
                      })
                    }
                  />
                </li>
              ))}
            </ul>
            <details>
              <summary>{t("datasets.training")}</summary>
              <div className="stack">
                <p className="hint">{t("datasets.training_about")}</p>
                <Field label={t("datasets.model")}>
                  {(ids) => (
                    <input {...ids} className="input" maxLength={200} value={model} onChange={(event) => setModel(event.target.value)} />
                  )}
                </Field>
                <Field label={t("datasets.epochs")} inline>
                  {(ids) => (
                    <input
                      {...ids}
                      type="number"
                      className="input input-short"
                      min={1}
                      max={100}
                      value={epochs}
                      onChange={(event) => setEpochs(Math.min(100, Math.max(1, Number(event.target.value) || 1)))}
                    />
                  )}
                </Field>
                <div className="row">
                  <Button
                    icon="export"
                    disabled={busy || samples.length === 0}
                    onClick={() =>
                      void run(async () => {
                        const { path } = await exportDataset(open.id);
                        setFiles([path]);
                        return open.id;
                      })
                    }
                  >
                    {t("datasets.export")}
                  </Button>
                  <Button
                    disabled={busy || samples.length === 0}
                    onClick={() =>
                      void run(async () => {
                        const made = await generateTraining(open.id, { base_model: model, epochs });
                        setFiles([made.config_path, made.script_path, made.requirements_path]);
                        return open.id;
                      })
                    }
                  >
                    {t("datasets.make_training")}
                  </Button>
                </div>
                {files.length > 0 && (
                  <div className="note" role="status">
                    <p>{t("datasets.files")}</p>
                    {files.map((file) => <code key={file}>{file}</code>)}
                    {isDesktopShell() && (
                      <Button icon="open" onClick={() => openPlace("data").catch(showError)}>
                        {t("privacy.open_data")}
                      </Button>
                    )}
                  </div>
                )}
              </div>
            </details>
          </>
        )}
      </div>
    </Dialog>
  );
}
