import { randomUUID } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

/**
 * The running showcases as `./demo up` starts them, and the sandbox calls the recording makes around
 * what it films. Keys and tokens are the sample values from each showcase's README.
 */
export const URLS = {
  store: "http://localhost:8423",
  orders: "http://localhost:8421",
  shipping: "http://localhost:8422",
  payments: "http://localhost:8411",
  wallet: "http://localhost:8413",
  talao: "http://127.0.0.1:8430",
  agent: "http://127.0.0.1:8611",
} as const;

const ADMIN = { Authorization: "Bearer sandbox-admin-token" };
const COURIER = { Authorization: "Bearer ck_test_SampleCourierJoaoSandbox00000001" };
const MERCHANT = { Authorization: "Bearer vk_test_SamplePadariaCentralSandbox00001" };
export const OPERATOR_TOKEN = "sandbox-operator-token";
const OPERATOR = { Authorization: `Bearer ${OPERATOR_TOKEN}` };

/** Balaio's sample coffee (Casa Aroma), the product `./demo journey` buys too. */
export const COFFEE = { id: "00000000-0000-4000-b200-000000000002", title: "Café moído para coado 250 g" };
/** Ana Lima (sample), a wallet holder Vintém's compose seeds. */
export const ANA = { cpf: "52998224725", password: "vintem-sandbox", name: "Ana Lima" };
export const MERCHANT_NAME = "Padaria Central (sample)";

async function call<T>(method: string, url: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  const result = await callOr409<T>(method, url, body, headers);
  if (result === CONFLICT) throw new Error(`${method} ${url} answered 409`);
  return result;
}

const CONFLICT = Symbol("409 Conflict");

/** Like `call`, but a 409 (someone else changed it first) comes back as CONFLICT instead of an error. */
async function callOr409<T>(method: string, url: string, body?: unknown, headers: Record<string, string> = {}): Promise<T | typeof CONFLICT> {
  const response = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(30_000),
  });
  const text = await response.text();
  if (response.status === 409) return CONFLICT;
  if (!response.ok) throw new Error(`${method} ${url} answered ${response.status}: ${text}`);
  return (text ? JSON.parse(text) : undefined) as T;
}

/** Null when every service the recording films or calls answers, otherwise what is down. */
export async function serviceDown(): Promise<string | null> {
  const checks: [string, string][] = [
    ["Balaio storefront", URLS.store],
    ["Balaio orders", `${URLS.orders}/actuator/health`],
    ["Balaio shipping", `${URLS.shipping}/actuator/health`],
    ["Vintém payments", `${URLS.payments}/actuator/health`],
    ["Vintém wallet", `${URLS.wallet}/actuator/health`],
    ["Talão", `${URLS.talao}/actuator/health`],
    ["Prosa agent", `${URLS.agent}/health`],
  ];
  for (const [name, url] of checks) {
    try {
      if (!(await fetch(url, { signal: AbortSignal.timeout(3_000) })).ok) return `${name} at ${url} is not healthy`;
    } catch {
      return `${name} at ${url} is not running; start the showcases with ./demo up`;
    }
  }
  return null;
}

/** Restocks the coffee when earlier runs sold it out, as `./demo journey` does. */
export async function ensureCoffee(): Promise<void> {
  const url = `${URLS.orders}/admin/stock/${COFFEE.id}`;
  const { available } = await call<{ available: number }>("GET", url, undefined, ADMIN);
  if (available >= 1) return;
  await call("POST", `${url}/adjustments`, { delta: 10, reason: "vitrine recording restock (sample)" }, {
    ...ADMIN,
    "Idempotency-Key": `vitrine-recording-restock-${randomUUID()}`,
  });
}

export interface Order {
  status: string;
  totalMinor: number;
  payment: { id: string; method: string; status: string } | null;
  shippingAddress: { district: string };
  lines: { sellerName: string; quantity: number }[];
}

export const order = (id: string) => call<Order>("GET", `${URLS.orders}/orders/${id}`);

/**
 * The Vintém payment behind a Balaio order. Balaio describes each charge as "Balaio order <order>
 * payment <attempt>"; Prosa's tools find it the same way.
 */
export async function vintemPaymentOf(orderId: string): Promise<string> {
  const attempt = (await order(orderId)).payment;
  if (!attempt) throw new Error(`order ${orderId} has no payment attempt`);
  const description = `Balaio order ${orderId} payment ${attempt.id}`;
  let after = "";
  for (let page = 0; page < 10; page++) {
    const list = await call<{ data: { id: string; description: string }[]; hasMore: boolean }>(
      "GET",
      `${URLS.payments}/payments?limit=100${after ? `&startingAfter=${after}` : ""}`,
      undefined,
      MERCHANT,
    );
    const found = list.data.find((payment) => payment.description === description);
    if (found) return found.id;
    if (!list.hasMore || list.data.length === 0) break;
    after = list.data.at(-1)!.id;
  }
  throw new Error(`no Vintém payment described as "${description}"`);
}

export async function paymentStatus(paymentId: string): Promise<string> {
  return (await call<{ status: string }>("GET", `${URLS.payments}/payments/${paymentId}`, undefined, MERCHANT)).status;
}

/** A package as the order's shipment list (and a claim) shows it. */
interface Shipment {
  id: string;
  trackingCode: string;
  sellerName: string;
}

/** A package in the courier's available list, which hides the tracking code and the address. */
interface Available {
  id: string;
  sellerName: string;
  district: string;
  itemCount: number;
}

