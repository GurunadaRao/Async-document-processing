"use client";

import { useState } from "react";

/** Retiring cannot be undone, so it takes two clicks. */
export function Retire({ onConfirm }: { onConfirm: () => void }) {
  const [asked, setAsked] = useState(false);
  return (
    <span className="flex gap-2">
      {asked ? (
        <>
          <button className="btn-danger" onClick={onConfirm}>Confirm retire</button>
          <button onClick={() => setAsked(false)}>Keep</button>
        </>
      ) : (
        <button onClick={() => setAsked(true)}>Retire</button>
      )}
    </span>
  );
}
