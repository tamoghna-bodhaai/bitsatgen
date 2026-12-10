import type { Metadata } from "next";
import Link from "next/link";
import { Plus } from "lucide-react";
import { BrandsList } from "@/components/brands-list";
import { PageTitle, Sheet } from "@/components/sheet";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = { title: "Brands" };

export default function BrandsPage() {
  return (
    <>
      <PageTitle
        sub="An institute's logo, name, header, footer and watermark. Pick a brand when you set a paper, or apply one to a finished paper."
        actions={
          <Button asChild size="lg">
            <Link href="/brands/new">
              <Plus aria-hidden /> New brand
            </Link>
          </Button>
        }
      >
        Brands
      </PageTitle>
      <Sheet>
        <BrandsList />
      </Sheet>
    </>
  );
}
