"use client";

import { useEffect } from "react";
import { PageHeader } from "@/components/ui/page";

/** A screen that crashed. The menu stays, so the rest of the app can still be used. */
export default function ScreenError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main className="!max-w-xl">
      <PageHeader title="Something went wrong" about="This screen could not be shown. Nothing you saved is lost." />
      <button type="button" onClick={retry}>
        Try again
      </button>
    </main>
  );
}
