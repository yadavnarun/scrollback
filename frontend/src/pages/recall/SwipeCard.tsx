import { forwardRef, useEffect, useImperativeHandle, useRef, type ReactNode } from "react";
import { animate, motion, useMotionValue, useReducedMotion, useTransform, type HTMLMotionProps, type MotionValue } from "motion/react";
import { useDrag } from "@use-gesture/react";
import { dragIntent, GRADE_LABEL, swipeGrade, type Grade } from "../../lib/recall";
import { cn } from "../../lib/utils";
import { buzz } from "../../lib/ux";

export type SwipeHandle = { fling: (g: Grade) => void };
/** Where a card enters from: the deck behind it, or back from the side it was flung to (undo). */
export type Enter = "fresh" | "deck" | Grade;

/** Near-critically damped: physical, settles fast, no visible bounce. */
const SPRING_BACK = { type: "spring" as const, stiffness: 520, damping: 42 };

/** Each grade's colour: Got it = marker (you remembered it), Fuzzy = sky, Forgot = destructive. */
export const GRADE_TONE: Record<Grade, { tint: string; stamp: string }> = {
  good: { tint: "bg-marker-soft", stamp: "text-marker-ink bg-marker/25 shadow-[inset_0_0_0_1.5px_currentColor]" },
  fuzzy: { tint: "tc-sky bg-(--tc)/14", stamp: "tc-sky text-(--tc-ink) bg-(--tc)/12 shadow-[inset_0_0_0_1.5px_currentColor]" },
  forgot: { tint: "bg-destructive/10", stamp: "text-destructive bg-destructive/8 shadow-[inset_0_0_0_1.5px_currentColor]" },
};

function useIntent(x: MotionValue<number>, y: MotionValue<number>, g: Grade) {
  return useTransform(() => { const it = dragIntent(x.get(), y.get()); return it.grade === g ? it.strength : 0; });
}

/**
 * The recall card. Before reveal a tap anywhere reveals; after reveal it can be dragged (motion + use-gesture):
 * right = Got it, left = Forgot, up = Fuzzy. It tilts with the drag, washes with the grade's colour and stamps it;
 * past ~96px (or a fast flick) it commits and flies off with the release velocity, otherwise it springs back.
 */
