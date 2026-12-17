import { FileText, Library, Lock } from "lucide-react";
import Link from "next/link";
import { AskBox } from "@/components/site/ask-box";
import { CursorRing } from "@/components/site/cursor-ring";
import { Faq, FAQ } from "@/components/site/faq";
import { QuestionTypes } from "@/components/site/question-types";
import { SessionSwitch } from "@/components/site/session-switch";
import { SiteFooter } from "@/components/site/site-footer";
import { SiteHeader } from "@/components/site/site-header";
import { SmoothScroll } from "@/components/site/smooth-scroll";
import { VersionsBand } from "@/components/site/versions-band";
import { SITE } from "@/lib/site";

// The marketing page (D37, D41): built once at build time, so it loads fast and search engines read all of it.
// Only the parts you interact with are client components.

export const metadata = { alternates: { canonical: "/" } };

// Search engines read this as the site's description and FAQ (structured data)
const structuredData = {
  "@context": "https://schema.org",
  "@graph": [
    { "@type": "WebSite", name: "ClaimWise", url: SITE.url, description: "Find the clause in your insurance policy that answers your question." },
    {
      "@type": "FAQPage",
      mainEntity: FAQ.map((item) => ({
        "@type": "Question",
        name: item.question,
        acceptedAnswer: { "@type": "Answer", text: item.answer },
      })),
    },
  ],
};

