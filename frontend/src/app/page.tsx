import Link from "next/link";
import { NewPaperForm } from "@/components/new-paper-form";
import { PapersTable } from "@/components/papers-table";
import { RunningNow } from "@/components/runs-table";
import { PageTitle, Sheet } from "@/components/sheet";

export default function Home() {
  return (
    <>
      <PageTitle sub="142 questions (130 plus 12 bonus) in the 2025–26 BITSAT pattern. You get the question paper, the answer key and a copy with worked solutions, each as a two-column PDF and a Word file.">
        Set a new paper
      </PageTitle>
      <div className="grid items-start gap-6 lg:grid-cols-[26rem_1fr]">
        <Sheet title="New paper" className="lg:sticky lg:top-24">
          <NewPaperForm />
        </Sheet>
        <div className="grid gap-6">
          <Sheet title="Running now">
            <RunningNow />
          </Sheet>
          <Sheet
            title="Recent papers"
            aside={
              <Link href="/papers" className="text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">
                All papers
              </Link>
            }
          >
            <PapersTable limit={6} />
          </Sheet>
          <Sheet title="How a paper is made">
            <ol className="grid list-decimal gap-2 pl-5 text-[15px] leading-relaxed marker:font-serif marker:text-muted-foreground">
              <li>The planner picks a topic, question type and difficulty for each of the 142 slots, using the four reference papers as the guide.</li>
              <li>Picture items and rule-based reasoning items (codes, series, syllogisms, blood relations) are built by code, so their answers are right by construction.</li>
              <li>Section writers draft the Physics, Chemistry, Maths, English and word-reasoning questions in parallel.</li>
              <li>A critic checks format, chemical structures and similarity to earlier papers.</li>
              <li>A different model solves every question blind. Mismatches are rewritten, and an arbiter settles any dispute that remains.</li>
              <li>The answer key is balanced across A–D, and the three versions are typeset as PDF and Word.</li>
            </ol>
          </Sheet>
        </div>
      </div>
    </>
  );
}
