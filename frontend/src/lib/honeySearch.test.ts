/**
 * The veil over a honey search.
 *
 * Up while the question is out. Down when sellers come back, when the hive
 * refuses, when it throws, and when it comes back empty. A question that a
 * later one has overtaken does not take the veil down, and does not paint.
 * The lines change on the search's own interval, and under reduced motion
 * they change without a fade.
 */

import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { Window } from "happy-dom";
import type { HoneyAnswer, HoneySeller } from "./mcp.ts";
import { SEEK_COUNT, SEEK_INTERVAL_MS, seekingQuotes } from "./seeking.ts";

const win = new Window({ url: "https://beesknees.test/honey" });
// happy-dom and the DOM lib both describe `window`. The test installs one of
// them; the checker is not asked to decide they are the same object.
const installed = globalThis as unknown as Record<string, unknown>;
installed.window = win;
installed.document = win.document;
installed.HTMLElement = win.HTMLElement;
installed.SVGElement = win.SVGElement;
installed.Node = win.Node;
installed.Element = win.Element;
installed.MutationObserver = win.MutationObserver;
installed.Image = win.Image;
installed.getComputedStyle = win.getComputedStyle.bind(win);
installed.requestAnimationFrame = (cb: FrameRequestCallback) => setTimeout(() => cb(Date.now()), 16);
installed.cancelAnimationFrame = (id: ReturnType<typeof setTimeout>) => clearTimeout(id);
installed.IS_REACT_ACT_ENVIRONMENT = true;

/** A node the test reads. `any` is the seam between the two DOM descriptions. */
type View = {
  querySelector(sel: string): any;
  querySelectorAll(sel: string): ArrayLike<any>;
  textContent: string | null;
  remove(): void;
};

function setReduced(reduced: boolean) {
  win.matchMedia = ((query: string) => ({
    matches: reduced && query.includes("prefers-reduced-motion"),
    media: query,
    onchange: null,
    addEventListener() {},
    removeEventListener() {},
    addListener() {},
    removeListener() {},
    dispatchEvent() {
      return false;
    },
  })) as unknown as typeof win.matchMedia;
}
setReduced(false);

type Geo =
  | { lat: number; lon: number }
  | { hang: true };

let geo: Geo = { lat: 44.16811, lon: -73.2518 };
let releaseGeo: (() => void) | null = null;

Object.defineProperty(navigator, "geolocation", {
  configurable: true,
  value: {
    getCurrentPosition(success: (pos: { coords: { latitude: number; longitude: number } }) => void) {
      if ("hang" in geo) {
        releaseGeo = () => success({ coords: { latitude: 44.16811, longitude: -73.2518 } });
        return;
      }
      success({ coords: { latitude: geo.lat, longitude: geo.lon } });
    },
  },
});

interface Pending {
  near: string;
  resolve: (value: HoneyAnswer) => void;
  reject: (reason: unknown) => void;
}

const calls: Pending[] = [];

function search(near: string): Promise<HoneyAnswer> {
  return new Promise((resolve, reject) => {
    calls.push({ near, resolve, reject });
  });
}

function seller(name: string): HoneySeller {
  return {
    name,
    kind: "honey",
    address: "1 Lane",
    postcode: "",
    website: "",
    phone: "",
    lat: 44.1,
    lon: -73.2,
    distance_km: 1.2,
    bearing: "N",
    bearing_deg: 0,
    honey_evidence: "explicit",
    sources: ["osm"],
    fields_from: {},
    observed: "",
    verify: [],
    confirmed_by: "osm",
  };
}

function found(name: string): HoneyAnswer {
  return {
    success: true,
    sellers: [seller(name)],
    origin: { lat: 44.1, lon: -73.2, label: name },
    attribution: ["© OpenStreetMap contributors"],
  };
}

const session = {
  npub: "npub1test",
  signedIn: true,
  canSign: false,
  notice: "",
  dismissNotice() {},
  refresh() {},
  signOut() {},
};

let React: typeof import("react");
let createRoot: typeof import("react-dom/client").createRoot;
let Honey: typeof import("../pages/Honey.tsx").default;

before(async () => {
  React = await import("react");
  ({ createRoot } = await import("react-dom/client"));
  ({ default: Honey } = await import("../pages/Honey.tsx"));
});

after(async () => {
  await win.happyDOM.abort();
});

