import type { Metadata } from "next";

import { Runbooks } from "./Runbooks";

export const metadata: Metadata = { title: "Runbooks · SENTINEL" };

export default function RunbooksPage() {
  return <Runbooks />;
}
