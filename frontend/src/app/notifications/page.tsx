"use client";

import { ArrowRightLeft, CircleCheck, Inbox, RotateCcw, TriangleAlert, Wrench, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { PushToggle } from "@/components/push-toggle";
import { Empty, Loading, PageHeader } from "@/components/ui/page";
import { api } from "@/lib/api";
import { ago, when } from "@/lib/cases";
import { NOTICE, type Kind, type Notice, type NoticePage } from "@/lib/notifications";
import { useSession } from "@/lib/session";

const ICONS: Record<Kind, LucideIcon> = {
  submitted: Inbox,
  started: Wrench,
  resolved: CircleCheck,
  disputed: RotateCcw,
  assigned: ArrowRightLeft,
  escalated: TriangleAlert,
};

function Icon({ kind }: { kind: Kind }) {
  const Shape = ICONS[kind];
  return (
    <span aria-hidden="true" className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full bg-sunken">
      <Shape className={`h-4 w-4 ${kind === "resolved" ? "text-success" : "text-muted"}`} />
    </span>
  );
}

export default function Notifications() {
  const { auth } = useSession();
  const [cursor, setCursor] = useState("");
  const [pages, setPages] = useState<Record<string, NoticePage>>({});
  const [error, setError] = useState("");

  useEffect(() => {
    const query = cursor ? `?${new URLSearchParams({ cursor })}` : "";
    api<NoticePage>(auth, `/v1/notifications${query}`)
      .then((page) => setPages((current) => ({ ...current, [cursor]: page })))
      .catch((e: Error) => setError(e.message));
  }, [auth, cursor]);

  // Opening the case is what reads it. A failure only leaves it marked unread.
  function read(item: Notice) {
    if (!item.read_at) {
      api(auth, `/v1/notifications/${item.id}/read`, { method: "POST" }).catch(() => {});
    }
  }

  const loaded = Object.values(pages);
  const items = loaded.flatMap((page) => page.items).sort((a, b) => b.id - a.id);
  const next = pages[cursor]?.next_cursor;

  return (
    <main>
      <PageHeader title="Notifications">
        <PushToggle />
      </PageHeader>
      {error && <p role="alert">{error}</p>}
      {!loaded.length && !error && <Loading />}
      {loaded.length > 0 && !items.length && <Empty>Nothing yet.</Empty>}
      <ul className="cases">
        {items.map((item) => (
          <li key={item.id} className="linked flex items-center gap-3">
            {/* Unread is said in words for screen readers, and by weight and a dot on screen. */}
            <Icon kind={item.kind} />
            <div className="min-w-0 flex-1">
              <p className={`!my-0 ${item.read_at ? "text-muted" : "font-semibold"}`}>
                {!item.read_at && <span className="sr-only">Unread: </span>}
                {NOTICE[item.kind]}
              </p>
              <Link href={`/cases/${item.case_id}`} onClick={() => read(item)} className="stretch font-mono text-xs">
                {item.tracking_id}
              </Link>{" "}
              <small>
                ·{" "}
                <time dateTime={item.created_at} title={when(item.created_at)}>
                  {ago(item.created_at)}
                </time>
              </small>
            </div>
            <span aria-hidden="true" className={`h-2 w-2 flex-shrink-0 rounded-full ${item.read_at ? "" : "bg-accent"}`} />
          </li>
        ))}
      </ul>
      {next && <button onClick={() => setCursor(next)}>More</button>}
    </main>
  );
}
