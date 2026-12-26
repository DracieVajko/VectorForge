/** The only form controls of the app, so that every panel looks the same. */
import { useId, type ButtonHTMLAttributes, type ReactNode } from "react";

import Icon, { type IconName } from "./Icon";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  kind?: "normal" | "primary" | "danger" | "quiet";
  icon?: IconName;
  busy?: boolean;
};

export function Button({ kind = "normal", icon, busy, children, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      disabled={rest.disabled || busy}
      aria-busy={busy || undefined}
      className={`btn btn-${kind} ${rest.className ?? ""}`}
    >
      {busy ? <span className="spinner" aria-hidden="true" /> : icon && <Icon name={icon} />}
      <span className="btn-label">{children}</span>
    </button>
  );
}

type IconButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  icon: IconName;
  label: string;
  /** Keyboard shortcut shown in the tooltip. */
  keys?: string;
};

export function IconButton({ icon, label, keys, ...rest }: IconButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      className={`icon-btn ${rest.className ?? ""}`}
      aria-label={label}
      title={keys ? `${label} (${keys})` : label}
    >
      <Icon name={icon} />
    </button>
  );
}

interface FieldProps {
  label: string;
  hint?: string;
  /** Puts the control beside the label instead of under it. */
  inline?: boolean;
  children: (ids: { id: string; "aria-describedby"?: string }) => ReactNode;
}

export function Field({ label, hint, inline, children }: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  return (
    <div className={inline ? "field field-inline" : "field"}>
      <div className="field-text">
        <label htmlFor={id}>{label}</label>
        {hint && (
          <p id={hintId} className="hint">
            {hint}
          </p>
        )}
      </div>
      {children({ id, "aria-describedby": hint ? hintId : undefined })}
    </div>
  );
}

interface SwitchProps {
  label: string;
  hint?: string;
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
}

export function Switch({ label, hint, checked, disabled, onChange }: SwitchProps) {
  return (
    <Field label={label} hint={hint} inline>
      {(ids) => (
        <input
          {...ids}
          type="checkbox"
          role="switch"
          className="switch"
          checked={checked}
          disabled={disabled}
          onChange={(event) => onChange(event.target.checked)}
        />
      )}
    </Field>
  );
}

interface ChoiceProps<T extends string> {
  label: string;
  hint?: string;
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
}

export function Select<T extends string>(props: ChoiceProps<T>) {
  return (
    <Field label={props.label} hint={props.hint} inline>
      {(ids) => (
        <select
          {...ids}
          className="input"
          value={props.value}
          onChange={(event) => props.onChange(event.target.value as T)}
        >
          {props.options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

/** Two to four choices that are all visible at once. */
export function Segmented<T extends string>(props: ChoiceProps<T>) {
  const name = useId();
  return (
    <fieldset className="segmented-field">
      <legend>{props.label}</legend>
      <div className="segmented">
        {props.options.map((option) => (
          <label key={option.value}>
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={props.value === option.value}
              onChange={() => props.onChange(option.value)}
            />
            <span>{option.label}</span>
          </label>
        ))}
      </div>
      {props.hint && <p className="hint">{props.hint}</p>}
    </fieldset>
  );
}

interface SliderProps {
  label: string;
  hint?: string;
  value: number;
  min: number;
  max: number;
  step: number;
  /** The value as the user reads it, with its unit. */
  shown: string;
  onChange: (value: number) => void;
}

export function Slider({ label, hint, shown, onChange, ...range }: SliderProps) {
  return (
    <Field label={label} hint={hint}>
      {(ids) => (
        <div className="slider">
          <input
            {...ids}
            {...range}
            type="range"
            aria-valuetext={shown}
            onChange={(event) => onChange(Number(event.target.value))}
          />
          <output htmlFor={ids.id}>{shown}</output>
        </div>
      )}
    </Field>
  );
}

/** Says what is missing and offers the way on. */
export function Empty({ icon, children }: { icon: IconName; children: ReactNode }) {
  return (
    <div className="empty">
      <Icon name={icon} size={32} />
      {children}
    </div>
  );
}

export function ErrorNote({ message, detail, title }: { message: string; detail?: string; title: string }) {
  return (
    <div className="note note-error" role="alert">
      <p>{message}</p>
      {detail && (
        <details>
          <summary>{title}</summary>
          <code>{detail}</code>
        </details>
      )}
    </div>
  );
}
