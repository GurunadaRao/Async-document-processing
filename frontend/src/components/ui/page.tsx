import { Inbox } from "lucide-react";
import type { ReactNode } from "react";

/** The title row every screen starts with. */
export function PageHeader({ title, about, children }: { title: ReactNode; about?: ReactNode; children?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h1>{title}</h1>
        {about && <p className="!mb-0 !mt-1 text-muted">{about}</p>}
      </div>
      {children}
    </header>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div role="status" className="my-4 flex flex-col gap-3">
      <span className="sr-only">Loading…</span>
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className="h-20 rounded-xl border border-line bg-surface motion-safe:animate-pulse" />
      ))}
    </div>
  );
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="my-4 flex flex-col items-center gap-3 rounded-xl border border-dashed border-line-strong px-4 py-10 text-center">
      <Inbox aria-hidden="true" className="h-6 w-6 text-muted" />
      <p className="!my-0 text-muted">{children}</p>
      {action}
    </div>
  );
}
