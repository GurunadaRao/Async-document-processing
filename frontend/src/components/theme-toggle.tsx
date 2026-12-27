"use client";

import { Moon, Sun } from "lucide-react";
import { useState } from "react";

const YEAR = 60 * 60 * 24 * 365;

/** The choice is kept in a cookie so the server draws the next page in the same theme. */
export function ThemeToggle({ label }: { label: boolean }) {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  const Icon = dark ? Sun : Moon;
  const name = dark ? "Light theme" : "Dark theme";

  function change() {
    document.documentElement.classList.toggle("dark", !dark);
    document.cookie = `theme=${dark ? "light" : "dark"}; path=/; max-age=${YEAR}; samesite=lax`;
    setDark(!dark);
  }

  return (
    <button
      type="button"
      aria-label={name}
      title={name}
      className="flex items-center gap-3 border-0 bg-transparent px-1.5 py-2 font-normal"
      onClick={change}
    >
      <Icon className="h-5 w-5 flex-shrink-0 text-muted" />
      {label && <span className="whitespace-pre">{name}</span>}
    </button>
  );
}
