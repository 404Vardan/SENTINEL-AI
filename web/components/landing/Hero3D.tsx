"use client";

import dynamic from "next/dynamic";

const HeroScene = dynamic(() => import("./HeroScene"), {
  ssr: false,
  loading: () => <div className="h-full w-full animate-pulse rounded-full bg-signal/5" />,
});

export function Hero3D() {
  return (
    <div className="absolute inset-0" aria-hidden data-testid="hero-3d">
      <HeroScene />
    </div>
  );
}
