import type { Metadata } from "next";
import { Suspense } from "react";
import { BrandEditor } from "@/components/brand-editor";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = { title: "Brand" };

export default function BrandPage({ params }: PageProps<"/brands/[id]">) {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Editor params={params} />
    </Suspense>
  );
}

async function Editor({ params }: { params: PageProps<"/brands/[id]">["params"] }) {
  const { id } = await params;
  return <BrandEditor key={id} id={id} />;
}
