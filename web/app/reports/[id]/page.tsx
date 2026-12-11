import { ReportLoader } from "./ReportLoader";

export default async function ReportPage(props: { params: Promise<{ id: string }> }) {
  const { id } = await props.params;
  return (
    <main className="mx-auto max-w-[1400px] px-4 pb-10 sm:px-6">
      <ReportLoader id={id} />
    </main>
  );
}
