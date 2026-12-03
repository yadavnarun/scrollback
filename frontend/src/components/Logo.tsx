import { cn } from "@/lib/utils";

/** The app mark: coral tile, cream counter-clockwise "scroll back" loop, marker-yellow dot (src/brand/mark.svg).
 *  Brand colours are fixed (not theme tokens) so the mark is identical everywhere. */
export function Mark({ className, title }: { className?: string; title?: string }) {
  return (
    <svg viewBox="0 0 512 512" className={cn("size-7 shrink-0", className)} role={title ? "img" : undefined}
      aria-hidden={title ? undefined : true} aria-label={title}>
      <rect width="512" height="512" rx="128" fill="#f04d2d" />
      <path d="M349.5 340.4 A122 122 0 1 0 150.3 323.0" fill="none" stroke="#fcf9f5" strokeWidth="58" strokeLinecap="round" />
      <path d="M176.6 368.5 L87.9 338.8 L195.3 276.8 Z" fill="#fcf9f5" stroke="#fcf9f5" strokeWidth="22" strokeLinejoin="round" />
      <circle cx="256" cy="262" r="40" fill="#f6df6e" />
    </svg>
  );
}

/** "scrollback" set in Funnel Display: lowercase, tight tracking. Size it with a text-* class on the parent. */
export function Wordmark({ className }: { className?: string }) {
  return <span className={cn("font-display font-[680] lowercase leading-none tracking-[-0.05em]", className)}>scrollback</span>;
}

/** Mark + wordmark lockup. `size="sm"` for chrome (rail, top bars), `"lg"` for Login / splash. */
export function Logo({ size = "sm", className }: { size?: "sm" | "lg"; className?: string }) {
  return (
    <span className={cn("inline-flex items-center text-foreground", size === "lg" ? "gap-3" : "gap-2", className)} aria-label="Scrollback" role="img">
      <Mark className={size === "lg" ? "size-12 rounded-[14px]" : "size-7"} />
      <Wordmark className={size === "lg" ? "text-[2.5rem]" : "text-[1.375rem]"} />
    </span>
  );
}
