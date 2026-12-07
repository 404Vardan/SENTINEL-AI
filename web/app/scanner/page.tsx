import type { Metadata } from "next";

import { Scanner } from "./Scanner";

export const metadata: Metadata = { title: "Scanner · SENTINEL" };

export default function ScannerPage() {
  return <Scanner />;
}
