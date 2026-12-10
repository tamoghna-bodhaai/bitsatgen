import type { Metadata } from "next";
import { Hanken_Grotesk } from "next/font/google";
import { Suspense } from "react";
import { AppHeader } from "@/components/app-header";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { JobsProvider } from "@/hooks/use-jobs";
import "./globals.css";

const grotesk = Hanken_Grotesk({
  variable: "--font-grotesk",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: { default: "BITSAT Paper Generator", template: "%s | BITSAT Paper Generator" },
  description: "Generate BITSAT practice papers in the 2025–26 pattern, as two-column PDF and Word files.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${grotesk.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col bg-background">
        <JobsProvider>
          <TooltipProvider>
            <Suspense fallback={<div className="h-16 border-b bg-card" />}>
              <AppHeader />
            </Suspense>
            <main className="mx-auto w-full max-w-[84rem] flex-1 px-4 pt-10 pb-20 md:px-6 lg:px-8">{children}</main>
          </TooltipProvider>
          <Toaster position="bottom-right" />
        </JobsProvider>
      </body>
    </html>
  );
}
