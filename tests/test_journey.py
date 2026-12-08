import unittest

from vitrine.http import Unreachable
from vitrine.journey import STEPS, run_journey
from vitrine.seed import COFFEE

TOTAL = 2490
ORDER = "o1"
PAYMENT = "pay-1"
CODE = "000201...6304ABCD"


class FakeShowcases:
    """A `call` standing in for Balaio, Vintém's wallet and payments, and Prosa, with just enough state.

    Each attribute can be changed by a test to make one step go wrong.
    """

    def __init__(self):
        self.requests: list[tuple[str, str, dict, object]] = []
        self.available = 5
        self.balance = 150000
        self.paid = False
        self.refunded = False
        self.read_status = 200
        self.proposals_ignored = 0  # how many refund requests the copilot answers without proposing
        self.down: str | None = None  # a host:port that raises Unreachable

    def __call__(self, method, url, headers=None, body=None, timeout=10):
        if self.down and self.down in url:
            raise Unreachable(url, "connection refused")
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        self.requests.append((method, path, dict(headers or {}), body))
        handler = self.route(method, path, body)
        if handler is None:
            raise AssertionError(f"unexpected {method} {path}")
        return handler

    def posts(self, prefix):
        return [
            (path, headers, body)
            for method, path, headers, body in self.requests
            if method == "POST" and path.startswith(prefix)
        ]

    def order(self):
        status = "REFUNDED" if self.refunded else ("CONFIRMED" if self.paid else "PENDING_PAYMENT")
        order = {"id": ORDER, "status": status, "totalMinor": TOTAL}
        if self.paid:
            order["invoices"] = [
                {
                    "sellerName": "Casa Aroma (sample)",
                    "status": "CANCELLED" if self.refunded else "AUTHORIZED",
                    "number": 7,
                    "accessKey": "4126",
                }
            ]
        if self.refunded:
            order["refundedMinor"] = TOTAL
        return order

    def route(self, method, path, body):  # noqa: C901 - a routing table
        stock = f"/admin/stock/{COFFEE}"
        routes = {
            ("GET", stock): (200, {"available": self.available}),
            ("GET", "/actuator/health"): (200, {"status": "UP"}),
            ("POST", stock + "/adjustments"): (201, {"available": self.available + 10}),
            ("POST", "/carts"): (201, {"id": "c1"}),
            ("PUT", f"/carts/c1/items/{COFFEE}"): (200, {}),
            ("POST", "/carts/c1/checkout"): (201, {"id": ORDER, "totalMinor": TOTAL}),
            ("POST", f"/orders/{ORDER}/payments"): (
                202,
                {"payment": {"pix": {"copyPaste": CODE}}},
            ),
            ("POST", "/sessions"): (201, {"token": "t1"}),
            ("DELETE", "/sessions/current"): (204, None),
            ("GET", "/me"): (200, {"balanceMinor": self.balance}),
            ("POST", "/pix/codes/read"): (
                (self.read_status, {"detail": "no such key"})
                if self.read_status != 200
                else (
                    200,
                    {
                        "kind": "CHARGE",
                        "charge": {
                            "merchantName": "Padaria Central (sample)",
                            "amountMinor": TOTAL,
                            "status": "PENDING",
                        },
                    },
                )
            ),
            ("GET", f"/orders/{ORDER}"): (200, self.order()),
            ("GET", f"/orders/{ORDER}/shipments"): (
                200,
                [
                    {
                        "trackingCode": "BLOURS",
                        "sellerName": "Casa Aroma (sample)",
                        "status": "PICKED_UP",
                        "returnToSeller": self.refunded,
                    }
                ],
            ),
            ("GET", "/courier/shipments/available?limit=100"): (
                200,
                [{"id": "s1", "sellerName": "Casa Aroma (sample)", "district": "Centro", "itemCount": 1}],
            ),
            ("POST", "/courier/shipments/s1/claim"): (200, {"id": "s1", "trackingCode": "BLOURS"}),
            ("POST", "/courier/shipments/s1/pickup"): (200, {"status": "PICKED_UP"}),
            ("POST", "/courier/shipments/s1/positions"): (202, None),
            ("GET", "/tracking/BLOURS"): (
                200,
                {
                    "status": "PICKED_UP",
                    "destination": {"city": "Curitiba", "state": "PR"},
                    "currentPosition": {"lat": -25.4, "lng": -49.2},
                },
            ),
            ("POST", "/conversations"): (201, {"id": "conv1"}),
            ("POST", "/actions/a1/confirm"): (200, {"id": "a1", "status": "EXECUTED"}),
            ("GET", f"/payments/{PAYMENT}"): (
                200,
                {"id": PAYMENT, "status": "REFUNDED" if self.refunded else "PAID"},
            ),
        }
        if (method, path) == ("POST", "/pix/charge-payments"):
            self.paid = True
            self.balance -= TOTAL
            return 201, {
                "status": "COMPLETED",
                "paymentId": PAYMENT,
                "merchantName": "Padaria Central (sample)",
            }
        if (method, path) == ("POST", "/conversations/conv1/messages"):
            return 200, self.copilot(body["text"])
        if (method, path) == ("POST", "/actions/a1/confirm"):
            self.refunded = True
            self.balance += TOTAL
        return routes.get((method, path))

    def copilot(self, text):
        if text.startswith("Where is order"):
            return {
                "reply": "It is on its way in Curitiba.",
                "toolCalls": [{"name": "track_order", "arguments": {"orderId": ORDER}, "isError": False}],
                "actions": [],
            }
        if self.proposals_ignored > 0:
            self.proposals_ignored -= 1
            return {"reply": "Which payment?", "toolCalls": [], "actions": []}
        return {
            "reply": "Proposed.",
            "toolCalls": [{"name": "propose_refund", "isError": False}],
            "actions": [
                {
                    "id": "a1",
                    "kind": "refund",
                    "paymentId": PAYMENT,
                    "amountMinor": TOTAL,
                    "status": "PENDING",
                }
            ],
        }


