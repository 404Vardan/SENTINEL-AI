import type { Metadata } from "next";

import { Incidents } from "./Incidents";

export const metadata: Metadata = { title: "Incidents · SENTINEL" };

export default function IncidentsPage() {
  return <Incidents />;
}
