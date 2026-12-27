"use client";

import { useEffect, useState } from "react";
import { Retire } from "@/components/retire";
import { DocumentBadge } from "@/components/ui/badge";
import { Empty, Loading, PageHeader } from "@/components/ui/page";
import { api } from "@/lib/api";
import { when } from "@/lib/cases";
import type { DocumentStatus as Status } from "@/lib/documents";
import { useSession } from "@/lib/session";

type Precedent = { id: string; department: string; note: string; status: Status; created_at: string };
type PrecedentPage = { items: Precedent[]; next_cursor: string | null };

/** Notes officers wrote after resolving cases. Search uses them like documents. */
export default function OfficerNotes() {
  const { auth } = useSession();
  const [cursor, setCursor] = useState("");
  const [pages, setPages] = useState<Record<string, PrecedentPage>>({});
  const [error, setError] = useState("");

  useEffect(() => {
    const query = cursor ? `?${new URLSearchParams({ cursor })}` : "";
    api<PrecedentPage>(auth, `/v1/admin/precedents${query}`)
      .then((page) => setPages((current) => ({ ...current, [cursor]: page })))
      .catch((e: Error) => setError(e.message));
  }, [auth, cursor]);

  async function retire(id: string) {
    setError("");
    try {
      const changed = await api<Precedent>(auth, `/v1/admin/precedents/${encodeURIComponent(id)}/retire`, {
        method: "POST",
      });
      setPages((current) =>
        Object.fromEntries(
          Object.entries(current).map(([key, page]) => [
            key,
            { ...page, items: page.items.map((item) => (item.id === changed.id ? changed : item)) },
          ]),
        ),
      );
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const loaded = Object.values(pages);
  const items = loaded.flatMap((page) => page.items);
  const next = pages[cursor]?.next_cursor;

  return (
    <main>
      <PageHeader title="Officer notes" about="What officers recorded after resolving cases. Search uses these like documents." />
      {error && <p role="alert">{error}</p>}
      {!loaded.length && !error && <Loading />}
      {loaded.length > 0 && !items.length && <Empty>No precedent notes yet.</Empty>}
      <ul className="cases">
        {items.map((item) => (
          <li key={item.id}>
            <div className="flex flex-wrap items-center gap-2">
              <strong className="mr-auto">{item.department}</strong>
              <small>{when(item.created_at)}</small>
              <DocumentBadge status={item.status} />
            </div>
            <p className="text">{item.note}</p>
            {item.status !== "retired" && <Retire onConfirm={() => retire(item.id)} />}
          </li>
        ))}
      </ul>
      {next && <button onClick={() => setCursor(next)}>More</button>}
    </main>
  );
}
