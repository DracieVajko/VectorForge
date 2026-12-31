import { describe, expect, it } from "vitest";

import { SETTING_IDS, SECTIONS, definition } from "../settings/schema";
import { TOOLS } from "../canvas/tools";
import { en } from "./en";
import { DICTIONARIES, LANGUAGES, resolveLanguage, translate, translateCount, type MessageKey } from "./index";
import { sk } from "./sk";

const files = import.meta.glob("../**/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;
const sources = Object.entries(files).filter(([path]) => !/\.test\.|\.\/(en|sk|cs|de|pl|hu|uk|es|fr|it)\.ts|\/test\//.test(path));
const code = sources.map(([, text]) => text).join("\n");
const keys = Object.keys(en) as MessageKey[];
const names = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort();

describe("texts", () => {
  it("has the ten languages of the UI standard", () => {
    expect([...LANGUAGES].sort()).toEqual(["cs", "de", "en", "es", "fr", "hu", "it", "pl", "sk", "uk"]);
  });

  it.each(LANGUAGES)("has every key, filled, with the same placeholders in %s", (language) => {
    const dictionary = DICTIONARIES[language];
    expect(Object.keys(dictionary)).toEqual(keys);
    for (const key of keys) {
      expect(typeof dictionary[key], `${language} ${key}`).toBe("string");
      expect(dictionary[key].trim(), `${language} ${key}`).not.toBe("");
      expect(names(dictionary[key]), `${language} ${key}`).toEqual(names(en[key]));
    }
  });

  it("names every language in its own language", () => {
    for (const language of LANGUAGES) {
      const own = DICTIONARIES[language][`option.general.language.${language}` as MessageKey];
      for (const other of LANGUAGES) {
        expect(DICTIONARIES[other][`option.general.language.${language}` as MessageKey]).toBe(own);
      }
    }
  });

  it("really translates", () => {
    const allowed = /^(option\.general\.language|unit|export\.(format|title)|section\.export$|layer\.(text|imported)|method\.text|note\.kind\.(logo|symbol)|tool\.text|pen\.text|panel\.title)/;
    const same = keys.filter((key) => en[key] === sk[key] && !allowed.test(key));
    expect(same).toEqual([]);
  });

  it("has a text for every setting, option, section and tool", () => {
    const needed = [
      ...SETTING_IDS.map((id) => `setting.${id}`),
      ...SETTING_IDS.flatMap((id) => {
        const def = definition(id);
        return def.type === "choice" ? def.options.map((option) => `option.${id}.${option}`) : [];
      }),
      ...SECTIONS.flatMap((id) => [`section.${id}`, `section.${id}.about`]),
      ...TOOLS.map(({ id }) => `tool.${id}`),
    ];
    expect(needed.filter((key) => !(key in en))).toEqual([]);
  });

  it("contains no text that nothing shows", () => {
    // Keys built from a value: `error.${code}`, `setting.${id}` and so on.
    const built = /^(error|setting|hint|option|section|tool|method|job|unit|note\.kind|export\.format|start\.step|panel|computer)\./;
    const unused = keys.filter(
      (key) => !built.test(key) && !code.includes(`"${key.replace(/_(one|few|other)$/, "")}"`),
    );
    expect(unused.filter((key) => !key.endsWith(".title"))).toEqual([]);
  });

  it("finds no fixed sentences in the components", () => {
    const found = sources
      .filter(([path]) => path.endsWith(".tsx"))
      .flatMap(([path, text]) => [
        ...Array.from(text.matchAll(/>\s*([A-Z][a-z]+(?: [a-z]+)*[.…]?)\s*</g), (match) => `${path}: ${match[1]}`),
        ...Array.from(
          text.matchAll(/(?:aria-label|title|placeholder|label|hint)="([^"]+)"/g),
          (match) => `${path}: ${match[1]}`,
        ),
      ])
      .filter((entry) => !/VectorForge$|Ctrl\+\w$|: Promise$/.test(entry));
    expect(found).toEqual([]);
  });

  it("counts correctly in Slovak", () => {
    const count = (n: number) => translateCount("sk", "count.layers", n);
    expect([1, 3, 5, 0].map(count)).toEqual(["1 vrstva", "3 vrstvy", "5 vrstiev", "0 vrstiev"]);
  });

  it("follows the system and fills placeholders", () => {
    expect(resolveLanguage("system", ["sk-SK"])).toBe("sk");
    expect(resolveLanguage("system", ["cs"])).toBe("cs");
    expect(resolveLanguage("system", ["de-DE"])).toBe("de");
    expect(resolveLanguage("system", ["ja-JP", "pl"])).toBe("pl");
    expect(resolveLanguage("system", ["ja-JP"])).toBe("en");
    expect(resolveLanguage("sk", ["en"])).toBe("sk");
    expect(translate("en", "export.done", { path: "a.svg" })).toBe("Saved: a.svg");
  });
});
