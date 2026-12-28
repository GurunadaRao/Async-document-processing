"use client";

import { FileUp } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Retire } from "@/components/retire";
import { DocumentBadge } from "@/components/ui/badge";
import { Empty, Loading, PageHeader } from "@/components/ui/page";
import { api, upload } from "@/lib/api";
import { when } from "@/lib/cases";
import type { DocumentStatus as Status } from "@/lib/documents";
import { useSession } from "@/lib/session";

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
      <PageHeader title="Documents" about="The official documents that search and draft answers are built from." />
      <div className="card">
        <Upload label="Upload a PDF or DOCX file, up to 10 MB" button="Upload" onDone={changed} />
      </div>
      {/* A change starts the list again. */}
      <DocumentList key={version} onChange={changed} />
    </main>
  );
}

function Upload(props: { label: string; button: string; replaces?: string; onDone: () => void }) {
  const { auth } = useSession();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [name, setName] = useState("");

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
      setName("");
      props.onDone();
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <form onSubmit={send}>
      <p className="!mt-0 font-medium">{props.label}</p>
      <label className="choice !mb-3 !flex w-full !border-dashed !py-6">
        <input
          type="file"
          name="file"
          accept=".pdf,.docx"
          required
          className="sr-only"
          onChange={(e) => setName(e.target.files?.[0]?.name ?? "")}
        />
        <FileUp aria-hidden="true" className="h-5 w-5" />
        {name || "Choose a file"}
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
      {!loaded.length && !error && <Loading />}
      {loaded.length > 0 && !items.length && <Empty>No documents yet.</Empty>}
      <ul className="cases">
        {items.map((item) => (
          <li key={item.id}>
            <div className="flex flex-wrap items-center gap-2">
              <strong className="mr-auto">{item.filename}</strong>
              <DocumentBadge status={item.status} />
            </div>
            <small>
              {size(item.size_bytes)} · {when(item.created_at)}
              {item.replaces_id && <> · replaces {names.get(item.replaces_id) ?? "an older document"}</>}
            </small>
            {item.error && <p role="alert">{item.error}</p>}
            <div className="mt-3 flex flex-wrap items-start gap-2">
              {item.status === "ready" && <Preview id={item.id} />}
              {item.status === "failed" && <button onClick={() => change(item.id, "retry")}>Try again</button>}
              {item.status !== "retired" && <Retire onConfirm={() => change(item.id, "retire")} />}
            </div>
            {item.status === "ready" && (
              <details className="mt-3">
                <summary className="text-muted">Replace with a newer version</summary>
                <div className="mt-3">
                  <Upload
                    label="Newer version. This one stays live until the new one has been read."
                    button="Replace"
                    replaces={item.id}
                    onDone={onChange}
                  />
                </div>
              </details>
            )}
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
    <div className="contents">
      <button onClick={() => (passages ? setPassages(null) : show())}>
        {passages ? "Hide text" : "Show text"}
      </button>
      {error && <p role="alert">{error}</p>}
      {passages && (
        <div className="order-last max-h-96 basis-full overflow-y-auto rounded-lg bg-sunken px-4 py-2">
          {passages.map((passage) => (
            <article key={passage.position} className="my-3">
              <small>
                Passage {passage.position + 1}
                {passage.page !== null && ` · page ${passage.page}`}
              </small>
              <p className="text !mt-1">{passage.text}</p>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
