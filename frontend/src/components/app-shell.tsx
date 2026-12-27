"use client";

import type { Auth } from "firebase/auth";
import { motion } from "framer-motion";
import {
  Bell,
  ClipboardCheck,
  FileText,
  LayoutDashboard,
  ListChecks,
  LogOut,
  NotebookPen,
  ShieldCheck,
  SquarePen,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { ThemeToggle } from "@/components/theme-toggle";
import { Sidebar, SidebarBody, SidebarLink, useSidebar } from "@/components/ui/sidebar";
import { api } from "@/lib/api";
import type { NoticePage } from "@/lib/notifications";
import { leave } from "@/lib/push";
import { CASES_LABEL, ROLE_LABEL, type Me, type Section } from "@/lib/sections";
import { cn } from "@/lib/utils";

const NAV: Record<Section, { label: string; href: string; icon: LucideIcon }> = {
  dashboard: { label: "Dashboard", href: "/", icon: LayoutDashboard },
  cases: { label: "Cases", href: "/cases", icon: ListChecks },
  new_case: { label: "New complaint", href: "/cases/new", icon: SquarePen },
  approvals: { label: "Answers to approve", href: "/cases/approvals", icon: ClipboardCheck },
  escalations: { label: "Escalations", href: "/cases/escalations", icon: TriangleAlert },
  documents: { label: "Documents", href: "/documents", icon: FileText },
  precedents: { label: "Officer notes", href: "/documents/notes", icon: NotebookPen },
  notifications: { label: "Notifications", href: "/notifications", icon: Bell },
  authenticator: { label: "Authenticator app", href: "/authenticator", icon: ShieldCheck },
};
// Screens that only some roles have. The API refuses their data to anyone else in any case.
const RESTRICTED: Section[] = ["approvals", "escalations", "documents", "precedents"];
const EVERY_MS = 60_000;
const ICON = "h-5 w-5 flex-shrink-0 text-muted";

/** The unread count, refreshed on each page and once a minute. */
function useUnread(auth: Auth, path: string) {
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    let stopped = false;
    const load = () =>
      api<NoticePage>(auth, "/v1/notifications?limit=1")
        .then((page) => !stopped && setUnread(page.unread))
        .catch(() => {}); // the count is a convenience; the page itself reports errors
    load();
    const timer = setInterval(load, EVERY_MS);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [auth, path]);
  return unread;
}

export function AppShell({ auth, me, children }: { auth: Auth; me: Me; children: ReactNode }) {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const unread = useUnread(auth, path);
  const refused = RESTRICTED.some((s) => NAV[s].href === path && !me.sections.includes(s));
  // A case page belongs to the case list.
  const current = Object.values(NAV).some((item) => item.href === path)
    ? path
    : path.startsWith("/cases/")
      ? "/cases"
      : path;

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <Sidebar open={open} setOpen={setOpen}>
        <SidebarBody className="justify-between gap-10 md:sticky md:top-0 md:h-screen">
          <div className="flex flex-1 flex-col overflow-y-auto overflow-x-hidden">
            <Brand />
            <nav className="mt-6 flex flex-col gap-1">
              {me.sections.map((section) => {
                const { href, icon: Icon } = NAV[section];
                const label = section === "cases" ? CASES_LABEL[me.scope] : NAV[section].label;
                const badge = section === "notifications" && unread > 0;
                return (
                  <SidebarLink
                    key={section}
                    link={{
                      href,
                      label: badge ? `${label} (${unread})` : label,
                      icon: (
                        <span className="relative">
                          <Icon className={cn(ICON, current === href && "text-accent")} />
                          {badge && <span className="absolute -right-1 -top-1 h-2 w-2 rounded-full bg-accent" />}
                        </span>
                      ),
                    }}
                    aria-current={current === href ? "page" : undefined}
                    className={cn(current === href ? "bg-sunken font-medium" : "hover:bg-sunken")}
                    onClick={() => setOpen(false)}
                  />
                );
              })}
            </nav>
          </div>
          <Account auth={auth} me={me} />
        </SidebarBody>
      </Sidebar>
      <div className="min-w-0 flex-1 px-4 py-6 md:px-10 md:py-8">
        {refused ? (
          <main>
            <h1>Not allowed</h1>
            <p>Your role does not have this page.</p>
          </main>
        ) : (
          children
        )}
      </div>
    </div>
  );
}

function Brand() {
  const { open } = useSidebar();
  return (
    <div className="hidden items-center gap-3 px-1 py-1 md:flex">
      <span className="h-5 w-6 flex-shrink-0 rounded-bl-sm rounded-br-lg rounded-tl-lg rounded-tr-sm bg-accent" />
      {open && (
        <motion.span initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="whitespace-pre font-semibold">
          NagarSethu
        </motion.span>
      )}
    </div>
  );
}

function Account({ auth, me }: { auth: Auth; me: Me }) {
  const { open } = useSidebar();
  const who = me.email ?? me.uid;
  return (
    <div className="flex flex-col gap-2 border-t border-line pt-3">
      <div className="flex items-center gap-3">
        <span className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full bg-ink text-xs font-semibold uppercase text-surface">
          {who.slice(0, 2)}
        </span>
        {open && (
          <span className="min-w-0 text-xs leading-tight">
            <span className="block truncate">{who}</span>
            <span className="block text-muted">
              {ROLE_LABEL[me.role]}
              {me.department && ` · ${me.department}`}
            </span>
          </span>
        )}
      </div>
      <ThemeToggle label={open} />
      <button
        type="button"
        aria-label="Sign out"
        title="Sign out"
        className="flex items-center gap-3 border-0 bg-transparent px-1.5 py-2 text-sm font-normal"
        onClick={() => leave(auth)}
      >
        <LogOut className={ICON} />
        {open && <span className="whitespace-pre">Sign out</span>}
      </button>
    </div>
  );
}
