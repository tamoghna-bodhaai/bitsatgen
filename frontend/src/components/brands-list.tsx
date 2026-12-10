"use client";

import Link from "next/link";
import useSWR from "swr";
import { BrandPagePreview } from "@/components/brand-page-preview";
import { ErrorNote } from "@/components/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { listFetcher } from "@/lib/api";
import { when } from "@/lib/format";
import type { BrandSummary } from "@/lib/types";

export function useBrands() {
  return useSWR<BrandSummary[]>("/api/brands", listFetcher);
}

export function BrandsList() {
  const { data, error, mutate } = useBrands();
  if (error && !data) return <ErrorNote message={(error as Error).message} onRetry={() => mutate()} />;
  if (!data)
    return (
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="aspect-[3/4]" />)}
      </div>
    );
  if (!data.length)
    return (
      <div className="grid justify-items-start gap-2 py-6 text-sm">
        <p className="text-muted-foreground">No brands yet. Add one for each institute whose name goes on the papers.</p>
        <Link href="/brands/new" className="font-medium text-primary underline-offset-4 hover:underline">
          Create the first brand
        </Link>
      </div>
    );
  return (
    <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
      {data.map((b) => (
        <li key={b.id}>
          <Link
            href={`/brands/${b.id}`}
            className="group grid gap-2.5 rounded-lg border p-3 transition-colors hover:border-primary/30 hover:bg-background focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            {/* Thumbnails come without the logo bytes: logo positions show as grey blocks. */}
            <BrandPagePreview thumb brand={{ ...b, logo: null }} className="rounded-[3px] border" />
            <span className="grid gap-0.5">
              <span className="truncate font-medium group-hover:text-primary">{b.name}</span>
              <span className="truncate text-[13px] text-muted-foreground">{b.institute || "No institute name"}</span>
              <span className="text-[13px] text-muted-foreground">Edited {when(b.updated_at)}</span>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
