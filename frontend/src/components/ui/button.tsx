import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

const variants = {
  default: "border-transparent bg-primary text-white hover:bg-primary-hover",
  outline: "border-line-strong bg-surface text-ink hover:bg-tint",
  destructive: "border-red-300 bg-red-50 text-red-800 hover:bg-red-100",
  ghost: "border-transparent text-muted hover:bg-tint hover:text-ink",
};

const sizes = {
  default: "min-h-10 px-4",
  sm: "min-h-9 px-3",
  icon: "size-10",
};

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: keyof typeof variants;
  size?: keyof typeof sizes;
};

export function Button({ className, variant = "default", size = "default", type = "button", ...props }: ButtonProps) {
  return <button type={type} className={cn(
    "inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-md border text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-surface disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0",
    variants[variant], sizes[size], className,
  )} {...props} />;
}
