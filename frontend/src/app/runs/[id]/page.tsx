import type { Metadata } from "next";
import { Suspense } from "react";
import { RunSkeleton, RunView } from "@/components/run-view";

export const metadata: Metadata = { title: "Run" };

export default function RunPage({ params }: PageProps<"/runs/[id]">) {
  return (
    <Suspense fallback={<RunSkeleton />}>
      <Run params={params} />
    </Suspense>
  );
}

async function Run({ params }: { params: PageProps<"/runs/[id]">["params"] }) {
  const { id } = await params;
  return <RunView id={id} />;
}
