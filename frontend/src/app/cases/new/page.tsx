"use client";

import { Camera, CircleHelp, MapPin, TriangleAlert, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent, type ReactNode } from "react";
import { PageHeader } from "@/components/ui/page";
import { api, ApiError, upload } from "@/lib/api";
import { departmentLabel, type CitizenCase } from "@/lib/cases";
import { useSession } from "@/lib/session";

const MAX_PHOTO_BYTES = 8 * 1024 * 1024; // the server enforces this; checking here saves the upload
const MAX_DESCRIPTION = 4000;
const TYPES = [
  { value: "problem", label: "Problem", icon: TriangleAlert },
  { value: "question", label: "Question", icon: CircleHelp },
];

export default function NewCase() {
  const { auth } = useSession();
  const router = useRouter();
  // This page is only drawn in the browser, after sign-in, so the address can be read at once.
  const [type, setType] = useState(() =>
    new URLSearchParams(window.location.search).get("type") === "question" ? "question" : "problem",
  );
  const [departments, setDepartments] = useState<string[]>([]);
  const [place, setPlace] = useState<{ latitude: number; longitude: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [preview, setPreview] = useState("");
  const [length, setLength] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [joined, setJoined] = useState<CitizenCase | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  // Sending the same key again cannot make a second case. An edit makes a new one.
  const key = useRef("");
  const photoInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api<{ items: string[] }>(auth, "/v1/departments")
      .then((body) => setDepartments([...body.items, "Unassigned"]))
      .catch((e: Error) => setError(e.message));
  }, [auth]);

  function locate() {
    setError("");
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        key.current = "";
        setPlace({ latitude: coords.latitude, longitude: coords.longitude });
        setLocating(false);
      },
      () => {
        setError("Your location is not available.");
        setLocating(false);
      },
    );
  }

  function clearPhoto() {
    key.current = "";
    if (photoInput.current) photoInput.current.value = "";
    setPreview("");
  }

  function pickPhoto(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    setError("");
    if (!file) return setPreview("");
    if (file.size > MAX_PHOTO_BYTES) {
      clearPhoto();
      return setError("The photo is over 8 MB.");
    }
    // A data address: the security policy does not allow blob images.
    const reader = new FileReader();
    reader.onload = () => setPreview(String(reader.result));
    reader.readAsDataURL(file);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const photo = data.get("photo") as File;
    data.delete("photo");
    const form = Object.fromEntries(data);
    key.current ||= crypto.randomUUID();
    setBusy(true);
    setError("");
    setFields({});
    try {
      const photo_upload_id = photo.size
        ? await upload(auth, "/v1/uploads/photos", photo, { content_type: photo.type })
        : null;
      const created = await api<CitizenCase & { merged: boolean }>(auth, "/v1/cases", {
        method: "POST",
        headers: { "Idempotency-Key": key.current },
        body: JSON.stringify({ ...form, ...place, photo_upload_id }),
      });
      if (created.merged) setJoined(created);
      else router.push(`/cases/${created.id}?new=1`);
    } catch (e) {
      setError((e as Error).message);
      if (e instanceof ApiError) setFields(e.fields);
      setBusy(false);
    }
  }

  const problem = (name: string) => fields[name] && <small role="alert">{fields[name]}</small>;

  if (joined) {
    return (
      <main className="!max-w-2xl">
        <PageHeader title="Already reported" />
        <div className="card">
          <p>
            Your report was added to an open case about the same thing, <strong>{joined.tracking_id}</strong>. You will
            see its resolution.
          </p>
          <p>
            <Link href={`/cases/${joined.id}`} className="btn">
              Open the case
            </Link>
          </p>
        </div>
      </main>
    );
  }

  const asking = type === "question";

  return (
    <main className="!max-w-2xl">
      <PageHeader
        title={asking ? "Ask a question" : "Report a problem"}
        about="You get a tracking number as soon as you send it."
      />
      <form className="flex flex-col gap-4" onSubmit={submit} onChange={() => (key.current = "")}>
        <Section title={asking ? "Your question" : "What is wrong?"}>
          <div className="mb-4 grid grid-cols-2 gap-2">
            {TYPES.map(({ value, label, icon: Icon }) => (
              <label key={value} className="choice">
                <input
                  type="radio"
                  name="type"
                  value={value}
                  checked={type === value}
                  onChange={() => setType(value)}
                  className="sr-only"
                />
                <Icon className="h-4 w-4" />
                {label}
              </label>
            ))}
          </div>
          <label>
            Description
            <textarea
              name="description"
              required
              minLength={3}
              maxLength={MAX_DESCRIPTION}
              rows={5}
              placeholder={asking ? "What do you want to know?" : "What happened, where exactly, and since when?"}
              onChange={(e) => setLength(e.target.value.length)}
            />
            <small className="block text-right tabular-nums">
              {length} / {MAX_DESCRIPTION}
            </small>
            {problem("description")}
          </label>
          <fieldset>
            <legend className="mb-2 font-medium">Department</legend>
            <div className="flex flex-wrap gap-2">
              {departments.map((name) => (
                <label key={name} className="choice">
                  <input type="radio" name="department" value={name} required className="sr-only" />
                  {departmentLabel(name)}
                </label>
              ))}
            </div>
            {problem("department")}
          </fieldset>
        </Section>

        <Section title="Where is it?">
          <label>
            Ward
            <input name="ward" required maxLength={64} placeholder="For example, Ward 12" />
            {problem("ward")}
          </label>
          {place ? (
            <p className="!my-0 flex flex-wrap items-center gap-2 rounded-lg bg-sunken px-3 py-2">
              <MapPin className="h-4 w-4 text-success" />
              <span className="mr-auto">
                Location added{" "}
                <small className="tabular-nums">
                  {place.latitude.toFixed(5)}, {place.longitude.toFixed(5)}
                </small>
              </span>
              <button
                type="button"
                onClick={() => {
                  key.current = "";
                  setPlace(null);
                }}
              >
                Remove
              </button>
            </p>
          ) : (
            <button type="button" className="flex items-center gap-2" disabled={locating} onClick={locate}>
              <MapPin className="h-4 w-4" />
              {locating ? "Finding you…" : "Add my location"}
            </button>
          )}
        </Section>

        <Section title="Photo" note="Optional, up to 8 MB. Its location data is removed.">
          {preview && (
            <div className="relative mb-3 w-fit">
              {/* eslint-disable-next-line @next/next/no-img-element -- a local preview, nothing to optimise */}
              <img src={preview} alt="The photo you chose" className="max-h-56 rounded-lg border border-line" />
              <button
                type="button"
                aria-label="Remove photo"
                title="Remove photo"
                className="absolute right-2 top-2 !px-2"
                onClick={clearPhoto}
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          )}
          <label className="choice !flex w-full !border-dashed !py-6">
            <input
              ref={photoInput}
              type="file"
              name="photo"
              accept="image/jpeg,image/png,image/webp"
              className="sr-only"
              onChange={pickPhoto}
            />
            <Camera className="h-5 w-5" />
            {preview ? "Choose a different photo" : "Add a photo"}
          </label>
        </Section>

        {error && (
          <p role="alert" className="!my-0">
            {error}
          </p>
        )}
        <div className="flex justify-end">
          <button disabled={busy} className="w-full sm:w-auto">
            {busy ? "Sending…" : asking ? "Send question" : "Send report"}
          </button>
        </div>
      </form>
    </main>
  );
}

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="card">
      <h2 className="!mb-3">{title}</h2>
      {note && <p className="!-mt-2 text-muted">{note}</p>}
      {children}
    </section>
  );
}
