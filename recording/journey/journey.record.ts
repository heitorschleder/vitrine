import { fileURLToPath } from "node:url";

import { expect, test, type Locator, type Page } from "@playwright/test";

import { WALLET_APP_PORT } from "../playwright.record.config.js";
import { Scene } from "../src/scenes.js";
import {
  ANA,
  COFFEE,
  MERCHANT_NAME,
  OPERATOR_TOKEN,
  URLS,
  buyerAsksForRefund,
  clearQueue,
  closeHandoff,
  courierTakes,
  ensureCoffee,
  order,
  paymentStatus,
  serviceDown,
  vintemPaymentOf,
} from "../src/stacks.js";
import { assemble, type SceneVideo } from "../src/video.js";

const images = fileURLToPath(new URL("../../docs/images/", import.meta.url));
const walletApp = `http://127.0.0.1:${WALLET_APP_PORT}/`;
const PHONE = { width: 390, height: 720 };
const SELLER = "Casa Aroma (sample)";

/**
 * Types into a Flutter text field. Flutter swaps in its own editing element when the field takes
 * focus and drops keys sent before that, so type, compare, and repeat (as vintem's e2e helpers do).
 */
async function enter(field: Locator, text: string) {
  await expect(async () => {
    await field.click();
    await field.press("ControlOrMeta+a");
    await field.press("Backspace");
    await field.pressSequentially(text, { delay: 5 });
    await expect(field).toHaveValue(text, { timeout: 1_000 });
  }).toPass({ timeout: 30_000 });
}

/** Flutter puts text in its own semantics node or in the label of the enclosing group. */
const shown = (page: Page, text: string | RegExp) => page.getByText(text).or(page.getByLabel(text)).first();

async function balance(page: Page): Promise<string> {
  const card = shown(page, /^Balance, R\$/);
  await expect(card).toBeVisible();
  return ((await card.getAttribute("aria-label")) ?? (await card.textContent()) ?? "").replace(/^Balance, /, "");
}

async function walletSignIn(page: Page) {
  await page.goto(walletApp);
  await enter(page.getByRole("textbox", { name: "CPF" }), ANA.cpf);
  await enter(page.getByRole("textbox", { name: "Password" }), ANA.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: ANA.name })).toBeVisible();
}

