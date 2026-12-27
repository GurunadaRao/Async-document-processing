"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { PushToggle } from "@/components/push-toggle";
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
      <p>
        <Link href="/">← Cases</Link>
      </p>
      <h1>Notifications</h1>
      <PushToggle />
      {error && <p role="alert">{error}</p>}
      {!loaded.length && !error && <p>Loading…</p>}
      {loaded.length > 0 && !items.length && <p>Nothing yet.</p>}
      <ul className="cases">
        {items.map((item) => (
          <li key={item.id}>
            <Link href={`/cases/${item.case_id}`} onClick={() => read(item)}>
              {item.tracking_id}
            </Link>{" "}
            · {item.read_at ? NOTICE[item.kind] : <strong>{NOTICE[item.kind]}</strong>}
            <br />
            <small>{when(item.created_at)}</small>
          </li>
        ))}
      </ul>
      {next && <button onClick={() => setCursor(next)}>More</button>}
    </main>
  );
}
