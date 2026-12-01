# M11 — A confirmed Balaio order issues a Talão invoice — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a Balaio order is confirmed, each seller package gets a Talão sandbox invoice (NF-e-like), issued once per order and seller, and the buyer's order page shows and links it. `vitrine` starts Talão and wires it.

**Architecture:** Three PRs, in this order. (1) `talao`: an issuer lookup by CNPJ and a default port that does not collide with Balaio. (2) `balaio`: an `invoice` package inside the orders service with its own Kafka consumer group on `balaio.orders.v1`; it reads the order from its own database (no CPF on Kafka), registers the seller as a Talão issuer on first use, issues one invoice per seller package with `Idempotency-Key = orderId`, and stores the result in `order_invoice`. `OrderView` gains `invoices`; the web order page lists them with a link to the XML through orders. Off when `TALAO_URL` is empty. (3) `vitrine`: starts Talão before Balaio, passes `TALAO_URL`, and the sample checkout sends a CPF.

**Tech Stack:** Java 21, Spring Boot 3, Spring Kafka, Postgres 16 + Flyway, Testcontainers; Next.js 16 + TypeScript strict + trama; Python 3.11 stdlib (vitrine).

**Spec:** `docs/superpowers/plans/2026-11-29-roadmap-backlog.md` item M11; `docs/superpowers/specs/2026-11-29-portfolio-roadmap-design.md`.

## Global Constraints

- Every commit ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Public text in English; `docs/how-it-works.pt-BR.md` in Portuguese (update it in each repo touched).
- Sample data is labelled "(sample data)" / "(sample)"; no real companies or people.
- Ports bound to `127.0.0.1` for services without auth. Talão moves to `8430`.
- `docs/DESIGN-RULES.md` §10 self-review and Playwright screenshots at 390 and 1440 px for the changed order and checkout screens.
- No secrets, no publishing, no force-push. Node 22 for balaio web checks (`nvm exec 22`).

## Decisions (record in balaio ADR 0016 and talao README)

- **Consumer lives in orders, own group `invoicing`.** Orders already owns prices, lines, the buyer and the address; a separate service would need the buyer's CPF on Kafka. Reading from Kafka keeps confirmation independent of Talão: Talão down delays invoices, never orders.
- **CPF never goes on Kafka.** The event stays as is (no contract change).
- **One invoice per seller package**, issued in the seller's name (marketplace 3P: each seller invoices its own sale). Issuer data lives in orders' `seller_fiscal_profile` (seeded for the three sample sellers; a seller without a profile gets `SKIPPED / SELLER_NOT_SET_UP`). Moving it to a seller settings page is future work.
- **NCM by category** (sandbox simplification; real NCM is per product). Checkout snapshots the product's category on `order_line.category_slug`.
- **CFOP:** `5102` when the seller's UF equals the delivery state, else `6102`. Series `1`. Discount `0`.
- **Idempotency:** `order_invoice` primary key `(order_id, seller_id)`; a row that exists is never re-issued. Talão call uses `Idempotency-Key: <orderId>` (keys are per issuer = per seller), so a crash between the Talão call and the insert replays the same invoice.
- **Errors:** connection failure / 5xx from Talão → exception → consumer retries every 2 s (same `DefaultErrorHandler` policy as shipping). A 4xx answer from Talão (except the 409 issuer race, handled by lookup) can never succeed → stored as `FAILED` with Talão's `detail`. Malformed events are skipped (same as shipping).
- **Buyer CPF:** `buyer.taxId` optional in the checkout API (old clients keep working), validated with check digits when present (422 `validation` otherwise), stored digits-only in `customer_order.buyer_tax_id`. The web checkout form asks for it, required in the form. Orders without CPF get `SKIPPED / NO_TAX_ID`.
- **Disabled when `TALAO_URL` is empty:** no consumer bean, `OrderView.invoices` absent, the page shows nothing about invoices.
- **XML link:** `GET /orders/{id}/invoices/{sellerId}/xml` in orders proxies Talão's XML for an invoice that belongs to that order (404 otherwise); the web proxies it at `/orders/[id]/invoices/[sellerId]/xml` as a download (`Content-Disposition: attachment; filename="nfe-<accessKey>.xml"`).

