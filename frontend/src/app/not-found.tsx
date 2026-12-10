import Link from "next/link";

export default function NotFound() {
  return (
    <div className="sheet mx-auto mt-16 grid max-w-md gap-3 p-10 text-center">
      <h1 className="text-xl font-semibold">There&rsquo;s no page here</h1>
      <p className="text-muted-foreground">Check the address, or go back to the start.</p>
      <Link href="/" className="mx-auto text-sm font-medium text-primary underline-offset-4 hover:underline">
        Set a new paper
      </Link>
    </div>
  );
}
