import React from "react";
import Image from "next/image";
import Link from "next/link";
import { InteractiveSandbox } from "@/components/InteractiveSandbox";
import { DownloadButton } from "@/components/DownloadButton";
import { HeroFixes, HeroTab } from "@/components/HeroFixes";
import { Check, FaqList, Section, StatusBadge, riseDelay, type FaqItem } from "@/components/Page";
import { ArrowRightIcon, CheckIcon, GitHubIcon, PlayIcon } from "@/components/Icons";
import {
  AVAILABLE_PLATFORMS,
  ALPHA_PLATFORMS,
  BETA_PLATFORMS,
  CODE_SIGNED,
  APP_VERSION,
  GITHUB_REPO_URL,
  LEXICON_WORD_COUNT,
  LICENSE_NAME,
  PLATFORM_RELEASES,
  RELEASE_PAGE_URL,
  STABLE_PLATFORMS,
  UPCOMING_PLATFORMS,
} from "@/data/releases";

const joinNames = (names: string[]) =>
  names.length <= 1 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);

const HERO_FIXES: Array<[string, string, string]> = [
  ["recieve", "receive", "spelling"],
  ["your welcome", "you're welcome", "context"],
  ["ill text you", "I'll text you", "apostrophe"],
  ["thecat", "the cat", "split"],
  ["i think", "I think", "caps"],
  ["the milk ,and", "the milk, and", "punctuation"],
];

const PILLARS = [
  {
    eyebrow: "Works everywhere",
    title: "Every application",
    body: "Browsers, chat, email, editors and office apps. Typen fixes the word right where you typed it, so there is no plug-in to install for each app.",
  },
  {
    eyebrow: "Private",
    title: "Nothing leaves the machine",
    body: `A ${LEXICON_WORD_COUNT.toLocaleString()}-word dictionary lives on your computer and answers instantly. There is no account, no sync and no internet needed to correct.`,
  },
  {
    eyebrow: "Forgiving",
    title: "Easy to undo",
    body: "Disagree with a fix? Press Backspace twice and your original word comes back. Typen learns from what you undo.",
  },
];

const LAYERS = [
  ["Spelling", "Catches slips of the fingers and uses the words around them to pick the right fix.", "recieved → received"],
  ["Sound-alikes", "Sorts out your and you're, its and it's, their and there, and a and an.", "your welcome → you're welcome"],
  ["Apostrophes", "Puts back the apostrophes you skipped in contractions and possessives.", "ill text you → I'll text you"],
  ["Joined words", "Splits words that ran together when you missed the space bar.", "thecat → the cat"],
  ["Punctuation", "Tidies stray spaces around commas and full stops, and adds the space after a sentence.", "milk ,and → milk, and"],
  ["Capitals", "Capitalises sentences, the word I, names, places and brands.", "github → GitHub"],
];

const EXTRAS = [
  {
    title: "Built-in grammar check",
    body: "When you pause, a grammar checker on your computer reads the sentence and points out slips like 'Me and him went' or 'more easier'.",
    href: "/docs/ai-intelligence",
    link: "How the grammar check works",
  },
  {
    title: "Underlines when unsure",
    body: "If Typen isn't certain, it leaves your text alone and underlines the word. Right-click it to see the suggestion.",
    href: "/docs/core-engine#suggestions-and-underlines",
    link: "About underlines",
  },
  {
    title: "Predictions",
    body: "Typen suggests the rest of a word or the next one. Press Tab to take it. The more you write, the better it knows your phrasing.",
    href: "/docs/core-engine#suggestions-and-underlines",
    link: "About predictions",
  },
  {
    title: "Read aloud",
    body: "Select text in any app and press Ctrl+Alt+S to hear it read back, with a natural voice that runs offline.",
    href: "/docs/productivity#read-aloud",
    link: "About read aloud",
  },
];

const WRAPPED_CARDS = [
  { src: "/wrapped/intro.webp", alt: "Sample Wrapped card: Ada's year in words, 2026" },
  { src: "/wrapped/persona.webp", alt: "Sample Wrapped card: Ada, you are a Night Owl" },
  { src: "/wrapped/recap.webp", alt: "Sample Wrapped recap card with words, speed and accuracy" },
];

