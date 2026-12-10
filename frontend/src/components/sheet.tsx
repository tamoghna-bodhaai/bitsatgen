import { cn } from "@/lib/utils";

/** A tinted panel on the canvas, with an optional heading and an aside on the right. */
export function Sheet({
  title,
  aside,
  className,
  children,
  ...props
}: { title?: React.ReactNode; aside?: React.ReactNode } & React.ComponentProps<"section">) {
  return (
    <section className={cn("sheet p-5 sm:p-6", className)} {...props}>
      {(title || aside) && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          {title && <h2 className="text-[15px] font-semibold">{title}</h2>}
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

export function PageTitle({ children, sub, actions }: { children: React.ReactNode; sub?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="grid max-w-[46rem] gap-2">
        <h1 className="text-[1.625rem] leading-tight font-semibold tracking-[-0.02em] text-balance sm:text-[1.875rem]">{children}</h1>
        {sub && <div className="text-[15px] leading-relaxed text-muted-foreground">{sub}</div>}
      </div>
      {actions}
    </div>
  );
}

export function NotFound({ what, back }: { what: string; back: { href: string; label: string } }) {
  return (
    <div className="sheet mx-auto mt-16 grid max-w-md gap-3 p-10 text-center">
      <h1 className="text-xl font-semibold">This {what} doesn&rsquo;t exist</h1>
      <p className="text-muted-foreground">It may have been removed, or the link is wrong.</p>
      <a href={back.href} className="mx-auto text-sm font-medium text-primary underline-offset-4 hover:underline">
        {back.label}
      </a>
    </div>
  );
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-destructive/25 bg-destructive/5 px-4 py-3 text-sm">
      <span className="text-destructive">{message}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="ml-auto font-medium underline underline-offset-4">
          Try again
        </button>
      )}
    </div>
  );
}
