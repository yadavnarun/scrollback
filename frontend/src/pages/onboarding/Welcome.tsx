import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { BottomBar } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { currentPlatform, platformOverride, useInstallPrompt, type PlatformKey } from "@/lib/platform";
import { cn } from "@/lib/utils";
import { AiCheck } from "./AiCheck";
import { Done } from "./Done";
import { Install } from "./Install";
import { Intro } from "./Intro";
import { markOnboarded } from "./state";
import { TryIt, type FirstSave } from "./TryIt";

const STEPS = ["Welcome", "Set up this device", "First save", "Done"] as const;
const EASE = [0.22, 1, 0.36, 1] as const;

/**
 * First-run setup at /welcome: what Scrollback does → install on this device → first save → done.
 * Remembered per device (see ./state). `?step=0..3` opens a given step; `?platform=` picks the platform tab;
 * `#extension` is a shortcut for `?step=1&platform=desktop` (the browser-extension instructions);
 * `?from=settings` (or any in-app path) is where Skip / Done return to instead of Today.
 */
export default function Welcome() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const { hash } = useLocation();
  const reduce = useReducedMotion();
  const extension = hash === "#extension";
  // the real device (for "This device · Chrome"), and the tab asked for in the link, if any
  const detected = useMemo(() => currentPlatform(""), []);
  const [platformKey, setPlatformKey] = useState<PlatformKey>(() =>
    extension ? "desktop" : platformOverride(`?platform=${params.get("platform") ?? ""}`) ?? detected.key);
  const platform = platformKey === detected.key ? detected : currentPlatform(`?platform=${platformKey}`);
  const initial = extension ? 1 : Math.min(Math.max(Number(params.get("step")) || 0, 0), STEPS.length - 1);
  const from = params.get("from");
  const exit = from === "settings" ? "/settings" : from && /^\/(?![/\\])/.test(from) ? from : "/";
  const [[step, dir], setStep] = useState<[number, 1 | -1]>([initial, 1]);
  const [saved, setSaved] = useState<FirstSave | null>(null);
  const install = useInstallPrompt();
  const body = useRef<HTMLDivElement>(null);
  const first = useRef(true);

  useEffect(() => { document.title = "Welcome · Scrollback"; return () => { document.title = "Scrollback"; }; }, []);
  useEffect(() => { if (step === STEPS.length - 1) markOnboarded("done"); }, [step]);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    window.scrollTo({ top: 0 });
    body.current?.focus({ preventScroll: true });
  }, [step]);

  const go = (to: number) => setStep([to, to > step ? 1 : -1]);
  const finish = (how: "done" | "skipped") => { markOnboarded(how); nav(exit, { replace: true }); };
  const last = step === STEPS.length - 1;

  // one coral thing per screen: if the step has its own primary (Install, Save), the footer button steps back to ink
  const stepHasPrimary = (step === 1 && install.available && platform.key !== "ios" && platform.key !== "firefox-android") || (step === 2 && !saved);
  const nextLabel = [<>Set it up<ArrowRight /></>, <>Continue<ArrowRight /></>, saved ? <>Continue<ArrowRight /></> : "Skip for now", exit === "/settings" ? "Back to Settings" : "Go to Today"][step];

  return (
    <div className="-mb-8 flex min-h-dvh flex-col">
      <header className="sticky top-0 z-10 -mx-(--gutter) flex h-14 items-center gap-3 bg-background px-(--gutter) pt-[env(safe-area-inset-top)] box-content">
        <ol aria-label={`Step ${step + 1} of ${STEPS.length}: ${STEPS[step]}`} className="flex flex-1 gap-1.5">
          {STEPS.map((s, i) => (
            <li key={s} aria-hidden className="h-1 max-w-14 flex-1 overflow-hidden rounded-full bg-foreground/10">
              <span className={cn("block h-full origin-left rounded-full bg-foreground transition-transform duration-300 ease-out-quint", i <= step ? "scale-x-100" : "scale-x-0")} />
            </li>
          ))}
        </ol>
        <span className="tabular text-meta font-semibold text-subtle-foreground">{step + 1}/{STEPS.length}</span>
        {!last && <Button variant="ghost" size="sm" className="-mr-2" onClick={() => finish("skipped")}>{exit === "/" ? "Skip" : "Close"}</Button>}
      </header>

      <div ref={body} tabIndex={-1} className="flex-1 pt-4 pb-10 outline-none md:pt-10">
        <AnimatePresence mode="wait" initial={false} custom={dir}>
          <motion.div key={step} custom={dir}
            initial={{ opacity: 0, x: reduce ? 0 : dir * 28 }}
            animate={{ opacity: 1, x: 0, transition: { duration: 0.28, ease: EASE } }}
            exit={{ opacity: 0, x: reduce ? 0 : dir * -20, transition: { duration: 0.14, ease: "easeIn" } }}>
            {(step === 0 || step === 2) && <AiCheck />}
            {step === 0 && <Intro joined={params.has("joined")} />}
            {step === 1 && <Install platform={platform} detected={detected} onPlatform={setPlatformKey} />}
            {step === 2 && <TryIt saved={saved} onSaved={setSaved} />}
            {step === 3 && <Done platform={platform.key} />}
          </motion.div>
        </AnimatePresence>
      </div>

      <BottomBar role="group" aria-label="Steps" className="-mx-(--gutter) mt-auto flex items-center gap-2 border-t border-border bg-background px-(--gutter) pt-3 pb-[calc(12px+env(safe-area-inset-bottom))] md:static md:border-t-0 md:pt-6">
        {step > 0 && !last && (
          <Button variant="ghost" size="lg" className="px-4" onClick={() => go(step - 1)}><ArrowLeft />Back</Button>
        )}
        {step > 0 && !last && <span className="flex-1" />}
        <Button size="lg" variant={stepHasPrimary ? "secondary" : "default"} className={cn(step === 0 || last ? "w-full md:ml-auto md:w-auto md:min-w-56" : "min-w-36")}
          onClick={() => (last ? finish("done") : go(step + 1))}>
          {nextLabel}
        </Button>
      </BottomBar>
    </div>
  );
}
