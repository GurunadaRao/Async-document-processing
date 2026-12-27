import type { Metadata } from "next";
import { cookies } from "next/headers";
import { connection } from "next/server";
import { SessionProvider } from "@/lib/session";
import "./globals.css";

export const metadata: Metadata = {
  title: "NagarSethu",
  description: "Citizen grievance redressal",
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  await connection(); // each page needs its own script nonce (src/proxy.ts)
  const dark = (await cookies()).get("theme")?.value === "dark";
  return (
    <html lang="en" className={dark ? "dark" : undefined}>
      <body>
        <SessionProvider>{children}</SessionProvider>
      </body>
    </html>
  );
}