def run(fake, run_id="r1"):
    lines: list[str] = []
    code = run_journey(lines.append, call=fake, sleep=lambda s: None, run_id=run_id)
    return code, lines


def step_lines(lines):
    return [line for line in lines if line[:4] in ("PASS", "FAIL", "SKIP")]


class JourneyTest(unittest.TestCase):
    def test_full_journey_passes(self):
        code, lines = run(FakeShowcases())
        self.assertEqual(code, 0, "\n".join(lines))
        steps = step_lines(lines)
        self.assertEqual(len(steps), len(STEPS))
        self.assertTrue(all(line.startswith("PASS") for line in steps), "\n".join(lines))
        self.assertEqual(lines[-1], f"Journey passed: {len(STEPS)} of {len(STEPS)} steps")

    def test_failure_skips_the_rest(self):
        fake = FakeShowcases()
        fake.read_status = 404
        code, lines = run(fake)
        self.assertEqual(code, 1)
        steps = step_lines(lines)
        self.assertEqual([line[:4] for line in steps[:3]], ["PASS"] * 3)
        self.assertTrue(steps[3].startswith("FAIL"), steps[3])
        self.assertIn("404", steps[3])
        self.assertTrue(all(line.startswith("SKIP") for line in steps[4:]))
        self.assertEqual(lines[-1], f"Journey failed: 3 of {len(STEPS)} steps passed")

    def test_unreachable_stack_fails_the_first_step(self):
        fake = FakeShowcases()
        fake.down = "localhost:8421"
        code, lines = run(fake)
        self.assertEqual(code, 1)
        first = step_lines(lines)[0]
        self.assertTrue(first.startswith("FAIL"), first)
        self.assertIn("is unreachable", first)

    def test_talao_down_fails_the_invoice_step_as_unreachable(self):
        fake = FakeShowcases()
        fake.down = "127.0.0.1:8430"
        code, lines = run(fake)
        self.assertEqual(code, 1)
        steps = step_lines(lines)
        self.assertTrue(steps[6].startswith("FAIL"), steps[6])
        self.assertIn("8430", steps[6])
        self.assertIn("is unreachable", steps[6])

    def test_restocks_when_out_of_stock(self):
        fake = FakeShowcases()
        fake.available = 0
        code, lines = run(fake)
        self.assertEqual(code, 0, "\n".join(lines))
        adjustments = fake.posts(f"/admin/stock/{COFFEE}/adjustments")
        self.assertEqual(len(adjustments), 1)
        self.assertEqual(adjustments[0][2]["delta"], 10)
        self.assertIn("Idempotency-Key", adjustments[0][1])

    def test_does_not_restock_when_in_stock(self):
        fake = FakeShowcases()
        run(fake)
        self.assertEqual(fake.posts(f"/admin/stock/{COFFEE}/adjustments"), [])

    def test_asks_again_when_no_refund_is_proposed(self):
        fake = FakeShowcases()
        fake.proposals_ignored = 1
        code, lines = run(fake)
        self.assertEqual(code, 0, "\n".join(lines))
        refund_asks = [b for p, h, b in fake.posts("/conversations/conv1/messages") if "efund" in b["text"]]
        self.assertEqual(len(refund_asks), 2)
        self.assertIn(PAYMENT, refund_asks[1]["text"])
        self.assertIn(str(TOTAL), refund_asks[1]["text"])

    def test_fails_when_the_copilot_never_proposes(self):
        fake = FakeShowcases()
        fake.proposals_ignored = 5
        code, lines = run(fake)
        self.assertEqual(code, 1)
        failed = [line for line in lines if line.startswith("FAIL")][0]
        self.assertIn("Which payment?", failed)
        self.assertEqual(fake.posts("/actions/"), [])

    def test_signs_out_even_after_a_failure(self):
        fake = FakeShowcases()
        fake.read_status = 404
        run(fake)
        self.assertIn(("DELETE", "/sessions/current"), [(m, p) for m, p, h, b in fake.requests])

    def test_keys_carry_the_run_id(self):
        first, second = FakeShowcases(), FakeShowcases()
        run(first, "r1")
        run(second, "r2")

        def keys(fake):
            return [h["Idempotency-Key"] for m, p, h, b in fake.requests if "Idempotency-Key" in h]

        self.assertTrue(keys(first))
        self.assertTrue(all("r1" in key for key in keys(first)))
        self.assertTrue(all("r2" in key for key in keys(second)))

    def test_wallet_calls_carry_anas_token(self):
        fake = FakeShowcases()
        run(fake)
        wallet = [h for m, p, h, b in fake.requests if p.startswith(("/me", "/pix/"))]
        self.assertTrue(wallet)
        self.assertTrue(all(h.get("Authorization") == "Bearer t1" for h in wallet))

    def test_balance_not_restored_fails(self):
        fake = FakeShowcases()
        original = fake.route

        def no_credit(method, path, body):
            answer = original(method, path, body)
            if (method, path) == ("POST", "/actions/a1/confirm"):
                fake.balance -= TOTAL  # the refund went to the bank, not the wallet
            return answer

        fake.route = no_credit
        code, lines = run(fake)
        self.assertEqual(code, 1)
        failed = [line for line in lines if line.startswith("FAIL")][0]
        self.assertIn("balance", failed.lower())
