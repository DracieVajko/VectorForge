import { useEffect, useState } from "react";

import { Field, Select, Slider, Switch } from "../components/controls";
import { useT, type MessageKey } from "../i18n";
import { en } from "../i18n/en";
import { useSettings } from "../stores/settings";
import { definition, type SettingId, type SettingsValues } from "./schema";

/** One setting with its label, explanation and the right control. */
export default function SettingRow({ id }: { id: SettingId }) {
  const { t, number } = useT();
  const def = definition(id);
  const value = useSettings((state) => state.values[id]);
  const set = useSettings((state) => state.set);
  const change = (next: boolean | number | string) =>
    set(id, next as SettingsValues[typeof id]);
  const label = t(`setting.${id}`);
  const hintKey = `hint.${id}`;
  const hint = hintKey in en ? t(hintKey as MessageKey) : undefined;

  switch (def.type) {
    case "switch":
      return <Switch label={label} hint={hint} checked={value as boolean} onChange={change} />;
    case "choice":
      return (
        <Select
          label={label}
          hint={hint}
          value={value as string}
          options={def.options.map((option) => ({
            value: option,
            label: t(`option.${id}.${option}` as MessageKey),
          }))}
          onChange={change}
        />
      );
    case "number": {
      const shown =
        id === "trace.colors" && value === 0
          ? t("colors.auto")
          : `${number(value as number, 0)}${def.unit ? ` ${t(def.unit)}` : ""}`;
      return (
        <Slider
          label={label}
          hint={hint}
          value={value as number}
          min={def.min}
          max={def.max}
          step={def.step}
          shown={shown}
          onChange={change}
        />
      );
    }
    case "text":
      return <TextRow label={label} hint={hint} value={value as string} maxLength={def.maxLength} onChange={change} />;
  }
}

function TextRow(props: {
  label: string;
  hint?: string;
  value: string;
  maxLength: number;
  onChange: (value: string) => void;
}) {
  const [draft, setDraft] = useState(props.value);
  useEffect(() => setDraft(props.value), [props.value]);
  return (
    <Field label={props.label} hint={props.hint}>
      {(ids) => (
        <input
          {...ids}
          className="input"
          maxLength={props.maxLength}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onBlur={() => props.onChange(draft)}
        />
      )}
    </Field>
  );
}
