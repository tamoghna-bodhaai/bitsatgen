import type { Metadata } from "next";
import { Suspense } from "react";
import { PaperSkeleton, PaperView } from "@/components/paper-view";

export const metadata: Metadata = { title: "Paper" };

export default function PaperPage({ params }: PageProps<"/papers/[id]">) {
  return (
    <Suspense fallback={<PaperSkeleton />}>
      <Paper params={params} />
    </Suspense>
  );
}

async function Paper({ params }: { params: PageProps<"/papers/[id]">["params"] }) {
  const { id } = await params;
  return <PaperView id={id} />;
}
