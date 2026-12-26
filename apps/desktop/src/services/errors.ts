/** An error whose `code` decides the sentence the user reads. */
import { t, type MessageKey } from "../i18n";
import { en } from "../i18n/en";

export class AppError extends Error {
  constructor(
    readonly code: string,
    readonly detail = "",
  ) {
    super(detail || code);
    this.name = "AppError";
  }
}

export interface Problem {
  message: string;
  /** Technical text for a report; never shown first. */
  detail: string;
}

export function describe(error: unknown): Problem {
  const code = error instanceof AppError ? error.code : "unknown";
  const key = `error.${code}`;
  const detail = error instanceof AppError ? error.detail : String(error);
  return { message: t(key in en ? (key as MessageKey) : "error.unknown"), detail };
}
