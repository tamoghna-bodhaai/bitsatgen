import { cn } from "@/lib/utils";

/** An opaque sheet on the graph-paper canvas, with an optional serif heading. */
export function Sheet({
  title,
  aside,
  className,
  children,
  ...props
}: { title?: React.ReactNode; aside?: React.ReactNode } & React.ComponentProps<"section">) {
  return (
    <section className={cn("sheet p-4 sm:p-6", className)} {...props}>
      {(title || aside) && (
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          {title && <h2 className="font-serif text-lg font-medium tracking-tight">{title}</h2>}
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
      <div className="grid max-w-3xl gap-2">
        <h1 className="font-serif text-3xl font-medium tracking-tight text-balance sm:text-[2rem]">{children}</h1>
        {sub && <div className="text-muted-foreground">{sub}</div>}
      </div>
      {actions}
    </div>
  );
}

export function NotFound({ what, back }: { what: string; back: { href: string; label: string } }) {
  return (
    <div className="sheet mx-auto mt-12 grid max-w-md gap-3 p-8 text-center">
      <h1 className="font-serif text-2xl font-medium">This {what} doesn&rsquo;t exist</h1>
      <p className="text-muted-foreground">It may have been removed, or the link is wrong.</p>
      <a href={back.href} className="mx-auto text-sm font-medium underline underline-offset-4">
        {back.label}
      </a>
    </div>
  );
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-sm border border-destructive/50 bg-card px-4 py-3 text-sm">
      <span className="text-destructive">{message}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="ml-auto font-medium underline underline-offset-4">
          Try again
        </button>
      )}
    </div>
  );
}
