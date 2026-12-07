import type { Metadata } from "next";
import { IBM_Plex_Sans, IBM_Plex_Serif } from "next/font/google";
import { Suspense } from "react";
import { AppHeader } from "@/components/app-header";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { JobsProvider } from "@/hooks/use-jobs";
import "./globals.css";

const plexSans = IBM_Plex_Sans({
  variable: "--font-plex-sans",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
});

const plexSerif = IBM_Plex_Serif({
  variable: "--font-plex-serif",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  style: ["normal", "italic"],
});

export const metadata: Metadata = {
  title: { default: "BITSAT Paper Generator", template: "%s | BITSAT Paper Generator" },
  description: "Generate BITSAT practice papers in the 2025–26 pattern, as two-column PDF and Word files.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${plexSans.variable} ${plexSerif.variable} h-full antialiased`}>
      <body className="graph-paper flex min-h-full flex-col">
        <JobsProvider>
          <TooltipProvider>
            <Suspense fallback={<div className="h-16 border-b bg-background" />}>
              <AppHeader />
            </Suspense>
            <main className="mx-auto w-full max-w-[84rem] flex-1 px-4 pt-8 pb-16 md:px-6 lg:px-8">{children}</main>
          </TooltipProvider>
          <Toaster position="bottom-right" />
        </JobsProvider>
      </body>
    </html>
  );
}