export const SwipeCard = forwardRef<SwipeHandle, {
  revealed: boolean; onReveal: () => void; onCommit: (g: Grade) => void; onArm?: (g: Grade | null) => void;
  enter: Enter; children: ReactNode; label: string;
}>(function SwipeCard({ revealed, onReveal, onCommit, onArm, enter, children, label }, ref) {
  const reduce = useReducedMotion();
  const x = useMotionValue(0);
  const y = useMotionValue(0);
  const rotate = useTransform(x, [-360, 0, 360], [-15, 0, 15]);
  const good = useIntent(x, y, "good");
  const forgot = useIntent(x, y, "forgot");
  const fuzzy = useIntent(x, y, "fuzzy");
  const committed = useRef(false);
  const armed = useRef<Grade | null>(null);
  const arm = (g: Grade | null) => {
    if (g === armed.current) return;
    armed.current = g;
    if (g) buzz(5);
    onArm?.(g);
  };
  useEffect(() => () => onArm?.(null), []); // eslint-disable-line react-hooks/exhaustive-deps

  const fling = (g: Grade, vx = 0, vy = 0) => {
    if (committed.current) return;
    committed.current = true;
    arm(g);
    buzz(g === "forgot" ? [10, 40, 10] : 14);
    if (reduce) { onCommit(g); return; }
    const w = window.innerWidth, h = window.innerHeight;
    let done = false;
    const finish = () => { if (!done) { done = true; onCommit(g); } };
    const fly = { type: "spring" as const, stiffness: 210, damping: 30 };
    if (g === "fuzzy") {
      animate(y, -h * 1.1, { ...fly, velocity: Math.min(vy, 0) * 1000, onUpdate: (v) => v < -h * 0.85 && finish(), onComplete: finish });
      animate(x, x.get() + vx * 120, fly);
    } else {
      const dir = g === "good" ? 1 : -1;
      animate(x, dir * w * 1.25, { ...fly, velocity: vx * 1000, onUpdate: (v) => Math.abs(v) > w * 0.95 && finish(), onComplete: finish });
      animate(y, y.get() + vy * 140 + 30, fly);
    }
    setTimeout(finish, 420); // never strand the session on a slow frame
  };
  useImperativeHandle(ref, () => ({ fling: (g) => fling(g) }));

  const bind = useDrag(({ first, last, movement: [mx, my], velocity: [vx, vy], direction: [dx, dy], event, cancel }) => {
    if (committed.current) return;
    if (first && (event.target as Element | null)?.closest?.("a, button")) { cancel(); return; }
    const ry = my > 0 ? 40 * (1 - Math.exp(-my / 80)) : my; // a little give downwards, none of it useful
    x.set(mx); y.set(ry);
    const it = dragIntent(mx, my);
    if (!last) { arm(it.strength >= 1 ? it.grade : null); return; }
    const g = swipeGrade(mx, my, vx * dx, vy * dy);
    if (g) fling(g, vx * dx, vy * dy);
    else { arm(null); animate(x, 0, SPRING_BACK); animate(y, 0, SPRING_BACK); }
  }, { enabled: revealed, filterTaps: true, pointer: { capture: true } });

  const initial = reduce || enter === "fresh" ? { opacity: 0, y: 14, scale: 0.985 }
    : enter === "deck" ? { opacity: 0.6, y: 14, scale: 0.95 }
    : enter === "fuzzy" ? { opacity: 0, y: -260 }
    : { opacity: 0, x: enter === "good" ? 320 : -320 }; // the tilt follows x

  return (
    <motion.div
      {...(bind() as unknown as HTMLMotionProps<"div">) /* use-gesture's React DOM handlers; motion types onDrag differently */}
      initial={initial}
      animate={{ opacity: 1, y: 0, x: 0, scale: 1 }}
      transition={{ duration: 0.34, ease: [0.22, 1, 0.36, 1] }}
      style={{ x, y, rotate }}
      aria-label={label}
      role={revealed ? undefined : "button"} tabIndex={revealed ? -1 : 0}
      onClick={() => { if (!revealed) onReveal(); }}
      onKeyDown={(e) => { if (!revealed && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onReveal(); } }}
      className={cn(
        "absolute inset-0 flex flex-col overflow-hidden rounded-[28px] border border-border bg-card shadow-float select-none will-change-transform dark:border-transparent",
        // short landscape screens: let the answer scroll vertically (left/right swipes and the buttons still grade)
        revealed ? "cursor-grab touch-none active:cursor-grabbing [@media(max-height:520px)]:touch-pan-y" : "cursor-pointer",
      )}>
      {/* colour wash + stamp for the grade the drag is heading to */}
      {(["good", "fuzzy", "forgot"] as Grade[]).map((g) => {
        const o = g === "good" ? good : g === "forgot" ? forgot : fuzzy;
        return <motion.div key={g} aria-hidden style={{ opacity: o }} data-wash className={cn("pointer-events-none absolute inset-0 [mask-image:linear-gradient(to_bottom,black,transparent_85%)]", GRADE_TONE[g].tint)} />;
      })}
      <Stamp g="good" o={good} className="top-[72px] left-6 -rotate-8" />
      <Stamp g="forgot" o={forgot} className="top-[72px] right-6 rotate-8" />
      <Stamp g="fuzzy" o={fuzzy} className="bottom-6 left-1/2 -translate-x-1/2" />
      <div className="relative z-[1] flex min-h-0 flex-1 flex-col">{children}</div>
    </motion.div>
  );
});

function Stamp({ g, o, className }: { g: Grade; o: MotionValue<number>; className: string }) {
  const scale = useTransform(o, [0, 1], [0.86, 1]);
  return (
    <motion.span aria-hidden style={{ opacity: o, scale }}
      className={cn("pointer-events-none absolute z-[2] rounded-lg px-3 py-1.5 font-display text-[15px] font-bold tracking-[0.02em] uppercase",
        GRADE_TONE[g].stamp, className)}>
      {GRADE_LABEL[g]}
    </motion.span>
  );
}
