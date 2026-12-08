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
    <div className="space-y-1">
      <div className="text-xs font-medium uppercase tracking-wider text-[var(--vf-muted)]">
        {label}
      </div>
      <div className="flex flex-wrap gap-1">
        {options.map((option) => (
          <button
            key={option}
            onClick={() => onChange(option)}
            className={`rounded border px-2 py-1 text-xs ${
              value === option
                ? "border-[var(--vf-accent)] bg-[var(--vf-accent)]/20 text-[var(--vf-text)]"
                : "border-[var(--vf-border)] text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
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
    <div className="space-y-3 border-t border-[var(--vf-border)] p-3">
      <div className="flex items-center justify-between">
        <div className="text-xs font-medium uppercase tracking-wider text-[var(--vf-muted)]">
          Annotation
        </div>
        <span className="rounded bg-amber-500/20 px-2 py-0.5 text-[10px] text-amber-300">
          AI suggestion · not verified
        </span>
      </div>

      <ChoiceGroup label="What is this element?" options={CLASSIFICATIONS} value={classification} onChange={setClassification} />
      <ChoiceGroup label="Relationship" options={RELATIONSHIPS} value={relationship} onChange={setRelationship} />
      <ChoiceGroup label="Geometric intent" options={INTENTS} value={intent} onChange={setIntent} />
      <ChoiceGroup label="What should happen?" options={ACTIONS} value={action} onChange={setAction} />

      <label className="flex items-center gap-2 text-xs text-[var(--vf-muted)]">
        <input
          type="checkbox"
          checked={trainingEligible}
          onChange={(event) => setTrainingEligible(event.target.checked)}
          className="accent-[var(--vf-accent)]"
        />
        Eligible for training data (opt-in)
      </label>

      <button
        onClick={confirm}
        className="w-full rounded bg-[var(--vf-accent)] px-2 py-1.5 text-xs font-medium text-white disabled:opacity-40"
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
            <div key={r.annotation_id} className="truncate">
              {r.action}: {String(r.new_value)}
              {r.training_eligible ? " · training" : ""}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