test("records the whole journey: order, wallet pays, tracking, refund", async ({ browser }) => {
  // Fail, not skip: a skipped run would exit 0 with nothing recorded.
  const down = await serviceDown();
  if (down) throw new Error(`needs the four showcases: ${down}`);
  await clearQueue();
  await ensureCoffee();
  const scenes: (SceneVideo & { webm: string })[] = [];
  let handoff = "";

  try {
    // 1. The buyer orders the coffee on Balaio and chooses Pix.
    const store = await Scene.open(browser);
    await store.title("1 · Balaio storefront", "A buyer orders coffee and pays with Pix");
    const shop = store.page;
    // The seller's store lists only sample products; the home page also shows what e2e runs left.
    await shop.goto(`${URLS.store}/sellers/casa-aroma`);
    await store.hold(1500);
    await shop.getByRole("link", { name: COFFEE.title }).first().click();
    await expect(shop.getByRole("heading", { level: 1 })).toHaveText(COFFEE.title);
    await store.hold(1200);
    await shop.getByRole("button", { name: "Add to cart" }).click();
    await expect(shop.getByText(/Added to your cart|You have \d+ of this product/)).toBeVisible();
    await shop.goto(`${URLS.store}/cart`);
    await shop.getByLabel("Full name").fill("Ana Lima (sample)");
    await shop.getByLabel("Email").fill("ana@example.com");
    await shop.getByLabel("CPF").fill("529.982.247-25");
    await shop.getByLabel("CEP").fill("80010-000");
    await shop.getByLabel("State").selectOption("PR");
    await shop.getByLabel("City").fill("Curitiba");
    await shop.getByLabel("District").fill("Centro");
    await shop.getByLabel("Street").fill("Rua XV de Novembro");
    await shop.getByLabel("Number").fill("123");
    await store.hold(800);
    await shop.getByRole("button", { name: "Place order" }).click();
    await expect(shop).toHaveURL(/\/orders\/[0-9a-f-]{36}$/);
    const orderId = shop.url().split("/").pop()!;
    await shop.getByLabel("Pix").check();
    await shop.getByRole("button", { name: "Pay by Pix" }).click();
    await expect(shop.getByRole("heading", { name: "Pay with Pix" })).toBeVisible();
    const pixCode = await shop.getByLabel("Pix code").inputValue();
    expect(pixCode).toMatch(/^000201/);
    await shop.getByLabel("Pix code").scrollIntoViewIfNeeded();
    await store.hold(2500);
    scenes.push(await store.finish());

    // 2. Ana pays the code from the Vintém wallet app.
    const wallet = await Scene.open(browser, PHONE);
    await wallet.title("2 · Vintém wallet app", "Ana pastes the Pix code and pays");
    const app = wallet.page;
    await walletSignIn(app);
    const before = await balance(app);
    await wallet.hold(1500);
    await app.getByRole("button", { name: "Send Pix" }).click();
    await enter(app.getByRole("textbox", { name: "Pix key or copy-and-paste code" }), pixCode);
    await app.getByRole("button", { name: "Continue" }).click();
    await expect(app.getByRole("heading", { name: "Pay Pix charge" })).toBeVisible();
    await expect(shown(app, MERCHANT_NAME)).toBeVisible();
    await wallet.hold(2000);
    await app.getByRole("button", { name: `Pay ${MERCHANT_NAME}` }).click();
    await expect(app.getByRole("heading", { name: "Pix paid" })).toBeVisible();
    await wallet.hold(2500);
    scenes.push(await wallet.finish());

    // 3. Balaio confirms the order, Talão authorizes the invoice, and the package moves live.
    const tracking = await Scene.open(browser);
    await tracking.title("3 · Balaio order page", "Confirmed, invoiced, and tracked live");
    const page = tracking.page;
    await page.goto(`${URLS.store}/orders/${orderId}`);
    await expect(page.getByText("Confirmed", { exact: true }).first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("Authorized", { exact: true }).first()).toBeVisible({ timeout: 30_000 });
    const card = page.getByRole("region", { name: `Package from ${SELLER}` });
    await expect(card).toBeVisible({ timeout: 30_000 });
    await card.scrollIntoViewIfNeeded();
    await tracking.hold(2000);
    await courierTakes(orderId);
    await expect(card.getByText("On its way").first()).toBeVisible();
    await expect(card.getByText("-25.42840, -49.27330")).toBeVisible();
    await tracking.hold(3000);
    scenes.push(await tracking.finish());

    // 4. The buyer asks for a refund; the operator has Prosa's copilot propose it, then confirms.
    const paymentId = await vintemPaymentOf(orderId);
    handoff = await buyerAsksForRefund(`Pedido ${orderId}: desisti da compra, quero o dinheiro de volta.`);
    const consoleScene = await Scene.open(browser);
    await consoleScene.title("4 · Prosa operator console", "The copilot proposes the refund; the operator confirms");
    const desk = consoleScene.page;
    await desk.goto(`${URLS.agent}/console/`);
    await desk.getByLabel("Your name").pressSequentially("Rita", { delay: 40 });
    await desk.getByLabel("Operator token").fill(OPERATOR_TOKEN);
    await desk.getByRole("button", { name: "Sign in" }).click();
    const row = desk.getByRole("row").filter({ hasText: "desisti da compra" });
    await expect(row).toHaveCount(1);
    await consoleScene.hold(1200);
    await row.getByRole("link", { name: "Open" }).click();
    await desk.getByRole("button", { name: "Claim" }).click();
    await expect(desk.getByRole("button", { name: "Return to queue" })).toBeVisible();
    const copilot = desk.getByRole("list", { name: "Copilot conversation" }).getByRole("listitem");
    const ask = async (question: string) => {
      const count = await copilot.count();
      await desk.getByLabel("Ask the copilot").fill(question);
      await desk.getByRole("button", { name: "Ask" }).click();
      // The question, a card per tool used and the reply arrive in one update: two more items at least.
      await consoleScene.waitCut(() => expect.poll(() => copilot.count(), { timeout: 180_000 }).toBeGreaterThanOrEqual(count + 2));
      await consoleScene.hold(2500);
    };
    const proposal = desk.getByText("Waiting for your confirmation");
    await ask(`Where is order ${orderId}?`);
    // As `./demo journey` asks: a 7B model proposes reliably when it has the payment and the amount.
    await ask(`The buyer cancelled order ${orderId}. Refund the full R$ 24,90 on Vintém payment ${paymentId}.`);
    if (!(await proposal.isVisible())) await ask(`Call propose_refund with paymentId ${paymentId} and amountMinor 2490.`);
    await expect(proposal).toBeVisible();
    await consoleScene.hold(2000);
    await desk.getByRole("button", { name: "Confirm refund" }).click();
    await expect(desk.getByText("Refunded", { exact: true })).toBeVisible();
    expect(await paymentStatus(paymentId)).toBe("REFUNDED");
    await consoleScene.hold(2500);
    scenes.push(await consoleScene.finish());

    // 5. Balaio and the wallet show the refund.
    await expect.poll(async () => (await order(orderId)).status, { timeout: 60_000 }).toBe("REFUNDED");
    const refunded = await Scene.open(browser);
    await refunded.title("5 · Balaio order page", "The order is refunded and the invoice cancelled");
    await refunded.page.goto(`${URLS.store}/orders/${orderId}`);
    await expect(refunded.page.getByText("Refunded", { exact: true }).first()).toBeVisible();
    await expect(refunded.page.getByText("Cancelled", { exact: true }).first()).toBeVisible({ timeout: 60_000 });
    await refunded.hold(2500);
    await refunded.page.getByRole("region", { name: `Package from ${SELLER}` }).scrollIntoViewIfNeeded();
    await refunded.hold(2500);
    scenes.push(await refunded.finish());

    const back = await Scene.open(browser, PHONE);
    await back.title("6 · Vintém wallet app", "The money is back in Ana's wallet");
    await walletSignIn(back.page);
    // The balance proves the refund arrived; the newest line shows it (rows: "kind, title, …").
    expect(await balance(back.page)).toBe(before);
    await expect(back.page.getByText(/, money (in|out), R\$/).first()).toHaveText(/^Refund from Padaria Central.*money in, R\$ 24,90/);
    await back.hold(3500);
    scenes.push(await back.finish());
  } finally {
    // A failed run must not leave the handoff in the next run's queue.
    // A cleanup error must not hide the failure that got us here.
    if (handoff) await closeHandoff(handoff).catch((error) => console.error(`could not close handoff ${handoff}:`, error));
  }

  assemble(scenes, {
    mp4: `${images}journey.mp4`,
    gif: `${images}journey.gif`,
    gifWidth: 960,
    gifFps: 8,
    maxGifBytes: 10 * 1024 * 1024,
  });
});