## Review Focus

1. Talão unreachable while orders confirm → orders still confirm; invoices appear once Talão is back (test: fake down, then up; row appears).
2. Same `order.confirmed` delivered twice, or the consumer crashing after Talão answered → exactly one invoice per seller (test: deliver twice; fake counts one creation per key; and pre-existing Talão invoice with no row → replay stored).
3. Talão database wiped or Balaio database wiped → issuer registration returns 409 → lookup by CNPJ recovers the issuer id (test in balaio with fake answering 409 then lookup).
4. A buyer CPF with wrong check digits, formatted or not (`529.982.247-25` and `52998224725` accepted; `111.111.111-11` and `529.982.247-26` rejected with 422 naming `buyer.taxId`).
5. Order page with invoicing on but invoice not yet issued → shows "Issuing…" and refreshes; with a `REJECTED`/`FAILED`/`SKIPPED` invoice → plain reason, no broken link.

---

## PR 1 — `talao` (branch `m11-issuer-lookup`)

### Task 1: Issuer lookup by CNPJ and port 8430

**Files:**
- Modify: `src/main/java/dev/talao/issuer/IssuerController.java`, `IssuerRepository.java`
- Test: `src/test/java/dev/talao/issuer/IssuerApiTest.java`
- Modify: `compose.yaml` (`${TALAO_PORT:-8430}`), `README.md` (port, API table row, walkthrough URLs), `docs/how-it-works.pt-BR.md`, `.github/workflows/*` if it probes 8420.

**Interfaces:**
- Produces: `GET /issuers?cnpj=<formatted or digits>` → `200` `IssuerView` | `404 issuer-not-found` | `422 validation` when not a valid CNPJ. Used by balaio Task 4.

- [ ] Step 1: tests `findsAnIssuerByItsCnpjFormattedOrNot` (create, then lookup with `11.222.333/0001-81` and `11222333000181` both → same id), `unknownCnpjIs404WithIssuerNotFound`, `invalidCnpjIs422`.
- [ ] Step 2: run `./gradlew test --tests '*IssuerApiTest'` → FAIL (405/404 mapping).
- [ ] Step 3: `IssuerRepository.findByCnpj(TaxId cnpj): Optional<Issuer>`; controller `@GetMapping(params = "cnpj")`. Add a `TalaoException.issuerNotFoundForCnpj(String formatted)` factory if the existing one takes only a UUID.
- [ ] Step 4: tests pass; `./gradlew build` green; `docker compose up -d --build --wait` then `curl 127.0.0.1:8430/actuator/health` UP, `down`.
- [ ] Step 5: commit `feat: look up an issuer by CNPJ; default port 8430`.

## PR 2 — `balaio` (branch `m11-talao-invoices`, from `main`)

### Task 2: Buyer CPF and line category at checkout

