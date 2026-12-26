import { useState } from "react";

import { boundsOfSvg } from "../canvas/bounds";
import { svgUrl } from "../canvas/scene";
import { Button, Empty, Field, IconButton } from "../components/controls";
import { named, useT } from "../i18n";
import { saveFile } from "../services/desktop";
import { useProject } from "../stores/project";
import { useSetting } from "../stores/settings";
import { showError, showToast } from "../stores/toast";
import { recolor, useWorkspace, type Shape } from "../stores/workspace";

const KINDS = ["other", "logo", "symbol", "lettering", "background"] as const;

export default function LayersPanel() {
  const { t, tn } = useT();
  const artwork = useWorkspace((state) => state.artwork);
  const selectedId = useWorkspace((state) => state.selectedId);
  const { select, update } = useWorkspace.getState();

  if (!artwork) return <Empty icon="picture"><p>{t("layers.none")}</p></Empty>;
  const selected = artwork.shapes.find((shape) => shape.id === selectedId);
  return (
    <div className="stack">
      <p className="hint">{tn("count.layers", artwork.shapes.length)}</p>
      <ul className="layers">
        {[...artwork.shapes].reverse().map((shape) => (
          <li key={shape.id} data-selected={shape.id === selectedId || undefined} data-hidden={!shape.visible || undefined}>
            <button
              type="button"
              className="layer-name"
              aria-pressed={shape.id === selectedId}
              onClick={() => select(shape.id === selectedId ? null : shape.id)}
            >
              <img src={svgUrl(shape.svg)} alt="" loading="lazy" />
              <span>{shape.name}</span>
            </button>
            <IconButton
              icon={shape.visible ? "eye" : "hidden"}
              label={t(shape.visible ? "layer.hide" : "layer.show", { name: shape.name })}
              onClick={() => update(shape.id, { visible: !shape.visible })}
            />
            <IconButton
              icon={shape.locked ? "lock" : "unlock"}
              label={t(shape.locked ? "layer.unlock" : "layer.lock", { name: shape.name })}
              onClick={() => update(shape.id, { locked: !shape.locked })}
            />
          </li>
        ))}
      </ul>
      {selected ? <Properties key={selected.id} shape={selected} /> : <p className="hint">{t("layers.pick")}</p>}
    </div>
  );
}

function Properties({ shape }: { shape: Shape }) {
  const { t, number } = useT();
  const { update, remove, reorder, setNote } = useWorkspace.getState();
  const notes = useWorkspace((state) => state.artwork?.notes ?? []);
  const ask = useSetting("export.ask");
  const [color, setColor] = useState(shape.color);
  const box = boundsOfSvg(shape.svg);
  const note = notes.find((candidate) => candidate.layer_id === shape.id);
  const editNote = (change: { kind?: string; text?: string }) =>
    setNote({
      layer_id: shape.id,
      kind: note?.kind ?? "other",
      text: note?.text ?? "",
      ...change,
      updated_at: new Date().toISOString(),
    });

  function exportNotes() {
    const lines = notes.map((entry) => JSON.stringify(entry)).join("\n");
    saveFile({
      blob: new Blob([`${lines}\n`], { type: "application/jsonl" }),
      name: `${useProject.getState().name || t("project.untitled")} - ${t("note.file")}`,
      extension: "jsonl",
      title: t("note.export"),
      ask,
    })
      .then((path) => path && showToast(t("export.done", { path })))
      .catch(showError);
  }

  return (
    <section className="properties" aria-label={t("layer.properties")}>
      <Field label={t("layer.name")}>
        {(ids) => (
          <input
            {...ids}
            className="input"
            maxLength={200}
            value={shape.name}
            onChange={(event) => update(shape.id, { name: event.target.value }, "name")}
          />
        )}
      </Field>
      {shape.method !== "background" && (
        <Field label={t("layer.color")} hint={t("layer.color_hint")} inline>
          {(ids) => (
            <input
              {...ids}
              type="color"
              value={color}
              onChange={(event) => {
                setColor(event.target.value);
                update(
                  shape.id,
                  { color: event.target.value, svg: recolor(shape.svg, event.target.value) },
                  "color",
                );
              }}
            />
          )}
        </Field>
      )}
      <dl className="facts">
        <dt>{t("layer.kind")}</dt>
        <dd>{named("method", shape.method)}</dd>
        {box && (
          <>
            <dt>{t("layer.size")}</dt>
            <dd>{`${number(box.width)} × ${number(box.height)} px`}</dd>
            <dt>{t("layer.position")}</dt>
            <dd>{`${number(box.x + shape.dx)}, ${number(box.y + shape.dy)}`}</dd>
          </>
        )}
      </dl>
      <div className="row">
        <Button icon="up" onClick={() => reorder(shape.id, 1)}>{t("layer.forward")}</Button>
        <Button icon="down" onClick={() => reorder(shape.id, -1)}>{t("layer.backward")}</Button>
        <Button icon="trash" kind="danger" disabled={shape.locked} onClick={() => remove(shape.id)}>
          {t("common.delete")}
        </Button>
      </div>
      <details className="note-editor" open={note !== undefined}>
        <summary>{t("note.title")}</summary>
        <div className="stack">
          <Field label={t("note.kind")} inline>
            {(ids) => (
              <select
                {...ids}
                className="input"
                value={note?.kind ?? "other"}
                onChange={(event) => editNote({ kind: event.target.value })}
              >
                {KINDS.map((kind) => (
                  <option key={kind} value={kind}>{t(`note.kind.${kind}`)}</option>
                ))}
              </select>
            )}
          </Field>
          <Field label={t("note.text")} hint={t("note.hint")}>
            {(ids) => (
              <textarea
                {...ids}
                className="input"
                rows={3}
                maxLength={2000}
                defaultValue={note?.text ?? ""}
                onBlur={(event) => {
                  if (event.target.value !== (note?.text ?? "")) editNote({ text: event.target.value });
                }}
              />
            )}
          </Field>
          <Button icon="export" disabled={notes.length === 0} onClick={exportNotes}>
            {t("note.export")}
          </Button>
        </div>
      </details>
    </section>
  );
}
