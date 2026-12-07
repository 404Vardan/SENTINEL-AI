import type { Metadata } from "next";

import { Samples } from "./Samples";

export const metadata: Metadata = { title: "Samples · SENTINEL" };

export default function SamplesPage() {
  return <Samples />;
}
