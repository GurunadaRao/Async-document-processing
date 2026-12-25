"use client";

import type { Auth } from "firebase/auth";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { NoticePage } from "@/lib/notifications";

const EVERY_MS = 60_000;

/** The unread count, refreshed on each page and once a minute. */
export function NotificationsLink({ auth }: { auth: Auth }) {
  const path = usePathname();
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    let stopped = false;
    const load = () =>
      api<NoticePage>(auth, "/v1/notifications?limit=1")
        .then((page) => !stopped && setUnread(page.unread))
        .catch(() => {}); // the count is a convenience; the page itself reports errors
    load();
    const timer = setInterval(load, EVERY_MS);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [auth, path]);

  return <Link href="/notifications">Notifications{unread > 0 && ` (${unread})`}</Link>;
}
