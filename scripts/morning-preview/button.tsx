// Adapted from shadcn/ui Button (see shadcn-LICENSE.txt).
import type { ComponentProps } from "react";
import { cva, type VariantProps } from "class-variance-authority";
const styles = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-lg text-sm font-medium whitespace-nowrap transition-colors disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: { default: "primary", outline: "outline-btn", ghost: "ghost" },
      size: { default: "h-9 px-3", icon: "size-9" },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);
export function Button({
  variant,
  size,
  className,
  ...props
}: ComponentProps<"button"> & VariantProps<typeof styles>) {
  return <button type="button" className={styles({ variant, size, className })} {...props} />;
}
