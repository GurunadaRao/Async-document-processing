import type { Metadata } from "next";
import { connection } from "next/server";
import { SessionProvider } from "@/lib/session";
import "./globals.css";

export const metadata: Metadata = {
  title: "V-MAX",
  description: "Citizen grievance redressal",
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  await connection(); // each page needs its own script nonce (src/proxy.ts)
  return (
    <html lang="en">
      <body>
        <SessionProvider>{children}</SessionProvider>
      </body>
    </html>
  );
}
