/**
 * The tick.
 *
 * It holds NO secrets. `beesknees_check_now` is free and carries no authority —
 * it can only cause work that was already due: start a match whose grace has
 * run out, end one whose ceiling has fallen, settle one that ended. There is
 * nothing here worth stealing and nothing to rotate, which is why this is
 * fifty lines rather than the proof dance the excalibur scheduler needs.
 *
 * The operator-only `tick` tool does the same work behind an operator proof.
 * This uses the free door deliberately: a gate that stops nobody who wants to
 * abuse it, while stopping a cron that should not be stopped, is fiction.
 *
 * The cron still fires every minute, but it no longer asks Neon whether
 * anything is due. It reads the operator's kind-30078 wake at
 * `beesknees:clock` on `wss://relay.tollbooth-dpyc.org`. `check_now` runs
 * only when that event is unexpired, active, and due. No live due event, or
 * a relay that cannot be reached, skips the tick — Neon stays suspended.
 */

const JSON_HEADERS = {
  "content-type": "application/json",
  accept: "application/json, text/event-stream",
  // The MCP refuses a request with no bearer; the tick is an anonymous caller.
  authorization: "Bearer anonymous",
};

const WAKE_KIND = 30078;
const WAKE_TOPIC = "beesknees:clock";
const RELAY_TIMEOUT_MS = 5000;

function tagValue(tags, name) {
  if (!Array.isArray(tags)) return null;
  for (const tag of tags) {
    if (Array.isArray(tag) && tag[0] === name && tag.length >= 2) {
      return String(tag[1]);
    }
  }
  return null;
}