**Files:**
- Create: `services/orders/src/main/resources/db/migration/V4__invoicing.sql` (this task adds `customer_order.buyer_tax_id TEXT NULL CHECK (buyer_tax_id ~ '^\d{11}$')`, `order_line.category_slug TEXT NULL`; Task 3 appends its tables to the same file)
- Create: `services/orders/src/main/java/dev/balaio/orders/order/Cpf.java` — `static Optional<String> normalize(String input)` (digits only, 11 digits, not all equal, both check digits right)
- Modify: `CheckoutService.Buyer` → `Buyer(String name, String email, String taxId)` (nullable), `OrderRepository` insert/select, `Order` (+`buyerTaxId`), `CatalogProduct` (+`Category category` record `(String slug, String name)`, read from the catalog's public product JSON), checkout validation in `OrderController`/request record.
- Test: `order/CpfTest.java`, `order/CheckoutTest.java`, `FakeCatalog.java` (serve `category`).

**Interfaces:**
- Produces: `Order.buyerTaxId(): String` (11 digits or null); `OrderRepository.Line.categorySlug(): String` (nullable for old orders). `OrderView.Buyer` stays `(name, email)` — the CPF is not echoed back.

- [ ] Step 1: `CpfTest`: accepts `529.982.247-25` and `52998224725` → `52998224725`; rejects `111.111.111-11`, `529.982.247-26`, `5299822472`, `abc`.
- [ ] Step 2: `CheckoutTest`: `checkoutStoresTheBuyerCpfDigitsOnly`, `checkoutWithoutCpfStillWorks`, `checkoutRejectsACpfWithWrongCheckDigits` (422, detail names `buyer.taxId`), `checkoutSnapshotsTheProductCategory`.
- [ ] Step 3: run → FAIL. Implement. Run `./gradlew :services:orders:test` → PASS.
- [ ] Step 4: commit `feat(orders): take the buyer's CPF and keep each line's category`.

### Task 3: Fiscal profiles, invoice table and Talão client

**Files:**
- Append to `V4__invoicing.sql`:
  - `seller_fiscal_profile (seller_id UUID PK, cnpj TEXT NOT NULL CHECK (cnpj ~ '^\d{14}$'), legal_name TEXT NOT NULL, state_registration TEXT NOT NULL, uf CHAR(2) NOT NULL, regime TEXT NOT NULL CHECK (regime IN ('SIMPLES_NACIONAL','LUCRO_REAL')), talao_issuer_id UUID NULL)`
  - `order_invoice (order_id UUID REFERENCES customer_order(id), seller_id UUID, status TEXT NOT NULL CHECK (status IN ('AUTHORIZED','REJECTED','FAILED','SKIPPED')), talao_invoice_id UUID NULL, series INT NULL, number BIGINT NULL, access_key TEXT NULL, reason TEXT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (order_id, seller_id))`
- Create: `services/orders/src/main/resources/db/seed/R__sample_fiscal_profiles.sql` — the three sample sellers (ids `00000000-0000-4000-b000-00000000000{1,2,3}`):
  - Casa Aroma: `28374651000160`, `Casa Aroma Comércio Ltda (sample data)`, IE `0012345670011`, `MG`, `SIMPLES_NACIONAL`
  - Oficina Norte: `61728394000193`, `Oficina Norte Ferramentas Ltda (sample data)`, IE `151234567`, `PA`, `LUCRO_REAL`
  - Fio & Trama: `22334455000186`, `Fio e Trama Confecções Ltda (sample data)`, IE `110042490114`, `SP`, `LUCRO_REAL`
  - `ON CONFLICT (seller_id) DO NOTHING` (never clobber a stored `talao_issuer_id`).
- Create in `services/orders/src/main/java/dev/balaio/orders/invoice/`:
  - `InvoiceStatus` enum `AUTHORIZED, REJECTED, FAILED, SKIPPED`
  - `FiscalProfile` record; `InvoiceRepository` (`Optional<FiscalProfile> profile(UUID sellerId)`, `void setIssuer(UUID sellerId, UUID issuerId)`, `boolean exists(UUID orderId, UUID sellerId)`, `void insert(StoredInvoice)` with `ON CONFLICT DO NOTHING`, `List<StoredInvoice> forOrder(UUID orderId)`, `Optional<StoredInvoice> find(UUID orderId, UUID sellerId)`)
  - `StoredInvoice(UUID orderId, UUID sellerId, InvoiceStatus status, UUID talaoInvoiceId, Integer series, Long number, String accessKey, String reason)`
  - `Ncm` — `static String forCategory(String slug)`: cafe `09012100`, casa `63049300`, cozinha `73239900`, eletronicos `85176299`, esporte `95069100`, ferramentas `82055900`, moda `61091000`, papelaria `48201000`; unknown → `null`.
  - `TalaoClient` (RestClient, 2 s connect / 5 s read, like `CatalogClient`): `UUID registerIssuer(FiscalProfile)` (POST `/issuers`; on 409 → `GET /issuers?cnpj=`), `TalaoInvoice issue(UUID issuerId, String idempotencyKey, IssueRequest)` returning `TalaoInvoice(UUID id, String status, int series, long number, String accessKey, Rejection rejection)`; `byte[] xml(UUID invoiceId)`. Throws `TalaoUnavailableException` (network, 5xx) and `TalaoRefusedException(String detail)` (other 4xx).
  - `OrdersProperties` gains `talao.url` (`${TALAO_URL:}`); compose passes `TALAO_URL: ${TALAO_URL:-}` to orders.
- Test: `invoice/FakeTalao.java` (HttpServer fake like `FakeVintem`: issuers by CNPJ with 409 on duplicate, invoices idempotent per issuer+key, XML, switches `down`, `refuseNextWith(int, String detail)`, counters), `invoice/TalaoClientTest.java`.

- [ ] Step 1: `TalaoClientTest`: `registersAnIssuer`, `duplicateIssuerIsFoundByCnpj`, `issuingTwiceWithTheSameKeyReturnsTheSameInvoice`, `talaoDownIsUnavailable`, `a422IsRefusedWithTalaosDetail`.
- [ ] Step 2: run → FAIL; implement; PASS. Flyway migrates in `IntegrationTestBase` (existing tests still green).
- [ ] Step 3: commit `feat(orders): Talão client, fiscal profiles and invoice table`.

### Task 4: Issue invoices from `order.confirmed`

**Files:**
- Create: `invoice/InvoiceIssuer.java` — `void issueFor(UUID orderId)`; `invoice/OrderConfirmedInvoiceListener.java` — `@KafkaListener(topics = OrderEvents.TOPIC, groupId = "invoicing")`, bean only when `orders.talao.url` is non-empty (`@ConditionalOnExpression("!'${orders.talao.url:}'.isEmpty()")`), reads `message-type` header, ignores other types, parses `orderId` (malformed → skipped); `invoice/InvoicingKafkaConfig.java` — same `DefaultErrorHandler` policy as shipping (2 s, unlimited, malformed not retryable). Orders' `application.yml` gains consumer settings `auto-offset-reset: earliest`, `enable-auto-commit: false`.
- Test: `invoice/InvoiceIssuingTest.java` (talao url pointing at `FakeTalao`; drive through a confirmed order as `OrderEventsTest` does, or call `InvoiceIssuer` directly where noted).

`InvoiceIssuer.issueFor` per seller package of the order (lines grouped by seller, sorted like `OrderEvents`):
1. `exists(orderId, sellerId)` → skip.
2. no `buyerTaxId` → `SKIPPED`, reason `NO_TAX_ID`; no profile → `SKIPPED`, `SELLER_NOT_SET_UP`; a line with no NCM for its category → `SKIPPED`, `NO_NCM`.
3. issuer id = profile's or `registerIssuer` then `setIssuer`.
4. `issue(issuerId, orderId.toString(), request)` with recipient `{taxId: cpf, name: buyerName, uf: address.state}`, items `{sku, description: title, ncm, cfop, quantity, unitPriceCents, discountCents: 0}`.
5. `AUTHORIZED`/`REJECTED` (reason `"<code>: <reason>"`) stored; `TalaoRefusedException` → `FAILED` with detail; `TalaoUnavailableException` propagates (retry).

- [ ] Step 1: tests:
  - `confirmedOrderGetsOneAuthorizedInvoicePerSeller` (two sellers → two rows, numbers 1 and 1 under different issuers, access keys 44 digits)
  - `cfopIs5102InsideTheSellersStateAnd6102Outside`
  - `redeliveryIssuesNothingNew` (call twice → Talão saw 2 creations total, 2 rows)
  - `crashAfterTalaoAnsweredReplaysTheSameInvoice` (fake already holds the invoice for key orderId; no row → after run, row holds the fake's id, fake created count unchanged)
  - `talaoDownThenUpStillIssues` (fake down → `issueFor` throws `TalaoUnavailableException`, no row; up → row)
  - `issuerAlreadyInTalaoIsFoundByCnpj`
  - `orderWithoutCpfIsSkipped`, `sellerWithoutProfileIsSkipped`
  - `rejectionIsStoredWithItsCode`, `talao422IsStoredAsFailed`
  - `listenerIssuesForAConfirmedOrderEndToEnd` (Kafka from Testcontainers, as `OrderEventsTest`)
  - `noListenerWhenTalaoUrlIsEmpty` (context without the property has no `OrderConfirmedInvoiceListener` bean)
- [ ] Step 2: run → FAIL; implement; PASS (`./gradlew :services:orders:test`).
- [ ] Step 3: commit `feat(orders): issue a Talão invoice per seller when an order is confirmed`.

### Task 5: Invoices on the order API

**Files:**
- Modify: `order/OrderView.java` (+`List<Invoice> invoices`, `@JsonInclude NON_NULL`), `order/OrderViews.java`; Create `invoice/InvoiceController.java` (`GET /orders/{id}/invoices/{sellerId}/xml`).
- `OrderView.Invoice(UUID sellerId, String sellerName, String status, Integer series, Long number, String accessKey, String reason)` where status is `PENDING` (confirmed order, invoicing on, no row yet) or the stored status. `invoices` is null unless invoicing is on and the order is `CONFIRMED`.
- XML endpoint: 404 `order-not-found`/`invoice-not-found` unless a row with `talao_invoice_id` exists for that order and seller; 503 `talao-unavailable` when Talão fails; body `application/xml` from Talão.
- Test: `invoice/OrderInvoicesApiTest.java`: `confirmedOrderListsPendingThenAuthorized`, `unconfirmedOrderHasNoInvoices`, `invoicesAbsentWhenInvoicingIsOff`, `xmlIsServedForTheOrdersOwnInvoice`, `xmlOfAnotherOrdersSellerIs404`, `skippedInvoiceHasNoXml` (404).

- [ ] Step 1–3: failing tests → implement → PASS; commit `feat(orders): show invoices on the order and serve their XML`.

### Task 6: Web — CPF at checkout, invoices on the order page

**Files:**
- Modify: `apps/web/app/(shop)/cart/CheckoutForm.tsx` and `actions.ts` (field `taxId`, label `CPF`, hint "Goes on the invoice.", `inputMode="numeric"`, maxLength 14, required in the form; client-side normalise to digits and check with `lib/cpf.ts`), `lib/orders.ts` (`checkout` buyer gets `taxId`), `lib/types.ts` (`OrderInvoice`, `OrderView.invoices?`).
- Create: `apps/web/lib/cpf.ts` (`normalizeCpf(input: string): string | null`, same rules as Java) + `lib/cpf.test.ts`; `lib/invoices.ts` (`formatAccessKey(key)` → groups of 4 separated by spaces; `invoiceLabel(inv)` → e.g. `NF-e 1, series 1`) + test; `app/(shop)/orders/[id]/Invoices.tsx`; `app/(shop)/orders/[id]/invoices/[sellerId]/xml/route.ts` (+ `route.test.ts`, mirror `app/api/tracking/[code]/route.ts`: validate ids with `idSegment`, 404/503 passthrough, `Content-Disposition: attachment`).
- Order page: section "Invoices" (h2) below the payment/address layout, only when `order.invoices` exists: one row per seller with the seller name, a status badge (trama `StatusBadge`, lucide `FileText` icon), the number/series and the access key in `tr-mono` groups, and a "Download XML" link (lucide `Download` icon) for `AUTHORIZED`. `PENDING` → "Issuing the invoice…" + `AutoRefresh`. `REJECTED`/`FAILED` → "The sandbox tax authority rejected it: <reason>" / "Could not be issued: <reason>". `SKIPPED` → plain text per reason: `NO_TAX_ID` "No CPF was given at checkout, so no invoice was issued.", `SELLER_NOT_SET_UP` "This seller does not issue invoices through Balaio yet.", `NO_NCM` "A product has no tax classification yet." Label the section "Sandbox" as the rest of the app labels sandbox features.
- e2e: update every spec that fills the checkout form to fill `CPF` (`529.982.247-25`); add `e2e/order-invoice.spec.ts` (runs only when the stack has `TALAO_URL`; otherwise `test.skip` with a reason) and screenshots `17-order-invoice-{390,1440}.png`, `18-checkout-cpf-{390,1440}.png`.

- [ ] Step 1: failing unit tests (`cpf.test.ts`, `invoices.test.ts`, `route.test.ts`, `actions.test.ts` for a bad CPF message "Check the CPF: it has 11 digits and they must match.").
- [ ] Step 2: implement; `nvm exec 22 npm run lint && npm run typecheck && npm test` PASS.
- [ ] Step 3: commit `feat(web): ask for the CPF and show the order's invoices`.

### Task 7: Docs and stack check

- [ ] ADR `docs/adr/0016-invoices-from-talao.md` (decisions above). README: Talão section (how to run with `TALAO_URL=http://host.docker.internal:8430`, what the order page shows), ADR list, checkout API body with `buyer.taxId`. `docs/how-it-works.pt-BR.md` section in Portuguese.
- [ ] Full suite: `./gradlew build` and web checks green.
- [ ] Stack check with Talão running from `../talao` (PR 1 branch) on 8430: `TALAO_URL=http://host.docker.internal:8430 docker compose up -d --build --wait`; place an order with CPF through the web, pay by card against Vintém if it runs (otherwise via the existing e2e setup), confirm the order page shows an authorized invoice and the XML downloads. Leave balaio's stack up afterwards (it was up before), restored without `TALAO_URL` if Talão is torn down.
- [ ] Commit `docs: ADR 0016, README and study guide for invoices`.

## PR 3 — `vitrine` (branch `m11-talao`)

### Task 8: Start Talão and wire Balaio to it

**Files:** `vitrine/stacks.py` (new stack `fiscal`, repo `talao`, title `Talão (invoices)`, health `http://127.0.0.1:8430/actuator/health`, address `Invoices API http://127.0.0.1:8430`; started before `market`; part of the default set; `./demo up market` alone does not start it), `vitrine/environment.py` (Balaio gets `TALAO_URL=http://host.docker.internal:8430` when the fiscal stack starts in the same run; a value set by the user wins, as with `PROSA_WIDGET_URL`), `vitrine/seed.py` (`BUYER` gets `"taxId": "529.982.247-25"`; after the card order confirms, poll the order until its invoices leave `PENDING` (timeout 20 s) and print `Talão: NF-e <n> authorized for <seller> (<access key>)`), `vitrine/checkouts.py` clone list, README, `docs/how-it-works.pt-BR.md`, tests in `tests/test_stacks.py`, `test_environment.py`, `test_seed.py`, `test_cli.py`.

- [ ] Step 1: failing tests: `test_fiscal_starts_before_market`, `test_balaio_gets_talao_url_when_fiscal_starts`, `test_user_talao_url_wins`, `test_market_alone_has_no_talao_url`, `test_sample_buyer_sends_a_cpf`, `test_seed_reports_the_invoice`, `test_seed_tolerates_invoicing_off` (no `invoices` key → no line, no failure).
- [ ] Step 2: implement; `python3 -m unittest` (or the repo's test command) PASS; ruff clean.
- [ ] Step 3: if machine resources allow, `./demo up` end to end; otherwise state in the PR that the full run was not done and why.
- [ ] Step 4: commit `feat: start Talão and give Balaio its URL`.
