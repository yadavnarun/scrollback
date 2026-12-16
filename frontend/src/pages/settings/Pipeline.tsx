import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ChevronDown, FileCode2, Info, Lock, RotateCcw, UserRound } from "lucide-react";
import { Aside, BottomBar, Chip, ErrorState, errorText, Glyph, SectionLabel, toast, TopBar, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { api, type AppSettings } from "@/lib/api";
import { currentDeployment, envFile, restartCommand, serverName } from "@/lib/deployment";
import { cn } from "@/lib/utils";
import {
  configApi, ConfigSaveError, countLeaves, diffPatch, fieldError, fieldKind, getPath, isLocked, KIND_LABEL, labelFor,
  originOf, originText, parseInput, plannedSteps, schemaAt, setPath, skipsFor, stepOptionKeys, toggleSkip,
  type Config, type ConfigPayload, type FieldKind, type JsonSchema, type Origin, type StepInfo,
} from "./config";

/* ------------------------------------------------------------------------------------------------
 * Small pieces (same row language as Settings: hairlines inset past the icon column)
 * ---------------------------------------------------------------------------------------------- */

const ROW = "relative px-(--gutter) py-3.5 [&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) " +
  "[&+&]:before:left-(--gutter) [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']";

function Rows({ children }: { children: ReactNode }) {
  return <div className="-mx-(--gutter)">{children}</div>;
}

function Code({ children }: { children: ReactNode }) {
  return <code className="rounded-[5px] bg-muted px-1 py-px font-mono text-[12.5px] break-all text-foreground/85">{children}</code>;
}

function OriginNote({ o }: { o: Origin }) {
  const t = originText(o);
  if (!t) return null;
  return (
    <span className="mt-1 inline-flex items-center gap-1 text-meta font-medium text-subtle-foreground">
      <Lock className="size-3" aria-hidden />{t}
    </span>
  );
}

/** Switches are ink here: the page's one coral thing is Save. */
const INK_SWITCH = "data-[state=checked]:bg-foreground dark:data-[state=checked]:bg-foreground [&[data-state=checked]>span]:!bg-background";

const SELECT = "h-12 w-full min-w-0 appearance-none rounded-xl border border-input bg-card bg-[length:16px] bg-[right_12px_center] bg-no-repeat pr-9 pl-3.5 text-base outline-none " +
  "focus-visible:border-primary/70 focus-visible:ring-[3px] focus-visible:ring-primary/20 disabled:opacity-50 " +
  "bg-[url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23888' stroke-width='2'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")]";

/* ------------------------------------------------------------------------------------------------
 * Schema-driven field
 * ---------------------------------------------------------------------------------------------- */

function format(kind: FieldKind, v: unknown): string {
  if (v == null) return "";
  if (kind.kind === "list") return (v as unknown[]).join(", ");
  return String(v);
}

type FieldProps = {
  root: JsonSchema; path: string[]; draft: Config; origins: Record<string, Origin>;
  onChange: (path: string[], value: unknown) => void; label?: string; placeholder?: string; hint?: ReactNode;
  /** force a select with these choices (e.g. the installed AI providers) */
  choices?: string[];
};