const FAQ: FaqItem[] = [
  {
    q: "Can Typen see what I type?",
    a: (
      <>
        Typen reads your keystrokes on your own computer to fix them and never stores your sentences. Password
        fields are ignored. It keeps only your settings, your dictionary and counts of the words you use. Nothing
        you type is sent anywhere unless you turn on the optional cloud models with your own key.{" "}
        <Link href="/docs/security-privacy" className="link">
          Read the privacy details
        </Link>
        .
      </>
    ),
  },
  {
    q: "Does it work offline?",
    a: "Yes. Corrections, grammar checks, predictions and read aloud all run on your computer. Typen goes online to check for updates and to fetch optional downloads you choose.",
  },
  {
    q: "Is it really free?",
    a: (
      <>
        Yes. Typen is open source under the {LICENSE_NAME} licence, with every feature included and no account or
        trial.{" "}
        <Link href="/donate" className="link">
          Donations
        </Link>{" "}
        keep it going.
      </>
    ),
  },
  ...(CODE_SIGNED
    ? []
    : [
        {
          q: "Why does Windows warn me when I install it?",
          a: (
            <>
              The installer isn&apos;t code-signed yet, so SmartScreen shows a warning. Choose More info, then Run
              anyway. Every build is made in public on GitHub, and you can{" "}
              <Link href="/download#verify" className="link">
                verify the file
              </Link>{" "}
              first.
            </>
          ),
        },
      ]),
];

