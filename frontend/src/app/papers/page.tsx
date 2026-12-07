import type { Metadata } from "next";
import { PapersTable } from "@/components/papers-table";
import { PageTitle, Sheet } from "@/components/sheet";

export const metadata: Metadata = { title: "Papers" };

export default function PapersPage() {
  return (
    <>
      <PageTitle sub="Finished papers, newest first. Open one to preview it and download the PDF and Word files.">Papers</PageTitle>
      <Sheet>
        <PapersTable filterable />
      </Sheet>
    </>
  );
}