export default function HomePage() {
  return (
    <>
      <script
        type="application/ld+json"
        // Our own fixed data, not user input; "<" is escaped so the text can never close the script tag
        dangerouslySetInnerHTML={{ __html: JSON.stringify(structuredData).replace(/</g, "\\u003c") }}
      />
      <SmoothScroll />
      <CursorRing />
      <SiteHeader />

      <main id="main">
        {/* Hero: the question box, then the small print with the matching clause marked */}
        <section className="overflow-hidden border-b border-line">
          <div className="wrap pt-12 md:pt-20">
            <div className="max-w-[50rem]">
              <h1 className="text-display">Find the exact clause in your insurance policy.</h1>
              <p className="mt-5 max-w-[38rem] text-lg text-muted">
                Ask in plain words. ClaimWise searches your policy and IRDAI rules and shows the clauses that answer,
                with the dates each one applies.
              </p>
              <AskBox id="q-hero" className="mt-8 max-w-[44rem]" placeholder="Is cataract surgery covered in my first year?" examples />
              <p className="hint mt-4">
                <SessionSwitch
                  loggedIn="You're logged in, so your question opens straight in Ask."
                  loggedOut="You'll create an account first. Your question waits in this browser tab and is asked right after."
                />
              </p>
            </div>

            <figure className="sheet mt-12 md:mt-16" aria-label="Example: the clause of a sample policy that matches the question">
              <figcaption className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-line px-5 py-3.5 md:px-8">
                <span className="flex items-center gap-2 text-sm font-medium">
                  <FileText className="icon size-4 text-muted" aria-hidden="true" />
                  Family Health Plan, policy wording
                </span>
                <span className="badge badge-neutral">Version 2</span>
                <span className="passage-meta">In force from 1 April 2024</span>
                <span className="ml-auto text-xs text-faint">Sample policy</span>
              </figcaption>
              <div className="grid gap-x-12 gap-y-6 px-5 pt-6 pb-10 md:grid-cols-[minmax(0,1fr)_15rem] md:px-8 md:pt-8">
                <div className="fine-print grid gap-4">
                  <p className="clause">
                    <span className="clause-no">4.1</span>
                    <span>
                      <b className="font-medium">Initial waiting period.</b> Claims for any illness that starts within 30
                      days of the first policy start date are not covered. Claims arising from an accident are covered
                      from the first day.
                    </span>
                  </p>
                  <p className="clause clause-match">
                    <span className="clause-no">4.2</span>
                    <span>
                      <b className="font-medium">Specified illnesses and procedures.</b> Treatment of the following is{" "}
                      <mark className="marker-sweep" style={{ "--delay": "700ms" } as React.CSSProperties}>
                        not covered until 24 months of continuous coverage
                      </mark>{" "}
                      have passed since the first policy start date:{" "}
                      <mark className="marker-sweep" style={{ "--delay": "1150ms" } as React.CSSProperties}>
                        cataract
                      </mark>
                      ; benign enlargement of the prostate; hernia of all types; joint replacement, unless needed because
                      of an accident.
                    </span>
                  </p>
                  <p className="clause">
                    <span className="clause-no">4.3</span>
                    <span>
                      <b className="font-medium">Pre-existing diseases.</b> Treatment of a pre-existing disease, and of
                      its direct complications, is not covered until 36 months of continuous coverage have passed since
                      the first policy start date, provided the disease was declared in the proposal form.
                    </span>
                  </p>
                  <p className="clause">
                    <span className="clause-no">4.4</span>
                    <span>
                      <b className="font-medium">Portability.</b> Waiting periods are reduced by the period of continuous
                      coverage under a previous policy when this policy is ported, as set out in Section 9.
                    </span>
                  </p>
                </div>
                <aside className="note -order-1 md:order-none" aria-label="Why this clause was found">
                  <p className="text-xs font-medium text-faint">Matches your question</p>
                  <p className="mt-1.5 text-base leading-snug font-medium">“Is cataract surgery covered in my first year?”</p>
                  <p className="mt-3 text-sm text-muted">
                    Clause 4.2 of this policy. The words that match your search are marked.
                  </p>
                </aside>
              </div>
            </figure>
          </div>
        </section>

        {/* How it works: a real sequence, so the steps are numbered */}
        <section id="how" className="py-20 md:py-28">
          <div className="wrap">
            <div className="max-w-[40rem]">
              <h2 className="text-3xl md:text-4xl">How it works</h2>
              <p className="mt-4 text-lg text-muted">Upload a policy once. Ask as many questions as you like.</p>
            </div>
            <ol className="mt-12 grid gap-10 md:grid-cols-3 md:gap-8">
              <li className="grid content-start gap-5">
                <div className="step-visual">
                  <div className="card flex items-center gap-3 p-3.5">
                    <span className="grid size-9 place-items-center rounded-md bg-sunken">
                      <FileText className="icon size-4.5 text-muted" aria-hidden="true" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">family-health-plan.pdf</span>
                      <span className="block text-xs text-faint tabular-nums">2.4 MB, 86 passages</span>
                    </span>
                    <span className="badge badge-ready">
                      <span className="badge-dot" />
                      Ready
                    </span>
                  </div>
                </div>
                <div className="flex gap-4">
                  <span className="step-no">1</span>
                  <div>
                    <h3 className="text-lg">Upload your policy</h3>
                    <p className="mt-1.5 text-muted">
                      PDF, Word or a saved web page, up to 20 MB. ClaimWise reads it in the background and shows when
                      it&apos;s ready.
                    </p>
                  </div>
                </div>
              </li>
              <li className="grid content-start gap-5">
                <div className="step-visual">
                  <div className="card p-3.5">
                    <p className="text-sm" lang="hi">
                      क्या मोतियाबिंद का ऑपरेशन पहले साल में कवर है?
                    </p>
                    <p className="mt-1 text-xs text-faint">Also searched as: cataract surgery cover in the first year</p>
                  </div>
                </div>
                <div className="flex gap-4">
                  <span className="step-no">2</span>
                  <div>
                    <h3 className="text-lg">Ask in your own words</h3>
                    <p className="mt-1.5 text-muted">
                      English, Hindi or Hinglish. Ask about cover, waiting periods, claims, or what changed between
                      versions.
                    </p>
                  </div>
                </div>
              </li>
              <li className="grid content-start gap-5">
                <div className="step-visual">
                  <div className="card p-3.5">
                    <p className="font-serif text-[0.9375rem] leading-relaxed">
                      Treatment of the following is <mark>not covered until 24 months</mark> of continuous coverage…
                    </p>
                    <p className="mt-2 text-xs text-faint">Version 2, in force from 1 April 2024</p>
                  </div>
                </div>
                <div className="flex gap-4">
                  <span className="step-no">3</span>
                  <div>
                    <h3 className="text-lg">Read the matching clauses</h3>
                    <p className="mt-1.5 text-muted">
                      Each clause shows its document, version and the dates it was in force, with the words that matched
                      your question marked.
                    </p>
                  </div>
                </div>
              </li>
            </ol>
          </div>
        </section>

        {/* Question types: one layout per kind of question */}
        <section id="questions" className="bg-sunken py-20 md:py-28">
          <QuestionTypes />
        </section>

        {/* Versions: the same band in the dark scheme */}
        <section id="versions" className="scheme-dark border-y border-line bg-paper py-20 text-ink md:py-28">
          <div className="wrap grid gap-12 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-16">
            <div>
              <h2 className="text-3xl md:text-4xl">Rules change. ClaimWise keeps every version.</h2>
              <p className="mt-4 text-lg text-muted">
                Upload a new wording as a new version with the date it starts. Old versions stay, so you can ask what
                applied on any date, such as the day of a hospital admission.
              </p>
            </div>
            <VersionsBand />
          </div>
        </section>

        {/* Trust: what can be checked */}
        <section className="py-20 md:py-28">
          <div className="wrap">
            <h2 className="max-w-[36rem] text-3xl md:text-4xl">Every result can be checked</h2>
            <div className="mt-12 grid gap-10 md:grid-cols-3 md:gap-0 md:divide-x md:divide-line">
              <div className="md:pr-8">
                <FileText className="icon size-6" aria-hidden="true" />
                <h3 className="mt-4 text-lg">Shows where it came from</h3>
                <p className="mt-2 text-muted">
                  Every clause comes with its document, version and the dates it was in force, so you can open the
                  document and read it yourself.
                </p>
              </div>
              <div className="md:px-8">
                <Lock className="icon size-6" aria-hidden="true" />
                <h3 className="mt-4 text-lg">Private by default</h3>
                <p className="mt-2 text-muted">
                  Documents you upload are visible only to you. Nobody else can open or search them.
                </p>
              </div>
              <div className="md:pl-8">
                <Library className="icon size-6" aria-hidden="true" />
                <h3 className="mt-4 text-lg">A shared library of public rules</h3>
                <p className="mt-2 text-muted">
                  IRDAI regulations and circulars, added by the ClaimWise team, are searched alongside your own
                  documents.
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* FAQ */}
        <section id="faq" className="border-t border-line py-20 md:py-28">
          <div className="wrap grid gap-10 lg:grid-cols-[minmax(0,4fr)_minmax(0,8fr)] lg:gap-16">
            <div>
              <h2 className="text-3xl md:text-4xl">Questions</h2>
              <p className="mt-4 text-muted">Still unsure? Create an account and try it with your own policy.</p>
            </div>
            <Faq />
          </div>
        </section>

        {/* Last call to action: the same question box */}
        <section className="border-t border-line bg-sunken py-20 md:py-24">
          <div className="wrap grid items-end gap-8 lg:grid-cols-2 lg:gap-16">
            <h2 className="text-4xl md:text-5xl">Have a question about your policy? Ask it.</h2>
            <div>
              <AskBox id="q-end" placeholder="Ask about cover, waiting periods or claims" />
              <p className="hint mt-3">
                <SessionSwitch
                  loggedIn={
                    <>
                      You&apos;re logged in.{" "}
                      <Link className="link" href="/ask">
                        Open ClaimWise
                      </Link>
                    </>
                  }
                  loggedOut={
                    <>
                      Already have an account?{" "}
                      <Link className="link" href="/login">
                        Log in
                      </Link>
                    </>
                  }
                />
              </p>
            </div>
          </div>
        </section>
      </main>

      <SiteFooter />
    </>
  );
}
