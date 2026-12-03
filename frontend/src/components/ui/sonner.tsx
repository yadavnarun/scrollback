import { Toaster as Sonner, type ToasterProps } from "sonner"

/**
 * Toasts are inverted ink slips that sit just above the tab bar (`--toast-bottom`).
 * Call `toast("Saved")` / `toast("Couldn't save", { action: { label: "Retry", onClick } })` from "sonner".
 */
const Toaster = ({ ...props }: ToasterProps) => (
  <Sonner
    theme="system"
    position="bottom-center"
    offset={{ bottom: "var(--toast-bottom)" }}
    mobileOffset={{ bottom: "var(--toast-bottom)", left: "16px", right: "16px" }}
    gap={8}
    visibleToasts={3}
    toastOptions={{
      unstyled: true,
      classNames: {
        toast:
          "group/toast flex w-full items-center gap-3 rounded-2xl bg-foreground py-3 pr-2 pl-4 text-[14.5px] leading-5 font-medium text-background shadow-float sm:w-auto sm:max-w-[min(440px,calc(100vw-32px))] min-h-12",
        title: "font-medium",
        description: "text-background/70 text-[13px]",
        content: "flex-1 min-w-0",
        icon: "size-4 text-background/80",
        actionButton:
          "ml-auto h-9 shrink-0 rounded-[10px] px-3 text-[14px] font-semibold text-[color-mix(in_oklab,var(--primary)_72%,var(--background))] hover:bg-background/10 active:scale-[0.96] transition-transform",
        cancelButton: "h-9 shrink-0 rounded-[10px] px-3 text-background/70",
        error: "",
      },
    }}
    {...props}
  />
)

export { Toaster }
