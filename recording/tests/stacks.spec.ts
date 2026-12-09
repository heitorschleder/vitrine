import { expect, test } from "@playwright/test";

import { courierTakes, vintemPaymentOf } from "../src/stacks.js";

type Handler = (method: string, url: URL) => { status?: number; body: unknown };

/** Answers the module's fetch calls from `handler` for the duration of one test. */
function fakeFetch(handler: Handler): string[] {
  const calls: string[] = [];
  const real = globalThis.fetch;
  globalThis.fetch = (async (input: string | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    const method = init?.method ?? "GET";
    calls.push(`${method} ${url.pathname}${url.search}`);
    const { status = 200, body } = handler(method, url);
    return new Response(JSON.stringify(body), { status });
  }) as typeof fetch;
  afterRestore.push(() => (globalThis.fetch = real));
  return calls;
}
const afterRestore: (() => void)[] = [];
test.afterEach(() => afterRestore.splice(0).forEach((restore) => restore()));

const ORDER = "11111111-1111-4111-8111-111111111111";
const placed = {
  status: "CONFIRMED",
  totalMinor: 2490,
  payment: { id: "attempt-1", method: "PIX", status: "PAID" },
  shippingAddress: { district: "Centro" },
  lines: [{ sellerName: "Casa Aroma (sample)", quantity: 1 }],
};

test("finds the Vintém payment on a later page, asking with Vintém's startingAfter parameter", async () => {
  const calls = fakeFetch((_method, url) => {
    if (url.pathname === `/orders/${ORDER}`) return { body: placed };
    if (url.searchParams.get("startingAfter") === "p100") {
      return { body: { data: [{ id: "ours", description: `Balaio order ${ORDER} payment attempt-1` }], hasMore: false } };
    }
    return { body: { data: [{ id: "p1", description: "other" }, { id: "p100", description: "other" }], hasMore: true } };
  });
  expect(await vintemPaymentOf(ORDER)).toBe("ours");
  expect(calls.filter((call) => call.startsWith("GET /payments"))).toEqual(["GET /payments?limit=100", "GET /payments?limit=100&startingAfter=p100"]);
});

test("a package another courier claimed first (409) is skipped, and ours is still taken", async () => {
  const same = { sellerName: "Casa Aroma (sample)", district: "Centro", itemCount: 1 };
  fakeFetch((method, url) => {
    if (url.pathname === `/orders/${ORDER}/shipments`) return { body: [{ id: "s-ours", trackingCode: "BLOURS", sellerName: same.sellerName }] };
    if (url.pathname === `/orders/${ORDER}`) return { body: placed };
    if (url.pathname.endsWith("/available")) return { body: [{ id: "s-ours", ...same }, { id: "s-taken", ...same }] };
    if (url.pathname.endsWith("s-taken/claim")) return { status: 409, body: { title: "Conflict" } };
    if (url.pathname.endsWith("s-ours/claim")) return { body: { id: "s-ours", trackingCode: "BLOURS", sellerName: same.sellerName } };
    if (method === "POST") return { body: {} };
    throw new Error(`unexpected ${method} ${url}`);
  });
  expect(await courierTakes(ORDER)).toBe("BLOURS");
});
