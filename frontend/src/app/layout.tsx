import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "V-MAX",
  description: "Citizen grievance redressal",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
