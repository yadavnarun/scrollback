import { describe, expect, it } from "vitest";
import {
  countLeaves, diffPatch, fieldError, fieldKind, labelFor, originOf, parseInput, plannedSteps, schemaAt, setPath,
  skipsFor, stepOptionKeys, toggleSkip, type Config, type JsonSchema, type StepInfo,
} from "./config";

// A trimmed copy of what pydantic emits for scrollback.yaml (refs, anyOf-null, enums, bounds).
const schema: JsonSchema = {
  $defs: {
    VisualOptions: { type: "object", properties: {
      enabled: { type: "boolean", default: true, title: "Enabled" },
      max_keyframes: { type: "integer", minimum: 1, maximum: 40, title: "Max Keyframes", description: "Most frames" },
      ocr_languages: { type: "array", items: { type: "string" }, title: "Ocr Languages" },
    } },
    VerifyOptions: { type: "object", properties: {
      enabled: { type: "boolean" }, mode: { type: "string", enum: ["off", "check", "check+rewrite"] },
    } },
    PipelineSteps: { type: "object", properties: { visual: { $ref: "#/$defs/VisualOptions" }, verify: { $ref: "#/$defs/VerifyOptions" } } },
    Pipeline: { type: "object", properties: { steps: { $ref: "#/$defs/PipelineSteps" } } },
    AiModels: { type: "object", properties: { pipeline: { anyOf: [{ type: "string" }, { type: "null" }], default: null } } },
    AiConfig: { type: "object", properties: { models: { $ref: "#/$defs/AiModels" }, timeout_s: { type: "integer", minimum: 10 } } },
  },
  type: "object",
  properties: { pipeline: { $ref: "#/$defs/Pipeline" }, ai: { $ref: "#/$defs/AiConfig" } },
};

const kindAt = (path: string[]) => fieldKind(schema, schemaAt(schema, path)!);

describe("schema → controls", () => {
  it("resolves refs along a path and picks the control", () => {
    expect(kindAt(["pipeline", "steps", "visual", "enabled"])).toEqual({ kind: "switch" });
    expect(kindAt(["pipeline", "steps", "visual", "max_keyframes"])).toMatchObject({ kind: "number", integer: true, min: 1, max: 40 });
    expect(kindAt(["pipeline", "steps", "visual", "ocr_languages"])).toEqual({ kind: "list", options: undefined });
    expect(kindAt(["pipeline", "steps", "verify", "mode"])).toEqual({ kind: "select", options: ["off", "check", "check+rewrite"], nullable: false });
    expect(kindAt(["ai", "models", "pipeline"])).toEqual({ kind: "text", nullable: true });
    expect(schemaAt(schema, ["pipeline", "steps", "nope"])).toBeUndefined();
  });

  it("lists a step's options without `enabled`", () => {
    expect(stepOptionKeys(schema, "visual")).toEqual(["max_keyframes", "ocr_languages"]);
    expect(stepOptionKeys(schema, "verify")).toEqual(["mode"]);
  });

  it("labels fields readably", () => {
    expect(labelFor("max_keyframes", { title: "Max Keyframes" })).toBe("Max keyframes");
    expect(labelFor("ocr_languages")).toBe("OCR languages");
    expect(labelFor("x", { title: "Custom title" })).toBe("Custom title");
  });
});

describe("input parsing", () => {
  const num = { kind: "number", integer: true, min: 1, max: 40, nullable: false } as const;
  it("parses numbers, lists and nullable text", () => {
    expect(parseInput(num, " 12 ")).toBe(12);
    expect(parseInput(num, "1.5")).toBeUndefined();
    expect(parseInput(num, "")).toBeUndefined();
    expect(parseInput({ kind: "list" }, "en, hi  ta")).toEqual(["en", "hi", "ta"]);
    expect(parseInput({ kind: "text", nullable: true }, "  ")).toBeNull();
    expect(parseInput({ kind: "text", nullable: false }, " sonnet ")).toBe("sonnet");
  });
  it("checks bounds", () => {
    expect(fieldError(num, 0)).toBe("At least 1");
    expect(fieldError(num, 41)).toBe("At most 40");
    expect(fieldError(num, 10)).toBeNull();
  });
});

describe("draft → patch", () => {
  const base: Config = { recall: { daily_limit: 5 }, pipeline: { steps: { craft: { enabled: true } }, per_source: {} }, ai: { models: { pipeline: null } } };
  it("sends only changed leaves, arrays whole, removals as null", () => {
    let d = setPath(base, ["recall", "daily_limit"], 8);
    d = setPath(d, ["pipeline", "steps", "craft", "enabled"], false);
    d = toggleSkip(d, "web", "craft");
    expect(diffPatch(base, d)).toEqual({ recall: { daily_limit: 8 }, pipeline: { steps: { craft: { enabled: false } }, per_source: { web: { skip: ["craft"] } } } });
    expect(countLeaves(diffPatch(base, d))).toBe(3);
    expect(base.recall.daily_limit).toBe(5); // setPath is immutable
    const back = toggleSkip(d, "web", "craft");
    expect(skipsFor(back, "web")).toEqual([]);
    expect(diffPatch(base, setPath(base, ["ai", "models", "pipeline"], "opus"))).toEqual({ ai: { models: { pipeline: "opus" } } });
    expect(diffPatch(base, base)).toEqual({});
  });
});

describe("origins and planned steps", () => {
  it("treats a value set as a whole in the environment as locked for its children", () => {
    const origins = { "pipeline.steps.visual.ocr_languages": { source: ".env" as const, var: "OCR_LANGUAGES" }, "recall.daily_limit": { source: "yaml" as const } };
    expect(originOf(origins, ["pipeline", "steps", "visual", "ocr_languages"]).var).toBe("OCR_LANGUAGES");
    expect(originOf(origins, ["recall", "daily_limit"]).source).toBe("yaml");
    expect(originOf(origins, ["digest", "weekday"]).source).toBe("default");
  });

  it("mirrors the backend's step planning", () => {
    const s = (name: string, extra: Partial<StepInfo> = {}): StepInfo => ({ name, label: name, description: "", builtin: true,
      required: false, requires: [], after: [], before: [], enabled: true, skipped_for: [], ...extra });
    const steps = [s("fetch", { required: true }), s("media"), s("craft"), s("understand"), s("verify", { requires: ["understand"] }), s("index")];
    const cfg = { pipeline: { steps: { craft: { enabled: false }, fetch: { enabled: false } }, per_source: { web: { skip: ["media", "understand"] } } } };
    expect(plannedSteps(steps, cfg, "instagram")).toEqual(["fetch", "media", "understand", "verify", "index"]);
    expect(plannedSteps(steps, cfg, "web")).toEqual(["fetch", "index"]);
  });
});
