/**
 * Gate the minute cron on the Nostr clock. These cases are the ones that
 * decide whether Neon is touched: idle, future due, past due, expired, and
 * a relay that never answers.
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { gatedTick, readWakeEvent, wakeIsDue } from "./index.js";

const PUBKEY = "204e2f91873e366e883417e2ff40be6b34c80903c2278080fcfe2a6f4e317462";
const NOW = 1_800_000_000;

function event({ expiration, due, payload, pubkey = PUBKEY, kind = 30078, topic = "beesknees:clock" }) {
  const tags = [
    ["d", topic],
    ["t", "beesknees-wake"],
    ["expiration", String(expiration)],
  ];
  if (due != null) tags.push(["due", String(due)]);
  return {
    kind,
    pubkey,
    tags,
    content: payload == null ? "" : JSON.stringify(payload),
  };
}

describe("wakeIsDue", () => {
  it("is due when expiration is live and due is now or past", () => {
    assert.equal(
      wakeIsDue(event({ expiration: NOW + 60, due: NOW, payload: { reason: "quorum" } }), NOW, PUBKEY),
      true,
    );
    assert.equal(
      wakeIsDue(event({ expiration: NOW + 60, due: NOW - 5, payload: { reason: "ceiling" } }), NOW, PUBKEY),
      true,
    );
  });

  it("is not due when due is still in the future", () => {
    assert.equal(
      wakeIsDue(event({ expiration: NOW + 3600, due: NOW + 20, payload: { reason: "quorum" } }), NOW, PUBKEY),
      false,
    );
  });

  it("is not due when the event has expired", () => {
    assert.equal(
      wakeIsDue(event({ expiration: NOW, due: NOW - 10, payload: { reason: "quorum" } }), NOW, PUBKEY),
      false,
    );
    assert.equal(
      wakeIsDue(event({ expiration: NOW - 1, due: NOW - 10, payload: { reason: "quorum" } }), NOW, PUBKEY),
      false,
    );
  });

  it("is idle when active is false or due is omitted", () => {
    assert.equal(
      wakeIsDue(
        event({ expiration: NOW + 60, payload: { reason: "idle", active: false } }),
        NOW,
        PUBKEY,
      ),
      false,
    );
    assert.equal(
      wakeIsDue(event({ expiration: NOW + 60, due: NOW - 1, payload: { reason: "idle", active: false } }), NOW, PUBKEY),
      false,
    );
  });

  it("rejects a foreign author, topic, or kind", () => {
    const live = { expiration: NOW + 60, due: NOW, payload: { reason: "quorum" } };
    assert.equal(wakeIsDue(event({ ...live, pubkey: "ff".repeat(32) }), NOW, PUBKEY), false);
    assert.equal(wakeIsDue(event({ ...live, topic: "other:clock" }), NOW, PUBKEY), false);
    assert.equal(wakeIsDue(event({ ...live, kind: 1 }), NOW, PUBKEY), false);
    assert.equal(wakeIsDue(null, NOW, PUBKEY), false);
  });
});

describe("readWakeEvent", () => {
  it("treats a relay that cannot be reached as unreachable", async () => {
    const reading = await readWakeEvent("ws://127.0.0.1:1", PUBKEY, 400);
    assert.equal(reading.ok, false);
  });
});

describe("gatedTick", () => {
  const env = {
    MCP_URL: "https://example.test/mcp",
    RELAY_URL: "wss://relay.tollbooth-dpyc.org",
    OPERATOR_PUBKEY: PUBKEY,
  };

  it("skips when the relay is unreachable and does not call check_now", async () => {
    let ticks = 0;
    const original = globalThis.fetch;
    globalThis.fetch = async () => {
      ticks += 1;
      throw new Error("check_now must not run");
    };
    try {
      const out = await gatedTick(env, {
        nowSeconds: NOW,
        readWake: async () => ({ ok: false }),
      });
      assert.deepEqual(out, { skipped: true, reason: "relay_unreachable" });
      assert.equal(ticks, 0);
    } finally {
      globalThis.fetch = original;
    }
  });

  it("skips when the reader throws", async () => {
    const out = await gatedTick(env, {
      nowSeconds: NOW,
      readWake: async () => {
        throw new Error("socket failed");
      },
    });
    assert.equal(out.skipped, true);
    assert.equal(out.reason, "relay_unreachable");
  });

  it("skips idle, future, expired, and missing events", async () => {
    const cases = [
      null,
      event({ expiration: NOW + 60, payload: { reason: "idle", active: false } }),
      event({ expiration: NOW + 3600, due: NOW + 30, payload: { reason: "quorum" } }),
      event({ expiration: NOW - 1, due: NOW - 10, payload: { reason: "ceiling" } }),
    ];
    for (const stored of cases) {
      const out = await gatedTick(env, {
        nowSeconds: NOW,
        readWake: async () => ({ ok: true, event: stored }),
      });
      assert.equal(out.skipped, true, JSON.stringify(stored));
      assert.equal(out.reason, "idle");
    }
  });

  it("calls check_now when the wake is live and due", async () => {
    const calls = [];
    const original = globalThis.fetch;
    globalThis.fetch = async (url, init) => {
      calls.push({ url, body: JSON.parse(init.body) });
      const id = JSON.parse(init.body).id;
      if (JSON.parse(init.body).method === "initialize") {
        return {
          ok: true,
          headers: { get: () => null },
          text: async () => JSON.stringify({ jsonrpc: "2.0", id, result: {} }),
        };
      }
      return {
        ok: true,
        headers: { get: () => null },
        text: async () =>
          JSON.stringify({
            jsonrpc: "2.0",
            id: 2,
            result: { structuredContent: { success: true, acted: ["started m1"] } },
          }),
      };
    };
    try {
      const out = await gatedTick(env, {
        nowSeconds: NOW,
        readWake: async (relay, author) => {
          assert.equal(relay, env.RELAY_URL);
          assert.equal(author, PUBKEY);
          return {
            ok: true,
            event: event({ expiration: NOW + 60, due: NOW - 1, payload: { reason: "quorum" } }),
          };
        },
      });
      assert.equal(out.skipped, false);
      assert.deepEqual(out.acted, ["started m1"]);
      assert.equal(calls.some((c) => c.body.params?.name === "beesknees_check_now"), true);
    } finally {
      globalThis.fetch = original;
    }
  });
});
