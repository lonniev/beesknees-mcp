/**
 * A visible way to the plain-language guide to sats and Lightning, wherever the
 * real game first puts a fare in front of somebody.
 *
 * The explanation exists already — `FirstTime`, which a visitor with no key is
 * shown at the real game's door. Everybody else met sats with no way to it: a
 * signed-in newcomer with an empty balance, and the lobby's Fund a Bee. This is
 * a link to that same text, not a second copy of it.
 */

import { useState } from "react";
import { WalletGuide } from "./FirstTime.tsx";
import { LINK } from "../lib/ink";
import { useT } from "../i18n/index.ts";

export default function MoneyGuide() {
  const [open, setOpen] = useState(false);
  const t = useT();

  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={`${LINK} text-sm`}>
        {t("money.guide")}
      </button>
      {open && <WalletGuide onClose={() => setOpen(false)} />}
    </>
  );
}
