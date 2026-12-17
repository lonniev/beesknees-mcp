/**
 * How the bee poetry looks. @tollbooth-dpyc/web's QuoteScroller brings the
 * rotation and the fade; the look is this site's, and lives here: a quiet
 * serif at 80% ink, wax quotation marks that stay legible over the meadow,
 * and a small-caps mono byline.
 */

import type { QuoteScrollerClassNames } from "@tollbooth-dpyc/web/react";

export const quoteStyles: QuoteScrollerClassNames = {
  root: "px-4 pt-1 text-center",
  figure: "mx-auto flex min-h-[6.5rem] max-w-lg flex-col justify-center gap-2",
  text: "font-serif text-[15px] italic leading-relaxed text-ink/80",
  mark: "text-[var(--color-wax-ink)]",
  author: "font-mono text-[10px] uppercase tracking-[0.28em] text-ink/65",
};

/**
 * The same scroller, over the honey finder's map. A measure that stays put
 * from a phone to a wide desktop, so a line neither stretches into one thin
 * row nor wraps a single word onto its own. The scroller reserves the height
 * of the longest line, which is why nothing here sets a height of its own.
 */
export const seekingStyles: QuoteScrollerClassNames = {
  root: "w-full max-w-xl text-center",
  heading: "font-mono text-[11px] uppercase tracking-[0.16em] text-ink/70 sm:tracking-[0.22em]",
  figure: "mx-auto flex w-full max-w-[34rem] flex-col items-center justify-center gap-2",
  text: "text-balance font-serif text-[15px] italic leading-snug text-ink/85 sm:text-[16px] sm:leading-relaxed",
  mark: "text-[var(--color-wax-ink)]",
  author: "text-pretty max-w-[26rem] font-mono text-[10px] uppercase leading-relaxed tracking-[0.12em] text-ink/65 sm:tracking-[0.18em]",
};