/**
 * Claims the order's package as the sample courier, picks it up and sends one GPS point in Curitiba.
 * The available list hides tracking codes, so try only packages shaped like ours, newest first, the
 * way `./demo journey` does.
 */
export async function courierTakes(orderId: string): Promise<string> {
  let ours: Shipment | undefined;
  for (let attempt = 0; attempt < 20 && !ours; attempt++) {
    ours = (await call<Shipment[]>("GET", `${URLS.shipping}/orders/${orderId}/shipments`))[0];
    if (!ours) await new Promise((done) => setTimeout(done, 500));
  }
  if (!ours) throw new Error(`no package for order ${orderId} after 10 s`);
  // The available list hides tracking codes: match on seller, district and units, from the order.
  const placed = await order(orderId);
  const district = placed.shippingAddress.district;
  const units = placed.lines.filter((line) => line.sellerName === ours!.sellerName).reduce((sum, line) => sum + line.quantity, 0);
  const base = `${URLS.shipping}/courier/shipments`;
  // The package reaches the courier's list a moment after the order's shipment list; retry for 15 s.
  for (let attempt = 0; attempt < 30; attempt++) {
    const available = await call<Available[]>("GET", `${base}/available?limit=100`, undefined, COURIER);
    for (const candidate of [...available].reverse()) {
      if (candidate.sellerName !== ours.sellerName || candidate.district !== district || candidate.itemCount !== units) {
        continue;
      }
      const claimed = await callOr409<Shipment>("POST", `${base}/${candidate.id}/claim`, undefined, COURIER);
      if (claimed === CONFLICT) continue; // another courier took it first
      if (claimed.trackingCode !== ours.trackingCode) {
        await call("POST", `${base}/${candidate.id}/release`, undefined, COURIER);
        continue;
      }
      await call("POST", `${base}/${claimed.id}/pickup`, undefined, COURIER);
      const position = { lat: -25.4284, lng: -49.2733, accuracyM: 12, recordedAt: new Date().toISOString() };
      await call("POST", `${base}/${claimed.id}/positions`, { positions: [position] }, COURIER);
      return claimed.trackingCode;
    }
    await new Promise((done) => setTimeout(done, 500));
  }
  throw new Error(`the sample courier could not find package ${ours.trackingCode} among the available ones`);
}

type HandoffStatus = "waiting" | "assigned" | "closed";

async function handoffs(status: HandoffStatus): Promise<{ id: string }[]> {
  return (await call<{ data: { id: string }[] }>("GET", `${URLS.agent}/handoffs?status=${status}`, undefined, OPERATOR)).data;
}

/** Closes a handoff whatever its state: a waiting one directly, an assigned one as its holder. */
export async function closeHandoff(id: string): Promise<void> {
  const { handoff } = await call<{ handoff: { status: HandoffStatus; assignedTo: string | null } }>(
    "GET",
    `${URLS.agent}/handoffs/${id}`,
    undefined,
    OPERATOR,
  );
  if (handoff.status === "closed") return;
  await call("POST", `${URLS.agent}/handoffs/${id}/close`, { operator: handoff.assignedTo ?? "Recording dispatcher" }, OPERATOR);
}

/**
 * Handoffs other runs left open would show in the console's queue. The recording stops unless asked
 * to close them (RECORD_CLEAR_QUEUE=1), because closing writes to conversations it did not start.
 */
export async function clearQueue(): Promise<void> {
  // Prosa lists at most 50 per status, so close page by page until both lists are empty.
  for (;;) {
    const open = [...(await handoffs("waiting")), ...(await handoffs("assigned"))];
    if (open.length === 0) return;
    if (process.env.RECORD_CLEAR_QUEUE !== "1") {
      throw new Error(`handoffs are open in Prosa; close them in the console, or rerun with RECORD_CLEAR_QUEUE=1`);
    }
    for (const handoff of open) await closeHandoff(handoff.id);
  }
}

/**
 * The buyer asks for a person in the support widget and writes one message. The handoff comes first,
 * so the message waits for the operator and the model is not called.
 */
export async function buyerAsksForRefund(text: string): Promise<string> {
  const widget = `${URLS.agent}/widget/api/conversations`;
  const { id, token } = await call<{ id: string; token: string }>("POST", widget);
  const visitor = { Authorization: `Bearer ${token}` };
  await call("POST", `${widget}/${id}/handoff`, {}, visitor);
  await call("POST", `${widget}/${id}/messages`, { text }, visitor);
  return id;
}

/** Where the vintem checkout is: next to vitrine, or under VITRINE_CHECKOUTS (as ./demo finds it). */
const checkouts = process.env.VITRINE_CHECKOUTS ?? fileURLToPath(new URL("../../..", import.meta.url));

/** The wallet app's Flutter web build in the vintem checkout, refused when made for another wallet URL. */
export function walletBuild(): string {
  const build = resolve(checkouts, "vintem", "apps", "mobile", "build", "web");
  const command = `cd ${resolve(checkouts, "vintem", "apps", "mobile")} && fvm flutter build web --pwa-strategy=none --dart-define=WALLET_URL=${URLS.wallet}`;
  const main = resolve(build, "main.dart.js");
  if (!existsSync(main)) throw new Error(`No wallet web build at ${build}. Run: ${command}`);
  if (!readFileSync(main, "utf8").includes(URLS.wallet)) {
    throw new Error(`The wallet web build does not point at ${URLS.wallet}. Run: ${command}`);
  }
  return build;
}