function mount() {
  const host = win.document.createElement("div");
  win.document.body.appendChild(host);
  const root = createRoot(host as never);
  React.act(() => {
    root.render(React.createElement(Honey, { session, search }));
  });
  return {
    host: host as View,
    async unmount() {
      await React.act(async () => {
        root.unmount();
      });
      host.remove();
    },
  };
}

function veil(host: View) {
  return host.querySelector("[role='status']");
}

function line(host: View) {
  const live = host.querySelector("[aria-live='polite']");
  return {
    text: live?.querySelector("blockquote")?.textContent ?? "",
    author: live?.querySelector("figcaption")?.textContent ?? "",
    transition: typeof live?.style?.transition === "string" ? live.style.transition : "",
  };
}

async function typeWhere(host: View, value: string) {
  const input = host.querySelector("input");
  assert.ok(input);
  await React.act(async () => {
    const proto = Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, "value");
    proto?.set?.call(input, value);
    input.dispatchEvent(new win.Event("input", { bubbles: true }));
  });
}

async function clickNamed(host: View, label: string) {
  const button = Array.from(host.querySelectorAll("button")).find((b) => b.getAttribute("aria-label") === label);
  assert.ok(button, label);
  assert.equal(button.disabled, false, label);
  await React.act(async () => {
    button.click();
  });
}

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

test("the veil is up while a search is out, and down when sellers come back", async () => {
  calls.length = 0;
  geo = { lat: 44.16811, lon: -73.2518 };
  const view = mount();
  try {
    assert.equal(veil(view.host), null);
    await typeWhere(view.host, "Vergennes");
    await clickNamed(view.host, "Find honey");
    assert.ok(veil(view.host), "the veil is up while the question is out");
    assert.equal(calls.length, 1);
    assert.equal(calls[0]?.near, "Vergennes");
    const shown = line(view.host);
    assert.match(shown.text, /\S/);
    assert.match(shown.author, /\S/);
    const known = seekingQuotes();
    assert.equal(known.length, SEEK_COUNT);
    assert.equal(known.some((q) => shown.text.includes(q.text)), true);

    await React.act(async () => {
      calls[0]?.resolve(found("Champlain Honey"));
    });
    assert.equal(veil(view.host), null);
    assert.match(view.host.textContent ?? "", /Champlain Honey/);

    // The list stays where it is under the next veil, so the page does not jump.
    await typeWhere(view.host, "Middlebury");
    await clickNamed(view.host, "Find honey");
    assert.ok(veil(view.host));
    assert.match(view.host.textContent ?? "", /Champlain Honey/);
    await React.act(async () => {
      calls[1]?.resolve(found("Otter Creek"));
    });
    assert.equal(veil(view.host), null);
    assert.match(view.host.textContent ?? "", /Otter Creek/);
    assert.doesNotMatch(view.host.textContent ?? "", /Champlain Honey/);
  } finally {
    await view.unmount();
  }
});

test("the veil comes down when the search throws, and the reason is shown", async () => {
  calls.length = 0;
  const view = mount();
  try {
    await typeWhere(view.host, "Nowhere");
    await clickNamed(view.host, "Find honey");
    assert.ok(veil(view.host));
    await React.act(async () => {
      calls.at(-1)?.reject(new Error("The hive did not answer."));
    });
    assert.equal(veil(view.host), null);
    assert.match(view.host.textContent ?? "", /The hive did not answer/);
  } finally {
    await view.unmount();
  }
});

test("the veil comes down when the search finds nobody", async () => {
  calls.length = 0;
  const view = mount();
  try {
    await typeWhere(view.host, "Empty");
    await clickNamed(view.host, "Find honey");
    assert.ok(veil(view.host));
    await React.act(async () => {
      calls.at(-1)?.resolve({ success: true, sellers: [], origin: { lat: 1, lon: 2, label: "Empty" } });
    });
    assert.equal(veil(view.host), null);
    assert.equal(view.host.querySelector("ol"), null);
  } finally {
    await view.unmount();
  }
});

test("the veil comes down on a refusal", async () => {
  calls.length = 0;
  const view = mount();
  try {
    await typeWhere(view.host, "Far");
    await clickNamed(view.host, "Find honey");
    assert.ok(veil(view.host));
    await React.act(async () => {
      calls.at(-1)?.resolve({ success: false, error: "No honey seller is known within 100 km of Far." });
    });
    assert.equal(veil(view.host), null);
    assert.match(view.host.textContent ?? "", /No honey seller is known/);
  } finally {
    await view.unmount();
  }
});

