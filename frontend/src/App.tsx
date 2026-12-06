/**
 * Routes, and the shell they sit in.
 *
 * A guest lands on the story rather than on a login wall: the game asks people
 * to spend money on a charity they have not heard of, and the argument for that
 * has to come before the sign-in does. So nothing here is gated except the page
 * that is only about you — Why, Play, Ledger and About are all open to a
 * stranger, and signing in is a choice they make when they want a bee.
 */

import { lazy, Suspense } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { Avatar, DebugPanel, useSession } from "@tollbooth-dpyc/web/react";
import { avatarFor } from "@tollbooth-dpyc/web";
import { Art, ArtSymbols } from "./art/svg.tsx";
import { PageBees } from "./components/Meadow.tsx";
import Meadowscape from "./components/Meadowscape.tsx";
import { useOperator } from "./lib/useOperator";
import Play from "./pages/Play.tsx";
import { useT, type MessageKey } from "./i18n/index.ts";

// Each page past the game is its own chunk, fetched the first time it opens.
const About = lazy(() => import("./pages/About.tsx"));
const Honey = lazy(() => import("./pages/Honey.tsx"));
const Ledger = lazy(() => import("./pages/Ledger.tsx"));
const Prices = lazy(() => import("./pages/Prices.tsx"));
const Operator = lazy(() => import("./pages/Operator.tsx"));
const Profile = lazy(() => import("./pages/Profile.tsx"));
const SignIn = lazy(() => import("./pages/SignIn.tsx"));
const Welcome = lazy(() => import("./pages/Welcome.tsx"));

/// Material Design 24dp paths, inline.
///
/// The rest of this app draws with lucide, and one bar in a second icon set is
/// a seam. It is here because Material was asked for by name, and because a
/// navigation bar is the one surface where an icon is doing signage rather than
/// decoration — say so in review if you would rather it matched the rest.
const MD = {
  why: "M11 18h2v-2h-2v2zm1-16C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.41 0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8zm0-14c-2.21 0-4 1.79-4 4h2c0-1.1.9-2 2-2s2 .9 2 2c0 2-3 1.75-3 5h2c0-2.25 3-2.5 3-5 0-2.21-1.79-4-4-4z",
  about: "M11 17h2v-6h-2v6zm1-15C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.41 0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8zM11 9h2V7h-2v2z",
  // A price tag: every tool's fare, and "Need a wallet?" for a newcomer.
  prices: "M21.41 11.58l-9-9C12.05 2.22 11.55 2 11 2H4c-1.1 0-2 .9-2 2v7c0 .55.22 1.05.59 1.42l9 9c.36.36.86.58 1.41.58s1.05-.22 1.41-.59l7-7c.37-.36.59-.86.59-1.41s-.23-1.06-.59-1.42zM13 20.01L4 11V4h7v-.01l9 9-7 7.02zM6.5 5C5.67 5 5 5.67 5 6.5S5.67 8 6.5 8 8 7.33 8 6.5 7.33 5 6.5 5z",
  ledger: "M19.5 3.5L18 2l-1.5 1.5L15 2l-1.5 1.5L12 2l-1.5 1.5L9 2 7.5 3.5 6 2 4.5 3.5 3 2v20l1.5-1.5L6 22l1.5-1.5L9 22l1.5-1.5L12 22l1.5-1.5L15 22l1.5-1.5L18 22l1.5-1.5L21 22V2l-1.5 1.5zM19 19.09H5V4.91h14v14.18zM6 15h12v2H6zm0-4h12v2H6zm0-4h12v2H6z",
  play: "M21.58 16.09l-1.09-7.66C20.21 6.46 18.52 5 16.53 5H7.47C5.48 5 3.79 6.46 3.51 8.43l-1.09 7.66C2.2 17.63 3.39 19 4.94 19c.68 0 1.32-.27 1.8-.75L9 16h6l2.25 2.25c.48.48 1.13.75 1.8.75 1.56 0 2.75-1.37 2.53-2.91zM11 11H9v2H8v-2H6v-1h2V8h1v2h2v1zm4-1c-.55 0-1-.45-1-1s.45-1 1-1 1 .45 1 1-.45 1-1 1zm2 3c-.55 0-1-.45-1-1s.45-1 1-1 1 .45 1 1-.45 1-1 1z",
  books: "M4 6H2v14c0 1.1.9 2 2 2h14v-2H4V6zm16-4H8c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-1 9H9V9h10v2zm-4 4H9v-2h6v2zm4-8H9V5h10v2z",
  signin: "M11 7L9.6 8.4l2.6 2.6H2v2h10.2l-2.6 2.6L11 17l5-5-5-5zm9 12h-8v2h8c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2h-8v2h8v14z",
} as const;

