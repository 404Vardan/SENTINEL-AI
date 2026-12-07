import type { Metadata } from "next";
import { Suspense } from "react";

import { Compare } from "./Compare";

export const metadata: Metadata = { title: "Compare · SENTINEL" };

export default function ComparePage() {
  return (
    <Suspense>
      <Compare />
    </Suspense>
  );
}