function parsePayload(content) {
  if (content == null || content === "") return null;
  if (typeof content !== "string") return null;
  try {
    const parsed = JSON.parse(content);
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

/**
 * Whether this stored wake is a live, due clock.
 *
 * Idle replacements carry `active: false` and no `due` tag. A future `due`
 * is a clock that has not arrived. An expired `expiration` is gone.
 */
export function wakeIsDue(event, nowSeconds, operatorPubkey) {
  if (!event || typeof event !== "object") return false;
  if (event.kind !== WAKE_KIND) return false;
  if (operatorPubkey && String(event.pubkey || "").toLowerCase() !== String(operatorPubkey).toLowerCase()) {
    return false;
  }
  if (tagValue(event.tags, "d") !== WAKE_TOPIC) return false;

  const expiration = Number(tagValue(event.tags, "expiration"));
  if (!Number.isFinite(expiration) || expiration <= nowSeconds) return false;

  const payload = parsePayload(event.content);
  if (payload && payload.active === false) return false;

  const dueRaw = tagValue(event.tags, "due");
  if (dueRaw == null) return false;
  const due = Number(dueRaw);
  if (!Number.isFinite(due) || due > nowSeconds) return false;
  return true;
}

function relayHttpUrl(relayUrl) {
  return String(relayUrl || "").replace(/^ws/i, "http");
}

/**
 * Read the latest `beesknees:clock` wake from one relay.
 *
 * Resolves `{ ok: true, event }` when the relay answered (event may be null),
 * or `{ ok: false }` when the socket never produced EVENT/EOSE in time.
 */
export async function readWakeEvent(relayUrl, operatorPubkey, timeoutMs = RELAY_TIMEOUT_MS) {
  const subId = `bk-clock-${Date.now().toString(16)}`;
  const filter = {
    kinds: [WAKE_KIND],
    authors: [operatorPubkey],
    "#d": [WAKE_TOPIC],
    limit: 1,
  };

  return new Promise((resolve) => {
    let settled = false;
    let event = null;
    let ws;

    const finish = (result) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      try {
        if (ws && ws.readyState === 1) ws.send(JSON.stringify(["CLOSE", subId]));
      } catch {
        // Best-effort CLOSE; the tick is already decided.
      }
      try {
        ws?.close();
      } catch {
        // Socket already gone.
      }
      resolve(result);
    };

    const timer = setTimeout(() => finish({ ok: false }), timeoutMs);

    const onMessage = (raw) => {
      let frame;
      try {
        frame = JSON.parse(typeof raw === "string" ? raw : raw?.data ?? raw);
      } catch {
        return;
      }
      if (!Array.isArray(frame) || !frame.length) return;
      const kind = frame[0];
      if (kind === "EVENT" && frame[1] === subId && frame[2] && typeof frame[2] === "object") {
        event = frame[2];
        return;
      }
      if ((kind === "EOSE" || kind === "CLOSED") && frame[1] === subId) {
        finish({ ok: true, event });
      }
    };

    try {
      // Cloudflare Workers: outbound WebSocket via fetch Upgrade.
      const connect = async () => {
        if (typeof WebSocketPair !== "undefined" || (typeof fetch === "function" && relayUrl.startsWith("wss://"))) {
          try {
            const res = await fetch(relayHttpUrl(relayUrl), {
              headers: { Upgrade: "websocket" },
            });
            if (res.webSocket) {
              ws = res.webSocket;
              ws.accept();
              ws.addEventListener("message", (msg) => onMessage(msg.data));
              ws.addEventListener("close", () => finish({ ok: false }));
              ws.addEventListener("error", () => finish({ ok: false }));
              ws.send(JSON.stringify(["REQ", subId, filter]));
              return;
            }
          } catch {
            // Fall through to the global WebSocket constructor (tests, Node).
          }
        }
        ws = new WebSocket(relayUrl);
        ws.addEventListener("open", () => {
          ws.send(JSON.stringify(["REQ", subId, filter]));
        });
        ws.addEventListener("message", (msg) => onMessage(msg.data));
        ws.addEventListener("close", () => finish({ ok: false }));
        ws.addEventListener("error", () => finish({ ok: false }));
      };
      connect().catch(() => finish({ ok: false }));
    } catch {
      finish({ ok: false });
    }
  });
}

async function rpc(url, sessionId, body) {
  const headers = { ...JSON_HEADERS };
  if (sessionId) headers["mcp-session-id"] = sessionId;
  return fetch(url, { method: "POST", headers, body: JSON.stringify(body) });
}

/** Parse a plain JSON body or an SSE frame — the transport serves both. */
async function readResult(res) {
  const text = await res.text();
  const line = text.split("\n").find((l) => l.startsWith("data: "));
  try {
    const msg = JSON.parse(line ? line.slice(6) : text);
    const r = msg.result ?? {};
    if (r.structuredContent) return r.structuredContent;
    if (r.content?.[0]?.text) return JSON.parse(r.content[0].text);
    return r;
  } catch {
    return null;
  }
}

async function tick(url) {
  const init = await rpc(url, null, {
    jsonrpc: "2.0",
    id: 1,
    method: "initialize",
    params: {
      protocolVersion: "2025-06-18",
      capabilities: {},
      clientInfo: { name: "beesknees-scheduler", version: "1" },
    },
  });
  if (!init.ok) throw new Error(`initialize failed (${init.status})`);
  // The session id is OPTIONAL. This operator answers statelessly and returns
  // no `mcp-session-id` at all; an earlier version of this treated its absence
  // as a failure and never ticked once, while the handshake underneath was
  // perfectly healthy. Carry it when offered, proceed when not.
  const sid = init.headers.get("mcp-session-id");

  await rpc(url, sid, { jsonrpc: "2.0", method: "notifications/initialized" });

  const res = await rpc(url, sid, {
    jsonrpc: "2.0",
    id: 2,
    method: "tools/call",
    params: { name: "beesknees_check_now", arguments: {} },
  });
  return readResult(res);
}

/**
 * Ask the relay, then tick only when the clock is due.
 *
 * `readWake` is injectable so the gating tests do not open a real socket.
 */
export async function gatedTick(env, { nowSeconds, readWake } = {}) {
  const now = nowSeconds ?? Math.floor(Date.now() / 1000);
  const pubkey = env.OPERATOR_PUBKEY;
  const relay = env.RELAY_URL || "wss://relay.tollbooth-dpyc.org";
  const reader = readWake || ((url, author) => readWakeEvent(url, author, RELAY_TIMEOUT_MS));

  let reading;
  try {
    reading = await reader(relay, pubkey);
  } catch (e) {
    console.log("wake read failed:", e.message);
    return { skipped: true, reason: "relay_unreachable" };
  }
  if (!reading || reading.ok !== true) {
    console.log("wake relay unreachable; skipping tick");
    return { skipped: true, reason: "relay_unreachable" };
  }
  if (!wakeIsDue(reading.event, now, pubkey)) {
    console.log("wake idle or not due; skipping tick");
    return { skipped: true, reason: "idle" };
  }
  const result = await tick(env.MCP_URL);
  return { skipped: false, ...(result || {}) };
}

export default {
  async scheduled(_event, env, ctx) {
    ctx.waitUntil(
      gatedTick(env)
        .then((r) => console.log("tick:", JSON.stringify(r?.acted ?? r)))
        // A failed tick is not an emergency: the next is a minute away, and any
        // player's move advances the clock in the meantime.
        .catch((e) => console.log("tick failed:", e.message)),
    );
  },

  /** A public poke, for checking the worker is alive without waiting a minute. */
  async fetch(request, env) {
    if (new URL(request.url).pathname === "/tick") {
      try {
        return Response.json({ ok: true, ...(await gatedTick(env)) });
      } catch (e) {
        return Response.json({ ok: false, error: e.message }, { status: 502 });
      }
    }
    return Response.json({ ok: true, service: "beesknees-scheduler" });
  },
};
