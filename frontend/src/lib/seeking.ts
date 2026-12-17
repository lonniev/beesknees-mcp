/**
 * Lines for the wait while the honey finder asks.
 *
 * A search asks four directories and then walks their gaps one at a time, so
 * the page has a stretch where a frozen map would read as a stall. These are
 * what that stretch is for: real lines about seeking, each one checked against
 * the work it comes from. Another language's words are that language's
 * established text of the same line (a Bible verse) or a faithful translation
 * of it, still under the same name. The scroller is @tollbooth-dpyc/web's.
 *
 * Sources, in order:
 *
 * 0. The Gospel of Matthew 7:7, King James Version (1611): "Ask, and it shall
 *    be given you; seek, and ye shall find; knock, and it shall be opened unto
 *    you." Spanish: Reina-Valera 1909. French: Louis Segond 1910. Chinese:
 *    和合本. Japanese: 文語訳（大正改訳）, modern orthography. Hindi: Indian
 *    Revised Version (OV).
 * 1. William Shakespeare, The Tempest, Act V, Scene 1, the song's opening
 *    (First Folio, 1623): "Where the bee sucks, there suck I; / In a cowslip's
 *    bell I lie."
 * 2. Robert Louis Stevenson, "El Dorado", Virginibus Puerisque and Other
 *    Papers (London: C. Kegan Paul, 1881), the essay's closing sentence. The
 *    line quoted is that sentence's own words: "to travel hopefully is a
 *    better thing than to arrive, and the true success is to labour."
 * 3. Francis Bacon, The Advancement of Learning (1605), Book II: "They are ill
 *    discoverers that think there is no land, when they can see nothing but
 *    sea."
 * 4. Heraclitus, fragment Bywater 7 (Diels–Kranz 22 B18), in John Burnet,
 *    Early Greek Philosophy, 2nd ed. (London: A. & C. Black, 1908): "If you do
 *    not expect the unexpected, you will not find it; for it is hard to be
 *    sought out and difficult."
 * 5. Virgil, Georgics, Book IV, translated by John Dryden (1697), the couplet
 *    on restoring a failing hive: "With greens and flowers recruit their empty
 *    hives, / And seek fresh forage to sustain their lives." Joined with a
 *    comma as one sentence; the words are Dryden's.
 * 6. English proverb, "Nothing seek, nothing find." Recorded as a saying by
 *    1614 (Richard Cocks, diary, in Calendar of State Papers, Colonial).
 *    Morris Palmer Tilley, A Dictionary of the Proverbs in England in the
 *    Sixteenth and Seventeenth Centuries, N315. An earlier shape, "Nought
 *    seeke, nought haue", is in Thomas Nashe, Summer's Last Will (1600).
 * 7. "The honey is sweet, but the bee stings." George Herbert, Outlandish
 *    Proverbs (1640), no. 208. Also a traditional proverb: Tilley H553, with
 *    an earlier bee-and-sting form in Wapull, The Tide Tarries No Man (1576).
 * 8. Proverbs 25:2, King James Version: "It is the glory of God to conceal a
 *    thing: but the honour of kings is to search out a matter." Spanish:
 *    Reina-Valera 1909. French: Louis Segond 1910. Chinese: 和合本. Japanese:
 *    文語訳, "事を隱すは神の榮譽なり 事を窮むるは王の榮譽なり", in modern
 *    orthography. Hindi: Indian Revised Version.
 * 9. Laozi, Dao De Jing, chapter 64, translated by James Legge, The Texts of
 *    Taoism (Sacred Books of the East, vol. 39, 1891): "the journey of a
 *    thousand li commenced with a single step." Chinese keeps the classical
 *    line itself, 千里之行，始于足下.
 * 10. Confucius, Analects VII.19, translated by James Legge, The Chinese
 *     Classics, vol. 1 (1861): "I am not one who was born in the possession of
 *     knowledge; I am one who is fond of antiquity, and earnest in seeking it
 *     there." Chinese keeps the classical line itself,
 *     我非生而知之者，好古，敏以求之者也.
 */

import type { Quote } from "@tollbooth-dpyc/web";
import { tr, type MessageKey, type Translate } from "../i18n/index.ts";

/** How many there are. The words are `honey.seek.<n>.text` and `.author`. */
export const SEEK_COUNT = 11;

/** How long each line stays. A few seconds: long enough to read, short enough that a slow search shows more than one. */
export const SEEK_INTERVAL_MS = 4000;

/** Every seeking line, in the language `t` speaks. */
export function seekingQuotes(t: Translate = tr): Quote[] {
  return Array.from({ length: SEEK_COUNT }, (_, i) => ({
    text: t(`honey.seek.${i}.text` as MessageKey),
    author: t(`honey.seek.${i}.author` as MessageKey),
  }));
}
