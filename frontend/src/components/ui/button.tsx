import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"
import { Slot } from "radix-ui"

/** Scrollback buttons: 44px touch targets, tactile press, coral only for the one primary action. */
const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-xl text-[15px] font-semibold tracking-[-0.005em] whitespace-nowrap select-none transition-[transform,background-color,color,box-shadow,opacity] duration-150 ease-out-quint outline-none active:scale-[0.97] focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-45 aria-invalid:ring-destructive/20 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-[18px]",
  {
    variants: {
      variant: {
        // `cta-primary` marks the screen's coral action (the <Fab> goes quiet while one is in view)
        default: "cta-primary bg-primary text-primary-foreground shadow-[inset_0_1px_0_rgb(255_255_255/0.18)] hover:bg-primary/92 active:bg-primary/88",
        secondary: "bg-secondary text-secondary-foreground hover:bg-secondary/70 active:bg-muted",
        outline: "border border-border bg-transparent hover:bg-muted active:bg-muted",
        ghost: "text-muted-foreground hover:bg-muted hover:text-foreground active:bg-muted",
        /** for remembering: add to Recall, star a key point */
        marker: "bg-marker text-marker-foreground hover:bg-marker/90",
        /** inverted ink — a strong non-brand action (e.g. a selected filter, "Used it") */
        ink: "bg-foreground text-background hover:bg-foreground/90",
        destructive: "bg-destructive/10 text-destructive hover:bg-destructive/15 focus-visible:ring-destructive/25",
        link: "h-auto px-0 text-brand-ink underline-offset-4 hover:underline active:scale-100",
      },
      size: {
        default: "h-11 px-[18px] has-[>svg]:px-4",
        // sm / xs look small but keep a 44px hit area (an invisible ::after), per DESIGN.md
        sm: "h-9 gap-1.5 rounded-[10px] px-3.5 text-sm has-[>svg]:px-3 relative after:absolute after:inset-x-0 after:content-[''] after:-inset-y-1",
        xs: "h-7 gap-1 rounded-lg px-2.5 text-[13px] [&_svg:not([class*='size-'])]:size-3.5 relative after:absolute after:inset-x-0 after:content-[''] after:-inset-y-2",
        lg: "h-[52px] rounded-2xl px-6 text-base",
        icon: "size-11 rounded-full [&_svg:not([class*='size-'])]:size-[22px]",
        "icon-sm": "size-9 rounded-full relative after:absolute after:-inset-1 after:content-['']",
        "icon-xs": "size-7 rounded-full [&_svg:not([class*='size-'])]:size-3.5 relative after:absolute after:-inset-2 after:content-['']",
        "icon-lg": "size-14 rounded-[20px] [&_svg:not([class*='size-'])]:size-[26px]",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  }
)

// forwardRef: lets Radix triggers (`<TooltipTrigger asChild><Button/>`) attach their ref under React 18.
const Button = React.forwardRef<HTMLButtonElement, React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean }>(function Button({
  className,
  variant = "default",
  size = "default",
  asChild = false,
  ...props
}, ref) {
  const Comp = asChild ? Slot.Root : "button"
  return (
    <Comp
      ref={ref}
      data-slot="button"
      data-variant={variant}
      data-size={size}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
})

export { Button, buttonVariants }