/// Left to right, and the question marks are the point: three of these ASK
/// something and one of them tells you to go. `Play!` is the only imperative
/// on the bar, and it leads — a visitor who came to play should not have to
/// cross three questions to reach the game. It is also what `/` serves, so the
/// first tab and the bare domain are the same door.
///
/// The Why page moved to its own path when Play took the root. It needed one
/// anyway: a fetcher gets no fragment and follows no link it has not seen, so
/// the pollinator argument has to live at a URL that can be listed in
/// `sitemap.xml` and named in `llms.txt` rather than only at whatever `/`
/// happens to render this week.
const TABS: { to: string; label: MessageKey; icon: string }[] = [
  { to: "/", label: "app.tab.play", icon: MD.play },
  { to: "/why", label: "app.tab.why", icon: MD.why },
  { to: "/about", label: "app.tab.about", icon: MD.about },
  { to: "/ledger", label: "app.tab.ledger", icon: MD.ledger },
  { to: "/prices", label: "app.tab.prices", icon: MD.prices },
];

function Glyph({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 24 24" className="h-[18px] w-[18px] shrink-0" fill="currentColor" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

const tabClass = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition ${
    isActive ? "bg-ink/7 text-ink" : "text-ink/70 hover:text-ink/90"
  }`;

export default function App() {
  const session = useSession();
  const t = useT();
  const path = useLocation().pathname;
  // `/play` is a CHOICE before it is a board — two cards and a lot of empty
  // meadow — and excluding the whole route left the one screen that most looks
  // like it wants scenery without any. The page mounts its own while it is a
  // chooser, which is the component that actually knows; here the route stays
  // out of it so the two cannot both mount and double the bees.
  const onBoard = path === "/" || path.startsWith("/play");
  /// The long reads. They get ground at the FOOT rather than pinned to the
  /// viewport — see `Meadowscape`'s note on the difference, and on why a hill
  /// under three screens of prose about colony loss argues with the argument.
  /// The honey finder joins them: its list of sellers grows down the page, and
  /// those rows have no card behind them to keep a hill out from under the text.
  const reading = ["/why", "/about", "/ledger", "/honey", "/prices"].includes(path);
  // The operator gets one more tab. Drawn from what the service says its own
  // npub is, so a redeploy cannot leave a stale copy here disagreeing with it.
  const { isOperator } = useOperator(session.npub, session.signedIn);

  return (
    <div className="flex h-full flex-col">
      {/* Every mark on the site, once, for every <use> below. */}
      <ArtSymbols />
      <nav className="flex shrink-0 items-center gap-1 border-b border-ink/14 px-2 py-1.5">
        {/* The wordmark goes on a phone; the bee stays. Five labelled
          * destinations and a brand do not fit 390px, and the bar was the one
          * thing on the board screen allowed to steal height from the board. */}
        <span className="flex shrink-0 items-center gap-1.5 px-2 text-sm font-semibold tracking-tight">
          <Art id="bee" size={24} rotate={-20} title="The Bee's Knees" />
          <span className="hidden sm:inline">The Bee&rsquo;s Knees</span>
        </span>
        {/* Spread, rather than huddled at the right-hand end. `justify-evenly`
          * in a flexible middle gives each destination the same room and lets
          * the bar breathe on a tablet, where they used to sit in one corner
          * with two thirds of the width empty beside them. */}
        <div className="flex min-w-0 flex-1 items-center justify-evenly gap-1">
          {TABS.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              end={tab.to === "/"}
              title={t(tab.label)}
              aria-label={t(tab.label)}
              className={tabClass}
            >
              <Glyph d={tab.icon} />
              {/* A help circle and an info circle are a poor pair to tell
                * apart at 18px, so both keep `title` and `aria-label` when the
                * word is gone. */}
              <span className="hidden sm:inline">{t(tab.label)}</span>
            </NavLink>
          ))}
          {isOperator && (
            <NavLink to="/operator" title={t("app.tab.books")} aria-label={t("app.tab.books")} className={tabClass}>
              <Glyph d={MD.books} />
              <span className="hidden sm:inline">{t("app.tab.books")}</span>
            </NavLink>
          )}
        </div>

        {/* Your own face, or the way to get one. Deliberately the last thing on
         * the bar and never a wall in front of the others. */}
        {session.signedIn ? (
          <NavLink to="/profile" title={t("app.you")} className="ml-1 rounded-lg p-0.5 hover:bg-ink/7">
            <Avatar value={avatarFor(session.npub)} size={26} />
          </NavLink>
        ) : (
          <NavLink to="/signin" title={t("app.signIn")} aria-label={t("app.signIn")} className={tabClass}>
            <Glyph d={MD.signin} />
            <span className="hidden sm:inline">{t("app.signIn")}</span>
          </NavLink>
        )}
      </nav>

      {/* A lapsed proof is routine — an hour with the tab open does it — so it
       * is a calm strip above the page, not a redirect that loses your place. */}
      {session.notice && (
        <div className="flex shrink-0 items-center gap-3 border-b border-[var(--color-wax)]/40 bg-[var(--color-wax)]/12 px-3 py-1.5 text-xs text-[var(--color-wax-ink)]">
          <span className="flex-1">{session.notice}</span>
          <NavLink to="/signin" className="font-semibold underline">
            {t("app.signIn")}
          </NavLink>
          <button onClick={session.dismissNotice} className="text-[var(--color-wax-ink)]/70 hover:text-[var(--color-wax-ink)]">
            {t("app.dismiss")}
          </button>
        </div>
      )}

      {/* The wandering bees, on every page that has no board of its own.
        *
        * NOT on /play: that screen runs the same foragers inside the playfield,
        * where the hives paint over them so a loose bee can never be mistaken
        * for a racer. A second layer behind the whole app would put bees beside
        * the board with no such guarantee — a bee on the field that the rules
        * know nothing about, which is exactly what `Meadow` was written to
        * avoid. */}
      {!onBoard && <PageBees />}

      <div className="min-h-0 flex-1 overflow-y-auto">
        <Suspense key={path} fallback={<p className="px-4 py-6 text-sm text-ink/60">{t("app.loading")}</p>}>
        <Routes>
          <Route path="/" element={<Play />} />
          {/* Kept alongside `/`, not replaced by it. It is in `sitemap.xml`,
            * in `llms.txt` and in links people have already sent each other;
            * a route that used to work and quietly stops is worse than one
            * more line. */}
          <Route path="/play" element={<Play />} />
          <Route path="/why" element={<Welcome />} />
          <Route path="/ledger" element={<Ledger />} />
          <Route path="/about" element={<About />} />
          {/* Linked from About, not the bar, for the same reason as /honey. */}
          <Route path="/prices" element={<Prices />} />
          <Route path="/signin" element={<SignIn session={session} />} />
          <Route path="/profile" element={<Profile session={session} />} />
          {/* Reached from the 🍯 card, not the bar: five labelled tabs and a
            * brand do not fit a phone, and this is a side trip off the game. */}
          <Route path="/honey" element={<Honey session={session} />} />
          {/* Always routed, never always linked. The page gates itself, and the
            * service gates it again — a route that only exists for some people
            * is a route that 404s confusingly for the rest. */}
          <Route path="/operator" element={<Operator session={session} />} />
          {/* An unknown path lands on the game, which is also what the SPA
            * fallback serves — so the page a stranger gets is the same one the
            * bare domain gets. */}
          <Route path="*" element={<Play />} />
        </Routes>
        </Suspense>

        {/* Inside the scroller, after the page. Mounted here rather than by
          * each page because these pages are a narrow reading column and the
          * ground is not: dropped into the column it drew as a picture inset
          * in the text, and reaching full width from in there wants `100vw`,
          * which overshoots this scroller by the width of its own scrollbar.
          * A block child of the scroller is exactly as wide as the scroller. */}
        {reading && <Meadowscape anchor="foot" />}
      </div>

      {/* Every call to the hive, its answer or why it never arrived — so "can't
        * reach the operator" can be read and pasted, not guessed at. Last, so
        * the room it keeps while open comes out of the scroller above. */}
      <DebugPanel />
    </div>
  );
}
