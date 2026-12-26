"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { api, upload } from "@/lib/api";
import { when } from "@/lib/cases";
import { useSession } from "@/lib/session";

type Status = "queued" | "processing" | "ready" | "failed" | "retired";
type Item = {
  id: string;
  filename: string;
  status: Status;
  error: string | null;
  size_bytes: number;
  replaces_id: string | null;
  created_at: string;
};
type Page = { items: Item[]; next_cursor: string | null };
type Passage = { position: number; page: number | null; text: string };

const LABEL: Record<Status, string> = {
  queued: "Waiting to be read",
  processing: "Being read",
  ready: "Live",
  failed: "Failed",
  retired: "Retired",
};
const MAX_BYTES = 10 * 1024 * 1024; // the server enforces this; checking here saves the upload

function size(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.ceil(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** The server decides who may see this: anyone but an admin gets "not allowed". */
export default function Documents() {
  const [version, setVersion] = useState(0);
  const changed = () => setVersion((n) => n + 1);

  return (
    <main>
      <p>
        <Link href="/">← Cases</Link>
      </p>
      <h1>Documents</h1>
      <Upload label="Upload a PDF or DOCX file, up to 10 MB" button="Upload" onDone={changed} />
      {/* A change starts the list again. */}
      <DocumentList key={version} onChange={changed} />
      <Precedents />
    </main>
  );
}

function Upload(props: { label: string; button: string; replaces?: string; onDone: () => void }) {
  const { auth } = useSession();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get("file") as File;
    if (file.size > MAX_BYTES) return setError("The file is over 10 MB.");
    setBusy(true);
    setError("");
    try {
      const upload_id = await upload(auth, "/v1/admin/documents/uploads", file);
      await api(auth, "/v1/admin/documents", {
        method: "POST",
        body: JSON.stringify({ upload_id, filename: file.name, replaces_id: props.replaces ?? null }),
      });
      form.reset();
      props.onDone();
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <form onSubmit={send}>
      <label>
        {props.label}
        <input type="file" name="file" accept=".pdf,.docx" required />
      </label>
      {error && <p role="alert">{error}</p>}
      <button disabled={busy}>{busy ? "Uploading…" : props.button}</button>
    </form>
  );
}

function DocumentList({ onChange }: { onChange: () => void }) {
  const { auth } = useSession();
  const [cursor, setCursor] = useState("");
  const [pages, setPages] = useState<Record<string, Page>>({});
  const [error, setError] = useState("");

  useEffect(() => {
    const query = cursor ? `?${new URLSearchParams({ cursor })}` : "";
    api<Page>(auth, `/v1/admin/documents${query}`)
      .then((page) => setPages((current) => ({ ...current, [cursor]: page })))
      .catch((e: Error) => setError(e.message));
  }, [auth, cursor]);

  async function change(id: string, action: "retire" | "retry") {
    setError("");
    try {
      await api(auth, `/v1/admin/documents/${encodeURIComponent(id)}/${action}`, { method: "POST" });
      onChange();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const loaded = Object.values(pages);
  const items = loaded.flatMap((page) => page.items);
  const next = pages[cursor]?.next_cursor;
  const names = new Map(items.map((item) => [item.id, item.filename]));

  return (
    <>
      {error && <p role="alert">{error}</p>}
      {!loaded.length && !error && <p>Loading…</p>}
      {loaded.length > 0 && !items.length && <p>No documents yet.</p>}
      <ul className="cases">
        {items.map((item) => (
          <li key={item.id}>
            <strong>{item.filename}</strong> · {LABEL[item.status]} ·{" "}
            {size(item.size_bytes)} · {when(item.created_at)}
            {item.replaces_id && <> · replaces {names.get(item.replaces_id) ?? "an older document"}</>}
            {item.error && <> · {item.error}</>}
            {item.status === "ready" && <Preview id={item.id} />}
            {item.status === "failed" && <button onClick={() => change(item.id, "retry")}>Try again</button>}
            {item.status !== "retired" && <Retire onConfirm={() => change(item.id, "retire")} />}
            {item.status === "ready" && (
              <Upload
                label="Newer version. This one stays live until the new one has been read."
                button="Replace"
                replaces={item.id}
                onDone={onChange}
              />
            )}
          </li>
        ))}
      </ul>
      {next && <button onClick={() => setCursor(next)}>More</button>}
    </>
  );
}

type Precedent = { id: string; department: string; note: string; status: Status; created_at: string };
type PrecedentPage = { items: Precedent[]; next_cursor: string | null };

/** Notes officers wrote after resolving cases. Search uses them like documents. */
function Precedents() {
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
    <>
      <h2>Precedent notes</h2>
      {error && <p role="alert">{error}</p>}
      {loaded.length > 0 && !items.length && <p>No precedent notes yet.</p>}
      <ul className="cases">
        {items.map((item) => (
          <li key={item.id}>
            <strong>{item.department}</strong> · {LABEL[item.status]} · {when(item.created_at)}
            <p className="text">{item.note}</p>
            {item.status !== "retired" && <Retire onConfirm={() => retire(item.id)} />}
          </li>
        ))}
      </ul>
      {next && <button onClick={() => setCursor(next)}>More</button>}
    </>
  );
}

/** The text as search sees it, fetched only when asked for. */
function Preview({ id }: { id: string }) {
  const { auth } = useSession();
  const [passages, setPassages] = useState<Passage[] | null>(null);
  const [error, setError] = useState("");

  function show() {
    setError("");
    api<{ passages: Passage[] }>(auth, `/v1/admin/documents/${encodeURIComponent(id)}`)
      .then((body) => setPassages(body.passages))
      .catch((e: Error) => setError(e.message));
  }

  return (
    <div>
      <button onClick={() => (passages ? setPassages(null) : show())}>
        {passages ? "Hide text" : "Show text"}
      </button>
      {error && <p role="alert">{error}</p>}
      {passages?.map((passage) => (
        <article key={passage.position}>
          <small>
            Passage {passage.position + 1}
            {passage.page !== null && ` · page ${passage.page}`}
          </small>
          <p className="text">{passage.text}</p>
        </article>
      ))}
    </div>
  );
}

/** Retiring cannot be undone, so it takes two clicks. */
function Retire({ onConfirm }: { onConfirm: () => void }) {
  const [asked, setAsked] = useState(false);
  return (
    <p>
      {asked ? (
        <>
          <button onClick={onConfirm}>Confirm retire</button>{" "}
          <button onClick={() => setAsked(false)}>Keep</button>
        </>
      ) : (
        <button onClick={() => setAsked(true)}>Retire</button>
      )}
    </p>
  );
}
