import { useState } from "react";
import { useAnnotations } from "../stores/annotations";
import { useWorkspace } from "../stores/workspace";

const CLASSIFICATIONS = [
  "Circle / Ellipse",
  "Decorative element",
  "Part of main symbol",
  "Text / Typography",
  "Other / Unknown",
] as const;

const RELATIONSHIPS = [
  "Independent object",
  "Part of another object",
  "Overlaps another object",
  "Negative space / Cutout",
] as const;

const INTENTS = [
  "Should be symmetrical",
  "Intentional asymmetry",
  "AI should determine",
] as const;

const ACTIONS = ["Preserve original", "Refine geometry", "Reconstruct from scratch"] as const;

type Classification = (typeof CLASSIFICATIONS)[number] | null;
type Relationship = (typeof RELATIONSHIPS)[number] | null;
type Intent = (typeof INTENTS)[number] | null;
type Action = (typeof ACTIONS)[number] | null;

function ChoiceGroup<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly T[];
  value: T | null;
  onChange: (value: T) => void;
}) {
  return (
    <div className="space-y-1.5">
      <div className="vf-eyebrow">{label}</div>
      <div className="flex flex-wrap gap-1.5">
        {options.map((option) => (
          <button
            key={option}
            onClick={() => onChange(option)}
            aria-pressed={value === option}
            className={`rounded-md border px-2 py-1 text-[11px] transition-colors ${
              value === option
                ? "border-[var(--vf-accent)] bg-[var(--vf-accent)]/20 text-[var(--vf-text)]"
                : "border-[var(--vf-border)] text-[var(--vf-muted)] hover:border-[var(--vf-accent)]/40 hover:text-[var(--vf-text)]"
            }`}
          >
            {option}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Human-in-the-loop annotation editor for the selected object. */
export default function AnnotationEditor() {
  const selected = useWorkspace((s) => s.shapes.find((o) => o.id === s.selectedId) ?? null);
  const record = useAnnotations((s) => s.record);
  const records = useAnnotations((s) => s.records);

  const [classification, setClassification] = useState<Classification>(null);
  const [relationship, setRelationship] = useState<Relationship>(null);
  const [intent, setIntent] = useState<Intent>(null);
  const [action, setAction] = useState<Action>(null);
  const [trainingEligible, setTrainingEligible] = useState(false);
  const [confirmed, setConfirmed] = useState(false);

  if (!selected) {
    return <div className="p-3 text-sm text-[var(--vf-muted)]">No object selected.</div>;
  }

  const objectRecords = records.filter((r) => r.object_id === selected.id);

  function confirm() {
    if (!selected) return;
    const changes: [string, unknown, unknown][] = [];
    if (classification) changes.push(["classify", selected.method, classification]);
    if (relationship) changes.push(["relationship", null, relationship]);
    if (intent) changes.push(["geometric_intent", null, intent]);
    if (action) changes.push(["reconstruction_action", null, action]);
    for (const [name, previous, next] of changes) {
      record(selected.id, name, previous, next, trainingEligible);
    }
    setConfirmed(true);
  }

  return (
    <div className="space-y-3 border-t border-[var(--vf-border-soft)] pt-3">
      <div className="flex items-center justify-between">
        <span className="vf-eyebrow">Annotation</span>
        <span className="vf-pill vf-pill-warn">AI suggestion · not verified</span>
      </div>

      <div className="rounded-[10px] border border-[var(--vf-border-soft)] bg-[var(--vf-panel-2)] px-2.5 py-2 text-[11.5px] leading-relaxed text-[var(--vf-muted)]">
        Pin a note to any curve or region to correct the AI. Annotations become editable geometry
        on the next reconstruction pass.
      </div>

      <ChoiceGroup
        label="What is this element?"
        options={CLASSIFICATIONS}
        value={classification}
        onChange={setClassification}
      />
      <ChoiceGroup
        label="Relationship"
        options={RELATIONSHIPS}
        value={relationship}
        onChange={setRelationship}
      />
      <ChoiceGroup
        label="Geometric intent"
        options={INTENTS}
        value={intent}
        onChange={setIntent}
      />
      <ChoiceGroup
        label="What should happen?"
        options={ACTIONS}
        value={action}
        onChange={setAction}
      />

      <label className="flex items-center gap-2 text-[11.5px] text-[var(--vf-muted)]">
        <input
          type="checkbox"
          checked={trainingEligible}
          onChange={(event) => setTrainingEligible(event.target.checked)}
          className="vf-checkbox"
        />
        Eligible for training data (opt-in)
      </label>

      <button
        onClick={confirm}
        className="vf-btn vf-btn-primary w-full"
        disabled={!classification && !relationship && !intent && !action}
      >
        Confirm annotation
      </button>

      {confirmed && objectRecords.length > 0 && (
        <div className="space-y-1 text-xs text-[var(--vf-muted)]">
          <div className="text-emerald-300">
            {objectRecords.length} annotation(s) recorded for {selected.name}
          </div>
          {objectRecords.slice(-3).map((r) => (
            <div key={r.annotation_id} className="truncate font-mono text-[10.5px]">
              {r.action}: {String(r.new_value)}
              {r.training_eligible ? " · training" : ""}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