export default function HomePage() {
  const available = AVAILABLE_PLATFORMS.map((p) => p.osName);
  const stable = STABLE_PLATFORMS.map((p) => p.osName);
  const beta = BETA_PLATFORMS.map((p) => p.osName);
  const alpha = ALPHA_PLATFORMS.map((p) => p.osName);
  const upcoming = UPCOMING_PLATFORMS.map((p) => p.osName);
  const platforms = PLATFORM_RELEASES.map((p) => p.osName);

  return (
    <div className="pb-8">
      {/* Hero: full desktop grid split */}
      <section className="container-site pt-10 sm:pt-16 lg:pt-20">
        <div className="grid gap-10 lg:grid-cols-12 lg:items-center xl:gap-16">
          <div className="lg:col-span-7">
            {/* Announcement pill: the current release, linking to its notes. */}
            <a
              href={RELEASE_PAGE_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="rise group inline-flex max-w-full items-center gap-2 rounded border border-line bg-surface py-1.5 pl-3 pr-2.5 text-xs text-ink-muted transition-colors hover:border-ink-faint hover:text-ink"
            >
              <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" aria-hidden="true" />
              <span className="truncate">
                Typen {APP_VERSION} is out
                {available.length > 0 ? ` for ${joinNames(available)}` : ""}
              </span>
              <ArrowRightIcon size={13} className="shrink-0 transition-transform group-hover:translate-x-0.5" />
            </a>

            <h1 className="rise display mt-6 text-[2.5rem] leading-[1.04] sm:text-6xl xl:text-[4.25rem]" style={riseDelay(1)}>
              Autocorrect for{" "}
              <span className="typo strike" aria-hidden="true">
                evry
              </span>{" "}
              every app on your desktop.
            </h1>
            <p className="rise prose-site mt-6 max-w-2xl text-base sm:mt-7 sm:text-xl" style={riseDelay(2)}>
              Typen fixes typos, grammar slips and punctuation as you type, in any app. It runs entirely on your
              computer and keeps up with every keystroke.
            </p>

            {/* Calls to action: download, demo, source. */}
            <div className="rise mt-8 flex flex-wrap items-center gap-2.5 sm:mt-9 sm:gap-3" style={riseDelay(3)}>
              <DownloadButton className="w-full sm:w-auto" />
              <a
                href="#demo"
                className="btn-secondary h-12 gap-2.5 border-line px-5 text-[15px] hover:border-ink-faint"
              >
                <PlayIcon size={13} />
                Try the demo
              </a>
              <a
                href={GITHUB_REPO_URL}
                target="_blank"
                rel="noopener noreferrer"
                aria-label="Typen on GitHub"
                title="Source on GitHub"
                className="icon-btn h-12 w-12"
              >
                <GitHubIcon size={20} />
              </a>
            </div>

            <ul className="rise mt-6 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-ink-faint sm:text-[13px]" style={riseDelay(4)}>
              {[
                "Free and open source",
                "Works offline",
                ...(stable.length > 0 ? [joinNames(stable)] : []),
                ...(upcoming.length > 0 && available.length > 0 ? [`${joinNames(upcoming)} to follow`] : []),
                ...(available.length === 0
                  ? [joinNames(platforms), "First builds publish from the release pipeline"]
                  : []),
              ].map((item) => (
                <li key={item} className="inline-flex items-center gap-1.5">
                  <CheckIcon size={13} className="text-ink-muted" />
                  {item}
                </li>
              ))}
              {beta.length > 0 && (
                <li className="inline-flex items-center gap-1.5">
                  <CheckIcon size={13} className="text-ink-muted" />
                  {joinNames(beta)}
                  <StatusBadge status="beta" />
                </li>
              )}
              {alpha.length > 0 && (
                <li className="inline-flex items-center gap-1.5">
                  <CheckIcon size={13} className="text-ink-muted" />
                  {joinNames(alpha)}
                  <StatusBadge status="alpha" />
                </li>
              )}
            </ul>
          </div>

          {/* Right column on desktop: Live Proofreader Specimen Panel */}
          <div className="rise lg:col-span-5" style={riseDelay(3)}>
            <div className="card card-tint overflow-hidden">
              <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
                <span className="eyebrow">Fixed as you type</span>
                <span className="font-mono text-[11px] text-ink-faint">
                  &lt; 0.4 ms · {LEXICON_WORD_COUNT.toLocaleString()} words
                </span>
              </div>
              <HeroFixes fixes={HERO_FIXES} />
              <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-line bg-surface px-5 py-3 text-xs text-ink-muted">
                <span>Finish words with Tab</span>
                <HeroTab />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Demo */}
      <Section
        id="demo"
        index="01"
        title="Try it. This is the real engine."
        aside="Served from the same code the desktop app runs."
      >
        <InteractiveSandbox />
      </Section>

      {/* Pillars */}
      <Section index="02" title="Why it is different" aside="Built for speed, privacy and zero friction">
        <div className="grid gap-6 md:grid-cols-3">
          {PILLARS.map((p) => (
            <div key={p.title} className="card card-lift p-6 sm:p-7">
              <p className="eyebrow">{p.eyebrow}</p>
              <h3 className="mt-3 font-display text-xl text-ink">{p.title}</h3>
              <p className="mt-3 text-sm leading-relaxed text-ink-muted">{p.body}</p>
            </div>
          ))}
        </div>
      </Section>

      {/* What gets fixed */}
      <Section
        index="03"
        title="What it fixes"
        aside={
          <Link href="/docs/core-engine" className="link">
            How the engine works
          </Link>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {LAYERS.map(([name, body, example]) => {
            const [from, to] = example.split(" → ");
            return (
              <div key={name} className="fix-card card card-lift flex flex-col justify-between p-6">
                <div>
                  <h3 className="font-display text-lg text-ink">{name}</h3>
                  <p className="mt-2.5 text-sm leading-relaxed text-ink-muted">{body}</p>
                </div>
                <p className="mt-5 flex flex-wrap items-baseline gap-x-2 border-t border-line pt-3 font-mono text-xs text-ink-faint">
                  <span className="fix-from">{from}</span>
                  <span aria-hidden="true" className="fix-arrow">
                    →
                  </span>
                  <span className="fix-to">{to}</span>
                </p>
              </div>
            );
          })}
        </div>
      </Section>

      {/* Beyond autocorrect */}
      <Section index="04" title="More than autocorrect" aside="All included, all on your computer">
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {EXTRAS.map((e) => (
            <div key={e.title} className="card card-lift card-tint flex flex-col justify-between p-6">
              <div>
                <h3 className="font-display text-lg text-ink">{e.title}</h3>
                <p className="mt-2.5 text-sm leading-relaxed text-ink-muted">{e.body}</p>
              </div>
              <Link href={e.href} className="link mt-5 self-start text-sm">
                {e.link}
              </Link>
            </div>
          ))}
        </div>
        <p className="mt-5 text-sm text-ink-faint">
          Also included: vocabularies for your field, different settings per app, and shortcuts that expand into
          longer text.{" "}
          <Link href="/docs/productivity" className="link">
            See all features
          </Link>
        </p>
      </Section>

      {/* How it runs */}
      <Section
        index="05"
        title="How it runs"
        aside={
          <Link href="/docs/getting-started#architecture-overview" className="link">
            Technical overview
          </Link>
        }
      >
        <div className="grid gap-6 md:grid-cols-3">
          <div className="card card-lift p-6 sm:p-7">
            <p className="eyebrow">In the background</p>
            <p className="mt-3 text-sm leading-relaxed text-ink-muted">
              Typen sits quietly in your tray and uses about 30–60 MB of memory. Pause or quit it any time. Password
              fields and apps you exclude are never touched.
            </p>
          </div>
          <div className="card card-lift p-6 sm:p-7">
            <p className="eyebrow">Settings when you need them</p>
            <p className="mt-3 text-sm leading-relaxed text-ink-muted">
              Choose your English variant, how eager corrections are, and what goes in your dictionary. Closing
              Settings frees its memory while Typen keeps working.
            </p>
          </div>
          <div className="card card-lift p-6 sm:p-7">
            <p className="eyebrow">Learns as you write</p>
            <p className="mt-3 text-sm leading-relaxed text-ink-muted">
              Typen picks up the words and phrases you use most, so its suggestions and corrections fit the way you
              write.
            </p>
          </div>
        </div>
      </Section>

      {/* Typen Wrapped */}
      <Section index="06" title="Typen Wrapped" aside="A yearly recap that stays on your computer">
        <div className="card grid grid-cols-1 gap-10 p-6 sm:p-8 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-5">
            <h3 className="display text-2xl sm:text-3xl">Your year in words</h3>
            <p className="mt-4 text-sm leading-relaxed text-ink-muted">
              At the end of each year, Typen turns your typing into a set of cards: how much you wrote, your speed,
              your favourite words and a playful vocabulary age.
            </p>
            <ul className="mt-6 space-y-2.5">
              <Check>Built from counts of dictionary words, never your sentences or names.</Check>
              <Check>Encrypted on your computer and never uploaded.</Check>
              <Check>Sealed, even from you, until the Monday of New Year&apos;s Eve week.</Check>
              <Check>On by default. You can pause counting any time in Settings.</Check>
              <Check>No delete button by design. Uninstalling Typen can erase it, and asks first.</Check>
            </ul>
            <Link href="/docs/security-privacy#typen-wrapped" className="link mt-6 inline-block text-sm">
              More about Wrapped
            </Link>
          </div>
          <figure className="lg:col-span-7">
            <div className="wrapped-deck flex items-center justify-center gap-3 sm:gap-5">
              {WRAPPED_CARDS.map((c, i) => (
                <div
                  key={c.src}
                  className={`wrapped-card w-0 min-w-0 max-w-[220px] flex-1 ${i === 1 ? "-translate-y-3" : "translate-y-3"}`}
                >
                  <Image
                    src={c.src}
                    alt={c.alt}
                    width={540}
                    height={960}
                    sizes="(min-width: 1024px) 260px, 36vw"
                    className="h-auto w-full rounded-lg border border-line shadow-lg"
                  />
                </div>
              ))}
            </div>
            <figcaption className="mt-8 text-center text-xs text-ink-faint">Sample cards with made-up numbers</figcaption>
          </figure>
        </div>
      </Section>

      {/* FAQ */}
      <Section id="faq" index="07" title="Questions">
        <FaqList items={FAQ} />
      </Section>

      {/* Platform status and closing call to action */}
      <Section index="08" title="Get Typen">
        <div className="card card-tint grid gap-8 p-6 sm:p-10 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-8">
            <h3 className="display text-2xl sm:text-4xl">Stop fixing your own typos.</h3>
            <p className="mt-4 max-w-2xl text-sm leading-relaxed text-ink-muted">
              {available.length === 0 &&
                `Builds for ${joinNames(platforms)} are produced by the release pipeline and attached to a GitHub release; the download page lists exactly what has been published.`}
              {stable.length > 0 &&
                `The ${joinNames(stable)} ${plural(stable.length, "build is", "builds are")} stable and tested on real machines.`}
              {beta.length > 0 &&
                ` ${joinNames(beta)} is in public beta: feature-complete, but not yet tested on a real machine.`}
              {alpha.length > 0 &&
                ` ${joinNames(alpha)} is in alpha and not yet tested on a real machine, so expect rough edges.`}
            </p>
            <div className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-sm">
              <Link href="/download#scope" className="link">
                What is included
              </Link>
              <a href={RELEASE_PAGE_URL} target="_blank" rel="noopener noreferrer" className="link">
                Release notes
              </a>
            </div>
          </div>
          <div className="flex lg:col-span-4 lg:justify-end">
            <DownloadButton className="w-full sm:w-auto" />
          </div>
        </div>
      </Section>
    </div>
  );
}
