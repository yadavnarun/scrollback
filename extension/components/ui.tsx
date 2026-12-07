/** The handful of shared pieces the popup and options page use. */
import type { ButtonHTMLAttributes, ReactNode } from "react";

export function Mark({ className = "size-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 512 512" className={className} aria-hidden="true">
      <rect width="512" height="512" rx="128" fill="#f04d2d" />
      <path d="M349.5 340.4 A122 122 0 1 0 150.3 323.0" fill="none" stroke="#fcf9f5" strokeWidth="58" strokeLinecap="round" />
      <path d="M176.6 368.5 L87.9 338.8 L195.3 276.8 Z" fill="#fcf9f5" stroke="#fcf9f5" strokeWidth="22" strokeLinejoin="round" />
      <circle cx="256" cy="262" r="40" fill="#f6df6e" />
    </svg>
  );
}

export function Wordmark() {
  return (
    <span className="flex items-center gap-2">
      <Mark className="size-[22px]" />
      <span className="font-display text-[17px] font-semibold tracking-[-0.02em]">Scrollback</span>
    </span>
  );
}

type Variant = "primary" | "secondary" | "ghost";
const variants: Record<Variant, string> = {
  primary: "bg-primary text-primary-foreground hover:brightness-105 shadow-[0_1px_0_hsl(var(--shadow-color)/0.08)]",
  secondary: "bg-muted text-foreground hover:bg-input/70",
  ghost: "text-muted-foreground hover:bg-muted hover:text-foreground",
};

export function Button({ variant = "primary", className = "", children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      {...rest}
      className={`press inline-flex h-11 items-center justify-center gap-2 rounded-xl px-4 text-[15px] font-semibold
        disabled:pointer-events-none disabled:opacity-60 ${variants[variant]} ${className}`}
    >
      {children}
    </button>
  );
}

export const Spinner = () => (
  <svg viewBox="0 0 24 24" className="size-[18px] animate-spin" aria-hidden="true">
    <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeOpacity=".3" strokeWidth="3" />
    <path d="M21 12a9 9 0 0 0-9-9" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
  </svg>
);

const icon = (d: ReactNode, className = "size-[18px]") => (
  <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"
    strokeLinejoin="round" aria-hidden="true">{d}</svg>
);
export const GearIcon = () => icon(<>
  <path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z" />
  <circle cx="12" cy="12" r="3" /></>);
export const ArrowIcon = () => icon(<><path d="M7 17 17 7" /><path d="M7 7h10v10" /></>, "size-4");
export const AlertIcon = () => icon(<><circle cx="12" cy="12" r="10" /><path d="M12 8v4" /><path d="M12 16h.01" /></>, "size-[18px] shrink-0");
export const CheckIcon = () => icon(<path d="M20 6 9 17l-5-5" />, "size-4");
export const ClockIcon = () => icon(<><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>, "size-8");
export const XIcon = () => icon(<><path d="M18 6 6 18" /><path d="m6 6 12 12" /></>, "size-4");
