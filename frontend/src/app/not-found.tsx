import Link from "next/link";

export default function NotFound() {
  return (
    <div className="sheet mx-auto mt-12 grid max-w-md gap-3 p-8 text-center">
      <h1 className="font-serif text-2xl font-medium">There&rsquo;s no page here</h1>
      <p className="text-muted-foreground">Check the address, or go back to the start.</p>
      <Link href="/" className="mx-auto text-sm font-medium underline underline-offset-4">
        Set a new paper
      </Link>
    </div>
  );
}
