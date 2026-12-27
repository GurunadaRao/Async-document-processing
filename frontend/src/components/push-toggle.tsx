"use client";

import { useEffect, useState } from "react";
import { pushAvailable, pushIsOn, turnOffPush, turnOnPush } from "@/lib/push";
import { useSession } from "@/lib/session";

export function PushToggle() {
  const { auth } = useSession();
  const [on, setOn] = useState<boolean | null>(null); // null: not offered here
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    pushAvailable().then((available) => available && setOn(pushIsOn()));
  }, []);

  if (on === null) return null;

  async function change() {
    setBusy(true);
    setError("");
    try {
      await (on ? turnOffPush(auth) : turnOnPush(auth));
      setOn(!on);
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <p className="!my-0">
      <button disabled={busy} onClick={change}>
        {on ? "Stop notifications on this browser" : "Notify me on this browser"}
      </button>
      {error && <span role="alert"> {error}</span>}
    </p>
  );
}