test("a search that a later one overtakes does not take the veil down or paint", async () => {
  calls.length = 0;
  geo = { hang: true };
  releaseGeo = null;
  const view = mount();
  try {
    await clickNamed(view.host, "Use my position");
    assert.ok(releaseGeo, "the position has not come back yet");
    assert.equal(veil(view.host), null);
    await typeWhere(view.host, "Vergennes");
    await clickNamed(view.host, "Find honey");
    assert.equal(calls.length, 1);
    assert.ok(veil(view.host));

    await React.act(async () => {
      releaseGeo?.();
    });
    assert.equal(calls.length, 2, "sharing a position after a typed search starts a second question");
    assert.equal(calls[1]?.near, "44.16811,-73.25180");
    assert.ok(veil(view.host));

    await React.act(async () => {
      calls[0]?.resolve(found("Stale Apiary"));
    });
    assert.ok(veil(view.host), "the earlier answer does not take the veil down");
    assert.doesNotMatch(view.host.textContent ?? "", /Stale Apiary/);

    await React.act(async () => {
      calls[1]?.resolve(found("Fresh Comb"));
    });
    assert.equal(veil(view.host), null);
    assert.match(view.host.textContent ?? "", /Fresh Comb/);
    assert.doesNotMatch(view.host.textContent ?? "", /Stale Apiary/);
  } finally {
    geo = { lat: 44.16811, lon: -73.2518 };
    await view.unmount();
  }
});

test("an overtaken search that fails does not show its error or take the veil down", async () => {
  calls.length = 0;
  geo = { hang: true };
  releaseGeo = null;
  const view = mount();
  try {
    await clickNamed(view.host, "Use my position");
    await typeWhere(view.host, "Vergennes");
    await clickNamed(view.host, "Find honey");
    await React.act(async () => {
      releaseGeo?.();
    });
    assert.equal(calls.length, 2);
    await React.act(async () => {
      calls[0]?.reject(new Error("stale failure"));
    });
    assert.ok(veil(view.host));
    assert.doesNotMatch(view.host.textContent ?? "", /stale failure/);
    await React.act(async () => {
      calls[1]?.resolve(found("Fresh Comb"));
    });
    assert.equal(veil(view.host), null);
    assert.doesNotMatch(view.host.textContent ?? "", /stale failure/);
    assert.match(view.host.textContent ?? "", /Fresh Comb/);
  } finally {
    geo = { lat: 44.16811, lon: -73.2518 };
    await view.unmount();
  }
});

test("a search that returns after the page is gone does not throw or leave a veil", async () => {
  calls.length = 0;
  const view = mount();
  await typeWhere(view.host, "Vergennes");
  await clickNamed(view.host, "Find honey");
  const pending = calls.at(-1);
  assert.ok(pending);
  await view.unmount();
  await React.act(async () => {
    pending.resolve(found("Late"));
  });
  assert.equal(win.document.querySelector("[role='status']"), null);
});

test("the lines change on the search's interval", { timeout: 15_000 }, async () => {
  calls.length = 0;
  setReduced(false);
  const view = mount();
  try {
    await typeWhere(view.host, "Vergennes");
    await clickNamed(view.host, "Find honey");
    const first = line(view.host);
    assert.match(first.transition, /opacity/);
    await React.act(async () => {
      await sleep(SEEK_INTERVAL_MS + 700);
    });
    const second = line(view.host);
    assert.notEqual(second.text, first.text);
    assert.equal(seekingQuotes().some((q) => second.text.includes(q.text)), true);
    assert.match(second.author, /\S/);
    assert.notEqual(second.author, "");
  } finally {
    await view.unmount();
  }
});

test("reduced motion swaps the line without a fade", { timeout: 15_000 }, async () => {
  calls.length = 0;
  setReduced(true);
  const view = mount();
  try {
    await typeWhere(view.host, "Vergennes");
    await clickNamed(view.host, "Find honey");
    const first = line(view.host);
    assert.equal(first.transition, "none");
    await React.act(async () => {
      await sleep(SEEK_INTERVAL_MS + 200);
    });
    const second = line(view.host);
    assert.notEqual(second.text, first.text);
    assert.equal(second.transition, "none");
    assert.equal(seekingQuotes().some((q) => second.text.includes(q.text)), true);
  } finally {
    setReduced(false);
    await view.unmount();
  }
});
