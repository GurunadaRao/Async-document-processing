"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { PageHeader } from "@/components/ui/page";
import { api, ApiError, upload } from "@/lib/api";
import { departmentLabel, type CitizenCase } from "@/lib/cases";
import { useSession } from "@/lib/session";

const MAX_PHOTO_BYTES = 8 * 1024 * 1024; // the server enforces this; checking here saves the upload

export default function NewCase() {
  const { auth } = useSession();
  const router = useRouter();
  const [departments, setDepartments] = useState<string[]>([]);
  const [place, setPlace] = useState<{ latitude: number; longitude: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [joined, setJoined] = useState<CitizenCase | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  // Sending the same key again cannot make a second case. An edit makes a new one.
  const key = useRef("");

  useEffect(() => {
    api<{ items: string[] }>(auth, "/v1/departments")
      .then((body) => setDepartments([...body.items, "Unassigned"]))
      .catch((e: Error) => setError(e.message));
  }, [auth]);

  function locate() {
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        key.current = "";
        setPlace({ latitude: coords.latitude, longitude: coords.longitude });
      },
      () => setError("Your location is not available."),
    );
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const photo = data.get("photo") as File;
    data.delete("photo");
    const form = Object.fromEntries(data);
    if (photo.size > MAX_PHOTO_BYTES) return setError("The photo is over 8 MB.");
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
      else router.push(`/cases/${created.id}`);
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
          <Link href={`/cases/${joined.id}`} className="btn">Open the case</Link>
        </p>
        </div>
      </main>
    );
  }

  return (
    <main className="!max-w-2xl">
      <PageHeader title="New case" about="Tell us what is wrong, or ask a question. You get a tracking number." />
      <form className="card" onSubmit={submit} onChange={() => (key.current = "")}>
        <div className="grid gap-x-4 sm:grid-cols-2">
        <label>
          Type
          <select name="type">
            <option value="problem">Problem</option>
            <option value="question">Question</option>
          </select>
        </label>
        <label>
          Department
          <select name="department" required defaultValue="">
            <option value="" disabled>
              Choose one
            </option>
            {departments.map((name) => (
              <option key={name} value={name}>
                {departmentLabel(name)}
              </option>
            ))}
          </select>
          {problem("department")}
        </label>
        </div>
        <label>
          Ward
          <input name="ward" required maxLength={64} />
          {problem("ward")}
        </label>
        <label>
          Description
          <textarea name="description" required minLength={3} maxLength={4000} rows={6} />
          {problem("description")}
        </label>
        <label>
          Photo (optional, up to 8 MB). Its location data is removed.
          <input type="file" name="photo" accept="image/jpeg,image/png,image/webp" />
        </label>
        <p>
          <button type="button" onClick={locate}>
            Add my location
          </button>{" "}
          {place && (
            <>
              {place.latitude.toFixed(5)}, {place.longitude.toFixed(5)}{" "}
              <button
                type="button"
                onClick={() => {
                  key.current = "";
                  setPlace(null);
                }}
              >
                Remove
              </button>
            </>
          )}
        </p>
        {error && <p role="alert">{error}</p>}
        <button disabled={busy}>Submit</button>
      </form>
    </main>
  );
}
