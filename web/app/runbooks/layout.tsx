import { Nav } from "@/components/nav";

export default function ConsoleLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <Nav />
      {children}
    </>
  );
}
