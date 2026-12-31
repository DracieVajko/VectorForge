/**
 * Texts of the app in ten languages (docs/UI-STANDARD.md).
 *
 * `en.ts` defines the keys; every other dictionary must have exactly the same
 * ones, which the compiler checks. Counted texts end in `_one`, `_few` and `_other`.
 */
import { useSetting, setting } from "../stores/settings";
import { en } from "./en";
import { sk } from "./sk";
import { cs } from "./cs";
import { de } from "./de";
import { pl } from "./pl";
import { hu } from "./hu";
import { uk } from "./uk";
import { es } from "./es";
import { fr } from "./fr";
import { it } from "./it";

export type MessageKey = keyof typeof en;
export const LANGUAGES = ["en", "sk", "cs", "de", "pl", "hu", "uk", "es", "fr", "it"] as const;
export type Language = (typeof LANGUAGES)[number];
export type Params = Record<string, string | number>;

type CountedKey<K> = K extends `${infer Base}_other` ? Base : never;
export type PluralKey = CountedKey<MessageKey>;

export const DICTIONARIES: Record<Language, Record<MessageKey, string>> = {
  en, sk, cs, de, pl, hu, uk, es, fr, it,
};

export function resolveLanguage(choice: string, system = navigator.languages): Language {
  const known = (code: string) => (LANGUAGES as readonly string[]).includes(code);
  if (known(choice)) return choice as Language;
  for (const tag of system) {
    const code = tag.toLowerCase().split(/[-_]/)[0];
    if (known(code)) return code as Language;
  }
  return "en";
}

export function currentLanguage(): Language {
  return resolveLanguage(setting("general.language"));
}

function format(text: string, params?: Params): string {
  if (!params) return text;
  return text.replace(/\{(\w+)\}/g, (whole, name: string) =>
    name in params ? String(params[name]) : whole,
  );
}

export function translate(language: Language, key: MessageKey, params?: Params): string {
  return format(DICTIONARIES[language][key], params);
}

export function translateCount(
  language: Language,
  key: PluralKey,
  count: number,
  params?: Params,
): string {
  const rule = new Intl.PluralRules(language).select(count);
  const form = rule === "one" || rule === "few" ? rule : "other";
  return translate(language, `${key}_${form}` as MessageKey, {
    count: count.toLocaleString(language),
    ...params,
  });
}

/** For code outside components. */
export function t(key: MessageKey, params?: Params): string {
  return translate(currentLanguage(), key, params);
}

export function tn(key: PluralKey, count: number, params?: Params): string {
  return translateCount(currentLanguage(), key, count, params);
}

/** For components: the texts change at once with the language. */
export function useT() {
  const language = resolveLanguage(useSetting("general.language"));
  return {
    language,
    t: (key: MessageKey, params?: Params) => translate(language, key, params),
    tn: (key: PluralKey, count: number, params?: Params) =>
      translateCount(language, key, count, params),
    number: (value: number, digits = 1) =>
      value.toLocaleString(language, { maximumFractionDigits: digits }),
    date: (value: string | number) => {
      const date = new Date(value);
      return Number.isNaN(date.getTime())
        ? String(value)
        : date.toLocaleString(language, { dateStyle: "medium", timeStyle: "short" });
    },
  };
}

/** Known key or the plain text, for names that come from the engine. */
export function named(prefix: string, name: string): string {
  const key = `${prefix}.${name}`;
  return key in en ? t(key as MessageKey) : name;
}