/** One config value, rendered from its JSON Schema: switch, select, number, text or comma list. */
export function Field({ root, path, draft, origins, onChange, label, placeholder, hint, choices }: FieldProps) {
  const node = schemaAt(root, path) ?? {};
  const kind: FieldKind = choices ? { kind: "select", options: choices, nullable: false } : fieldKind(root, node);
  const value = getPath(draft, path);
  const origin = originOf(origins, path);
  const locked = isLocked(origin);
  const id = `f-${path.join("-")}`;
  const [text, setText] = useState(() => format(kind, value));
  // Re-sync when the value changes from outside (Discard, a save) unless the text already means that value.
  useEffect(() => {
    if (JSON.stringify(parseInput(kind, text)) !== JSON.stringify(value ?? (kind.kind === "list" ? [] : null))) setText(format(kind, value));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify(value)]);
  const err = fieldError(kind, value);
  const title = label ?? labelFor(path[path.length - 1], node);
  const desc = node.description;

  const head = (
    <div className="min-w-0 flex-1">
      <label htmlFor={id} className="block text-[15px] font-semibold text-foreground">{title}</label>
      {desc && <p className="mt-0.5 text-sm leading-5 text-muted-foreground text-pretty">{desc}</p>}
      {hint}
      <OriginNote o={origin} />
    </div>
  );

  if (kind.kind === "switch") {
    return (
      <div className="flex items-start gap-4 py-2.5">
        {head}
        <span className="relative grid h-11 flex-none place-items-center">
          <Switch id={id} className={INK_SWITCH} checked={value === true} disabled={locked} onCheckedChange={(v) => onChange(path, v)} />
        </span>
      </div>
    );
  }
  if (kind.kind === "select") {
    return (
      <div className="flex flex-col gap-2 py-2.5 sm:flex-row sm:items-start sm:gap-4">
        {head}
        <select id={id} className={cn(SELECT, "sm:w-56")} disabled={locked} value={value == null ? "" : String(value)}
          onChange={(e) => onChange(path, e.target.value === "" ? null : e.target.value)}>
          {kind.nullable && <option value="">Default</option>}
          {kind.options.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      </div>
    );
  }
  const numeric = kind.kind === "number";
  return (
    <div className={cn("flex gap-2 py-2.5", numeric ? "items-start gap-4" : "flex-col")}>
      {head}
      <div className={cn("flex-none", numeric ? "w-28" : "w-full")}>
        <Input id={id} value={text} disabled={locked} inputMode={numeric ? "decimal" : undefined}
          placeholder={placeholder ?? (kind.kind === "text" && kind.nullable ? "Default" : undefined)}
          aria-invalid={!!err || undefined} spellCheck={false} autoCapitalize="off" autoCorrect="off"
          className={cn(numeric && "text-right tabular", !numeric && "font-mono text-[15px]")}
          onChange={(e) => {
            setText(e.target.value);
            const v = parseInput(kind, e.target.value);
            if (v !== undefined) onChange(path, v);
          }} />
        {err && <p className="mt-1 text-meta font-medium text-destructive">{err}</p>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------
 * Steps
 * ---------------------------------------------------------------------------------------------- */

function StepRow({ step, n, p, draft, onChange, labels }: {
  step: StepInfo; n: number; p: ConfigPayload; draft: Config; onChange: FieldProps["onChange"]; labels: Record<string, string>;
}) {
  const [open, setOpen] = useState(false);
  const keys = stepOptionKeys(p.schema, step.name);
  const path = ["pipeline", "steps", step.name];
  const enabled = getPath(draft, [...path, "enabled"]) !== false;
  const origin = originOf(p.origins, [...path, "enabled"]);
  const missing = step.requires.filter((r) => getPath(draft, ["pipeline", "steps", r, "enabled"]) === false);
  const skippedFor = p.source_kinds.filter((k) => skipsFor(draft, k).includes(step.name));
  const live = enabled && !missing.length;
  return (
    <div className={ROW}>
      <div className="flex items-start gap-3.5">
        <span aria-hidden className={cn("mt-1.5 grid size-7 flex-none place-items-center rounded-full text-meta font-semibold tabular transition-colors",
          live ? "bg-foreground text-background" : "bg-muted text-subtle-foreground")}>{n}</span>
        <div className="min-w-0 flex-1">
          <div className="flex min-h-10 items-center gap-3">
            <label htmlFor={`step-${step.name}`} className={cn("min-w-0 flex-1 text-[15.5px] font-semibold", !live && "text-muted-foreground")}>
              {step.label}
              {!step.builtin && <span className="ml-2 align-[1px] text-meta font-semibold text-subtle-foreground">plugin</span>}
            </label>
            <span className="relative grid h-11 flex-none place-items-center">
              <Switch id={`step-${step.name}`} className={INK_SWITCH} checked={step.required || enabled} disabled={step.required || isLocked(origin)}
                aria-describedby={`step-${step.name}-d`} onCheckedChange={(v) => onChange([...path, "enabled"], v)} />
            </span>
          </div>
          <p id={`step-${step.name}-d`} className="-mt-1 text-sm leading-5 text-muted-foreground text-pretty">
            {step.description}{step.required && " Always on."}
          </p>
          {(missing.length > 0 || skippedFor.length > 0) && (
            <p className="mt-1.5 text-meta font-medium text-subtle-foreground">
              {missing.length > 0 && <span className="text-foreground/80">Off while {missing.map((m) => labels[m] ?? m).join(", ")} is off. </span>}
              {skippedFor.length > 0 && <>Skipped for {skippedFor.map((k) => KIND_LABEL[k] ?? k).join(", ")}.</>}
            </p>
          )}
          <OriginNote o={origin} />
          {keys.length > 0 && (
            <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
              className="-ml-2 mt-1 inline-flex min-h-11 items-center gap-1 rounded-xl px-2 text-sm font-semibold text-foreground/80 press hover:bg-muted/50">
              Options<span className="tabular text-subtle-foreground">· {keys.length}</span>
              <ChevronDown className={cn("size-4 text-muted-foreground transition-transform duration-200 ease-out-quint", open && "rotate-180")} />
            </button>
          )}
          {open && (
            <div className="animate-rise mt-1 rounded-2xl bg-muted/50 px-4 py-1.5">
              {keys.map((k) => <Field key={k} root={p.schema} path={[...path, k]} draft={draft} origins={p.origins} onChange={onChange} />)}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function SourceRow({ kind, p, draft, setDraft, onChange, labels }: {
  kind: string; p: ConfigPayload; draft: Config; setDraft: (c: Config) => void; onChange: FieldProps["onChange"]; labels: Record<string, string>;
}) {
  const [open, setOpen] = useState(false);
  const accepted = getPath(draft, ["sources", kind, "enabled"]) !== false;
  const origin = originOf(p.origins, ["sources", kind, "enabled"]);
  const skipLocked = isLocked(originOf(p.origins, ["pipeline", "per_source", kind]));
  const skips = skipsFor(draft, kind);
  const optional = p.steps.filter((s) => !s.required);
  const planned = plannedSteps(p.steps, draft, kind);
  const pipelineKind = kind !== "creator";
  const summary = !accepted ? "Not accepted" : skips.length ? `Skips ${skips.map((s) => labels[s] ?? s).join(", ").toLowerCase()}` : "Every step";
  return (
    <div className={ROW}>
      <div className="flex items-center gap-3.5">
        {kind === "creator"
          ? <span aria-hidden className="grid size-9 flex-none place-items-center rounded-[10px] bg-muted text-muted-foreground [&_svg]:size-[18px]"><UserRound /></span>
          : <Glyph kind={kind} className="size-9 rounded-[10px]" />}
        <div className="min-w-0 flex-1">
          <label htmlFor={`src-${kind}`} className={cn("block text-[15.5px] font-semibold", !accepted && "text-muted-foreground")}>{KIND_LABEL[kind] ?? kind}</label>
          {pipelineKind && <p className="text-sm text-muted-foreground">{summary}</p>}
        </div>
        <span className="relative grid h-11 flex-none place-items-center">
          <Switch id={`src-${kind}`} className={INK_SWITCH} checked={accepted} disabled={isLocked(origin)} aria-label={`Accept ${KIND_LABEL[kind] ?? kind}`}
            onCheckedChange={(v) => onChange(["sources", kind, "enabled"], v)} />
        </span>
      </div>
      <div className="pl-[50px]"><OriginNote o={origin} /></div>
      {pipelineKind && accepted && (
        <div className="pl-[50px]">
          <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
            className="-ml-2 inline-flex min-h-11 items-center gap-1 rounded-xl px-2 text-sm font-semibold text-foreground/80 press hover:bg-muted/50">
            Steps<ChevronDown className={cn("size-4 text-muted-foreground transition-transform duration-200 ease-out-quint", open && "rotate-180")} />
          </button>
          {open && (
            <div className="animate-rise pb-1">
              <p className="mb-2 text-meta font-medium text-subtle-foreground">Tap a step to skip it for {(KIND_LABEL[kind] ?? kind).toLowerCase()}.</p>
              <div className="flex flex-wrap gap-2">
                {optional.map((s) => {
                  const globallyOff = getPath(draft, ["pipeline", "steps", s.name, "enabled"]) === false;
                  const runs = planned.includes(s.name);
                  return (
                    <Chip key={s.name} pressed={runs} disabled={globallyOff || skipLocked}
                      title={globallyOff ? `${s.label} is off for every kind` : undefined}
                      className={cn(!runs && "line-through decoration-1", globallyOff && "opacity-50")}
                      onClick={() => setDraft(toggleSkip(draft, kind, s.name))}>{s.label}</Chip>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------
 * Page
 * ---------------------------------------------------------------------------------------------- */

const TASKS: { key: string; label: string }[] = [
  { key: "pipeline", label: "Understanding" }, { key: "ask", label: "Answers" }, { key: "fast", label: "Quick tasks" },
];

export default function PipelineSettings() {
  const qc = useQueryClient();
  const q = useApi(["config"], () => configApi.get());
  const settings = useApi<AppSettings>(["settings"], () => api.settings());
  const [draft, setDraft] = useState<Config | null>(null);
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const [allPrompts, setAllPrompts] = useState(false);
  const [bins, setBins] = useState(false);
  const p = q.data;

  useEffect(() => { if (p && draft === null) setDraft(p.config); }, [p, draft]);
  const patch = useMemo(() => (p && draft ? diffPatch(p.config, draft) : {}), [p, draft]);
  const changes = countLeaves(patch);
  const labels = useMemo(() => Object.fromEntries((p?.steps ?? []).map((s) => [s.name, s.label])), [p]);

  const onChange = (path: string[], value: unknown) => setDraft((d) => setPath(d ?? {}, path, value));

  async function save() {
    if (!p || !draft) return;
    setSaving(true);
    setErrors([]);
    try {
      const next = await configApi.put(patch, p.version);
      qc.setQueryData(["config"], next);
      setDraft(next.config);
      qc.invalidateQueries({ queryKey: ["settings"] });
      toast("Saved — new saves use it from now on");
    } catch (e) {
      if (e instanceof ConfigSaveError) {
        setErrors(e.errors.length ? e.errors : [e.message]);
        toast(e.status === 409 ? "The file changed meanwhile — reload to see it" : "Couldn’t save — see the problems above Save");
      } else toast(`Couldn't reach ${serverName()}`);
    } finally { setSaving(false); }
  }

  if (!p || !draft) {
    return (
      <>
        <TopBar back title="Pipeline" />
        {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <div aria-busy="true" aria-label="Loading" className="mt-8 space-y-6">
            {[0, 1, 2, 3, 4].map((n) => (
              <div key={n} className="flex gap-3.5" style={{ opacity: 1 - n * 0.16 }}>
                <Skeleton className="size-7 rounded-full" /><div className="flex-1"><Skeleton className="h-4 w-2/5" /><Skeleton className="mt-2 h-3.5 w-4/5" /></div>
              </div>
            ))}
          </div>
        )}
      </>
    );
  }

  const ai = settings.data?.ai;
  const providerSaved = p.config.ai.provider;
  const providerDraft = draft.ai?.provider as string;
  const fieldProps = { root: p.schema, draft, origins: p.origins, onChange };
  const visiblePrompts = allPrompts ? p.prompts.templates : p.prompts.templates.filter((t) => t.customized || !t.name.endsWith("_system")).slice(0, 8);

  return (
    <>
      <TopBar back title="Pipeline" />
      <p className="mt-1 text-[15px] leading-[22px] text-muted-foreground text-pretty">
        How each save is processed, which AI does it, and the knobs for Recall, the digest and search.
        Changes apply to new saves; <Link to="/settings" className="font-semibold text-foreground underline decoration-border underline-offset-2">Reprocess</Link> to apply them to old ones.
      </p>
      <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-meta font-medium text-subtle-foreground">
        <FileCode2 className="size-3.5" aria-hidden />Saved to <Code>{p.path}</Code>{!p.exists && <span>(created on first save)</span>}
      </p>
      {p.error && (
        <Aside icon={<AlertTriangle />} className="mt-4 bg-destructive/10 text-destructive [&_b]:text-destructive">
          <b>The config file has a problem</b>, so the last good version is in use until it's fixed:
          <pre className="mt-1.5 font-mono text-[12.5px] whitespace-pre-wrap">{p.error}</pre>
        </Aside>
      )}
      {!p.writable && <Aside icon={<Lock />} className="mt-4">The app can't write <Code>{p.path}</Code> — check its permissions on {serverName()}{currentDeployment() === "docker" ? " (the config folder is mounted at /config)" : ""}.</Aside>}

      <SectionLabel count={p.steps.length}>Steps</SectionLabel>
      <p className="-mt-1 mb-1 text-sm text-muted-foreground">In the order they run. Turn one off to skip it for every save.</p>
      <Rows>
        {p.steps.map((s, i) => <StepRow key={s.name} step={s} n={i + 1} p={p} draft={draft} onChange={onChange} labels={labels} />)}
      </Rows>

      <SectionLabel>By kind of save</SectionLabel>
      <p className="-mt-1 mb-1 text-sm text-muted-foreground">Accept or refuse a kind of save, and skip steps that don't help it.</p>
      <Rows>
        {p.source_kinds.map((k) => <SourceRow key={k} kind={k} p={p} draft={draft} setDraft={(c) => setDraft(c)} onChange={onChange} labels={labels} />)}
      </Rows>

      <SectionLabel>AI</SectionLabel>
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        {ai ? (
          <>
            <i className={cn("size-[7px] rounded-full", ai.ok ? "bg-success" : "bg-destructive")} aria-hidden />
            <span><span className="font-semibold text-foreground/85">{ai.label || ai.provider}</span> {ai.ok ? "is ready" : "needs attention"}{providerDraft !== providerSaved && " · save to switch"}</span>
          </>
        ) : settings.isPending ? <Skeleton className="h-4 w-40" /> : <span>Status unavailable</span>}
      </div>
      {ai && !ai.ok && ai.detail && providerDraft === providerSaved && <p className="mt-1 text-sm text-destructive">{ai.detail}</p>}
      <div className="mt-1">
        <Field {...fieldProps} path={["ai", "provider"]} label="Provider"
          choices={[...new Set([...p.providers, providerDraft].filter(Boolean))]}
          hint={<p className="mt-0.5 text-sm leading-5 text-muted-foreground">API keys stay in <Code>{envFile()}</Code>, then run <Code>{restartCommand()}</Code> — see docs/providers.md.</p>} />
        <Field {...fieldProps} path={["ai", "models", "default"]} label="Model for everything" placeholder="Provider's default" />
        {TASKS.map((t) => (
          <Field key={t.key} {...fieldProps} path={["ai", "models", t.key]} label={`${t.label} model`}
            placeholder={ai?.models?.[t.key as "pipeline"] && providerDraft === providerSaved ? `Now: ${ai.models[t.key as "pipeline"]}` : "Provider's default"} />
        ))}
        <Field {...fieldProps} path={["ai", "timeout_s"]} label="Timeout (seconds)" />
        <Field {...fieldProps} path={["ai", "api_base"]} label="API endpoint" placeholder="Only for the api provider" />
        <button type="button" aria-expanded={bins} onClick={() => setBins((b) => !b)}
          className="-ml-2 inline-flex min-h-11 items-center gap-1 rounded-xl px-2 text-sm font-semibold text-foreground/80 press hover:bg-muted/50">
          CLI paths<ChevronDown className={cn("size-4 text-muted-foreground transition-transform duration-200 ease-out-quint", bins && "rotate-180")} />
        </button>
        {bins && <div className="animate-rise">{Object.keys(p.config.ai.bins).map((b) => <Field key={b} {...fieldProps} path={["ai", "bins", b]} label={`${b} binary`} />)}</div>}
      </div>

      {(["recall", "digest", "search", "research", "export"] as const).filter((section) => p.config[section]).map((section) => (
        <div key={section}>
          <SectionLabel>{{ recall: "Recall", digest: "Weekly digest", search: "Search", research: "Deeper", export: "Obsidian" }[section]}</SectionLabel>
          {section === "search" && <p className="-mt-1 mb-1 text-sm text-muted-foreground">Tuned for the default embedding model; change with care.</p>}
          {section === "research" && <>
            <p className="-mt-1 mb-1 text-sm text-muted-foreground text-pretty">
              Looks up what each save mentions — papers, people, tools, ideas, claims — on the web and writes a cited note for each.
              Searches send short queries about your saves to the search engine.
            </p>
            <BackfillResearch />
          </>}
          {section === "export" && <>
            <p className="-mt-1 mb-1 text-sm text-muted-foreground text-pretty">
              Keeps a folder of linked Markdown notes — saves, research, themes, topics and names — so Obsidian's graph view and
              backlinks work on your library. Notes you edit in Obsidian are never overwritten.
            </p>
            {p.config.export?.obsidian_dir && <SyncObsidian />}
          </>}
          {Object.keys(p.config[section]).map((k) => <Field key={k} {...fieldProps} path={[section, k]} />)}
        </div>
      ))}

      <SectionLabel count={p.prompts.templates.length}>Prompts</SectionLabel>
      <Aside icon={<Info />}>
        Every prompt is a template in <Code>backend/app/prompts/</Code>. To change one, copy it into your prompts folder
        and edit the copy — it wins over the built-in one from the next AI call, no restart.
        {p.prompts.dir && !p.prompts.dir_exists && <> <b>That folder doesn't exist yet.</b></>}
      </Aside>
      <Field {...fieldProps} path={["prompts", "dir"]} label="Prompts folder" placeholder="e.g. prompts (next to the config file)"
        hint={p.prompts.dir ? <p className="mt-0.5 text-meta text-subtle-foreground">Resolves to <Code>{p.prompts.dir}</Code></p> : undefined} />
      <ul className="-mx-(--gutter) mt-1">
        {visiblePrompts.map((t) => (
          <li key={t.name} className={ROW}>
            <div className="flex items-baseline gap-2">
              <span className="min-w-0 font-mono text-[13.5px] font-medium break-all text-foreground">{t.file}</span>
              {t.customized && <span className="flex-none rounded-full bg-secondary px-2 py-0.5 text-meta font-semibold text-foreground">Customized</span>}
              <span className="ml-auto flex-none text-meta font-medium text-subtle-foreground">{t.used_by}</span>
            </div>
            <p className="mt-0.5 text-sm text-muted-foreground text-pretty">{t.description}</p>
            {Object.keys(t.variables).length > 0 && (
              <p className="mt-1 text-meta leading-5 text-subtle-foreground">{Object.keys(t.variables).map((v, i) => <span key={v}>{i > 0 && " · "}<code className="font-mono">{v}</code></span>)}</p>
            )}
          </li>
        ))}
      </ul>
      {!allPrompts && p.prompts.templates.length > visiblePrompts.length && (
        <Button variant="ghost" size="sm" className="-ml-2 mt-1" onClick={() => setAllPrompts(true)}>Show all {p.prompts.templates.length}</Button>
      )}
      <p className="mt-3 text-sm text-muted-foreground">Variables and examples: <Code>docs/configuration.md</Code>.</p>

      {(changes > 0 || errors.length > 0) && (
        <BottomBar className="-mx-(--gutter) mt-8 bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))] border-t border-border bg-background/95 px-(--gutter) pt-3 pb-3 backdrop-blur-xl">
          {errors.length > 0 && (
            <ul role="alert" className="mb-2.5 space-y-0.5 text-sm font-medium text-destructive">
              {errors.slice(0, 6).map((e) => <li key={e} className="break-words">{e}</li>)}
            </ul>
          )}
          <div className="flex items-center gap-2">
            <p className="min-w-0 flex-1 text-meta font-medium text-muted-foreground">
              <span className="tabular font-semibold text-foreground">{changes}</span> unsaved {changes === 1 ? "change" : "changes"}
              <span className="hidden sm:inline"> · applies to new saves</span>
            </p>
            <Button variant="ghost" size="sm" disabled={saving || !changes} onClick={() => { setDraft(p.config); setErrors([]); }}><RotateCcw />Discard</Button>
            <Button size="sm" disabled={saving || !changes} onClick={save}>{saving ? "Saving…" : "Save"}</Button>
          </div>
        </BottomBar>
      )}
    </>
  );
}

/** Write the Obsidian folder now (otherwise hourly). */
function SyncObsidian() {
  const [busy, setBusy] = useState(false);
  return (
    <Button variant="secondary" size="sm" className="my-2" disabled={busy} onClick={async () => {
      setBusy(true);
      try {
        const r = await api.obsidianSync();
        toast(`Synced ${r.total} notes — ${r.written} updated${r.kept_yours ? `, ${r.kept_yours} of your edits kept` : ""}${r.removed ? `, ${r.removed} removed` : ""}`);
      } catch (e) { toast(errorText(e) ?? "Couldn't sync"); }
      finally { setBusy(false); }
    }}>{busy ? "Syncing…" : "Sync now"}</Button>
  );
}

/** Queue Deeper for saves made before it existed (owner only; each save is a few AI calls). */
function BackfillResearch() {
  const [busy, setBusy] = useState(false);
  return (
    <Button variant="secondary" size="sm" className="my-2" disabled={busy} onClick={async () => {
      setBusy(true);
      try {
        const r = await api.researchBackfill(25);
        toast(r.queued ? `Researching ${r.queued} earlier save${r.queued === 1 ? "" : "s"}${r.more ? " — tap again for more" : ""}` : "Every save has been researched");
      } catch (e) { toast(errorText(e) ?? "Couldn't start that"); }
      finally { setBusy(false); }
    }}>Research earlier saves</Button>
  );
}
