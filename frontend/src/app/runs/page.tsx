import type { Metadata } from "next";
import { RunsTable } from "@/components/runs-table";
import { PageTitle, Sheet } from "@/components/sheet";

export const metadata: Metadata = { title: "Runs" };

export default function RunsPage() {
  return (
    <>
      <PageTitle sub="Every generation, from the app or the command line. Open one to watch it live or read its log.">Runs</PageTitle>
      <Sheet>
        <RunsTable />
      </Sheet>
    </>
  );
}
