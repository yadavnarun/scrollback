import * as React from "react"
import { cn } from "@/lib/utils"

// forwardRef: callers focus it and Radix `asChild` needs a ref under React 18. No resize grabber: it grows with its content.
const Textarea = React.forwardRef<HTMLTextAreaElement, React.ComponentProps<"textarea">>(function Textarea({ className, ...props }, ref) {
  return (
    <textarea
      ref={ref}
      data-slot="textarea"
      className={cn(
        "flex field-sizing-content resize-none min-h-16 w-full rounded-xl border border-input bg-card px-3.5 py-3 text-base transition-[border-color,box-shadow] outline-none placeholder:text-subtle-foreground focus-visible:border-primary/70 focus-visible:ring-[3px] focus-visible:ring-primary/20 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive",
        className
      )}
      {...props}
    />
  )
})

export { Textarea }
