import type { Metadata } from "next";

import { Nav } from "@/components/nav";

import "./globals.css";

export const metadata: Metadata = {
  title: "SENTINEL AI — Incident Triage Engine",
  description:
    "Grounded, injection-resistant incident triage: noisy logs and runbooks in, cited JSON incident reports out.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen">
        <Nav />
        {children}
      </body>
    </html>
  );
}
