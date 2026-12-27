"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { PushToggle } from "@/components/push-toggle";
import { Empty, Loading, PageHeader } from "@/components/ui/page";
import { api } from "@/lib/api";
import { when } from "@/lib/cases";
import { NOTICE, type Notice, type NoticePage } from "@/lib/notifications";
import { useSession } from "@/lib/session";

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
          <li key={item.id} className="linked flex items-start gap-3">
            {/* Unread is said in words for screen readers, and by weight and a dot on screen. */}
            <span className={`mt-2 h-2 w-2 flex-shrink-0 rounded-full ${item.read_at ? "bg-line" : "bg-accent"}`} />
            <div className="min-w-0">
              <p className={`!my-0 ${item.read_at ? "text-muted" : "font-semibold"}`}>
                {!item.read_at && <span className="sr-only">Unread: </span>}
                {NOTICE[item.kind]}
              </p>
              <Link href={`/cases/${item.case_id}`} onClick={() => read(item)} className="stretch">
                {item.tracking_id}
              </Link>{" "}
              <small>· {when(item.created_at)}</small>
            </div>
          </li>
        ))}
      </ul>
      {next && <button onClick={() => setCursor(next)}>More</button>}
    </main>
  );
}
