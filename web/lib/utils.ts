import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function fmtTime(ts?: string | null) {
  if (!ts) return "—";
  return ts.replace("T", " ").replace(/\.\d+Z$/, "Z").replace("Z", " UTC");
}

export function shortTime(ts?: string | null) {
  if (!ts) return "—";
  const m = ts.match(/T(\d{2}:\d{2}(:\d{2})?)/);
  return m ? m[1] : ts;
}
