import unittest

from vitrine.seed import (
    BUYER,
    SeedError,
    _checkout,
    _claim_shipment,
    _invoice_lines,
    _pix_txid,
    _poll,
    _sample_history,
)


class Routes:
    """A fake `call`: answers from a table of (method, path) → (status, body) and records every request."""

    def __init__(self, routes):
        self.routes = routes
        self.requests: list[tuple[str, str]] = []

    def __call__(self, method, url, **kwargs):
        path = url.split("://", 1)[1].split("/", 1)[1]
        self.requests.append((method, "/" + path))
        answer = self.routes.get((method, "/" + path))
        if answer is None:
            raise AssertionError(f"unexpected {method} /{path}")
        return answer() if callable(answer) else answer


def candidate(id_, items=2, district="Centro", seller="Casa Aroma (sample)"):
    return {"id": id_, "sellerName": seller, "district": district, "itemCount": items}


class ClaimShipmentTest(unittest.TestCase):
    def routes(self, available):
        return Routes(
            {
                ("GET", "/orders/o1/shipments"): (
                    200,
                    [{"trackingCode": "OURS", "sellerName": "Casa Aroma (sample)"}],
                ),
                ("GET", "/courier/shipments/available?limit=100"): (200, available),
                **{
                    ("POST", f"/courier/shipments/{c['id']}/claim"): (
                        200,
                        {"id": c["id"], "trackingCode": c["id"].upper()},
                    )
                    for c in available
                },
                ("POST", "/courier/shipments/ours/claim"): (200, {"id": "ours", "trackingCode": "OURS"}),
                **{("POST", f"/courier/shipments/{c['id']}/release"): (200, {}) for c in available},
            }
        )

    def test_claims_newest_matching_first_and_touches_no_other_shipment(self):
        # Oldest first, as Balaio lists them; ours is the newest, the others belong to other orders.
        available = [
            candidate("old1"),
            candidate("pix", items=1),
            candidate("other", district="Batel"),
            candidate("old2"),
            candidate("ours"),
        ]
        call = self.routes(available)
        claimed = _claim_shipment(call, "o1", 2, lambda s: None)
        self.assertEqual(claimed["trackingCode"], "OURS")
        posts = [path for method, path in call.requests if method == "POST"]
        self.assertEqual(posts, ["/courier/shipments/ours/claim"])

    def test_releases_a_wrong_claim_and_keeps_looking(self):
        available = [candidate("ours"), candidate("newer")]  # another order with the same shape came later
        call = self.routes(available)
        claimed = _claim_shipment(call, "o1", 2, lambda s: None)
        self.assertEqual(claimed["trackingCode"], "OURS")
        posts = [path for method, path in call.requests if method == "POST"]
        self.assertEqual(
            posts,
            [
                "/courier/shipments/newer/claim",
                "/courier/shipments/newer/release",
                "/courier/shipments/ours/claim",
            ],
        )

    def test_not_available_raises(self):
        call = self.routes([candidate("x", items=1)])
        with self.assertRaisesRegex(SeedError, "OURS is not available"):
            _claim_shipment(call, "o1", 2, lambda s: None)


class PixTxidTest(unittest.TestCase):
    def test_finds_by_copy_paste(self):
        call = Routes(
            {
                ("GET", "/payments?limit=20"): (
                    200,
                    {
                        "data": [
                            {"id": "card"},
                            {"id": "p1", "pix": {"txid": "T1", "copyPaste": "AAA"}},
                            {"id": "p2", "pix": {"txid": "T2", "copyPaste": "BBB"}},
                        ]
                    },
                )
            }
        )
        self.assertEqual(_pix_txid(call, "BBB"), "T2")

    def test_no_match_raises(self):
        call = Routes({("GET", "/payments?limit=20"): (200, {"data": [{"id": "card"}]})})
        with self.assertRaisesRegex(SeedError, "not among"):
            _pix_txid(call, "ZZZ")


class PollTest(unittest.TestCase):
    def test_times_out_with_what_it_waited_for(self):
        sleeps: list[float] = []
        with self.assertRaisesRegex(SeedError, "timed out waiting for the order"):
            _poll(lambda: "PENDING", lambda v: v == "CONFIRMED", 2, sleeps.append, "the order")
        self.assertEqual(len(sleeps), 4)

    def test_returns_when_done(self):
        values = iter(["PENDING", "CONFIRMED"])
        self.assertEqual(
            _poll(lambda: next(values), lambda v: v == "CONFIRMED", 2, lambda s: None, "x"), "CONFIRMED"
        )


class SampleBuyerTest(unittest.TestCase):
    def test_sample_buyer_sends_a_cpf(self):
        bodies: dict[str, object] = {}

        def call(method, url, body=None, **kwargs):
            bodies[url.rsplit("/", 1)[1]] = body
            return (201, {"id": "c1"}) if method == "POST" else (200, {})

        _checkout(call, 1)
        self.assertEqual(BUYER["taxId"], "529.982.247-25")
        self.assertEqual(bodies["checkout"]["buyer"]["taxId"], "529.982.247-25")


AUTHORIZED = {
    "sellerId": "s1",
    "sellerName": "Casa Aroma (sample)",
    "status": "AUTHORIZED",
    "series": 1,
    "number": 7,
    "accessKey": "41261228374651000160550010000000071000000079",
}


class InvoiceLinesTest(unittest.TestCase):
    def test_seed_reports_the_invoice(self):
        answers = iter(
            [
                (200, {"id": "o1", "status": "CONFIRMED", "invoices": [{**AUTHORIZED, "status": "PENDING"}]}),
                (
                    200,
                    {
                        "id": "o1",
                        "status": "CONFIRMED",
                        "invoices": [
                            AUTHORIZED,
                            {
                                "sellerId": "s2",
                                "sellerName": "Oficina Norte (sample)",
                                "status": "SKIPPED",
                                "reason": "SELLER_NOT_SET_UP",
                            },
                        ],
                    },
                ),
            ]
        )
        call = Routes({("GET", "/orders/o1"): lambda: next(answers)})
        self.assertEqual(
            _invoice_lines(call, "o1", lambda s: None),
            [
                "Talão: NF-e 7 authorized for Casa Aroma (sample) (" + AUTHORIZED["accessKey"] + ")",
                "Talão: invoice for Oficina Norte (sample) skipped: SELLER_NOT_SET_UP",
            ],
        )
        self.assertEqual(len(call.requests), 2)

    def test_seed_tolerates_invoicing_off(self):
        call = Routes({("GET", "/orders/o1"): (200, {"id": "o1", "status": "CONFIRMED"})})
        self.assertEqual(_invoice_lines(call, "o1", lambda s: None), [])
        self.assertEqual(len(call.requests), 1)

    def test_seed_says_the_invoice_is_still_being_issued_after_20_seconds(self):
        pending = {"id": "o1", "status": "CONFIRMED", "invoices": [{**AUTHORIZED, "status": "PENDING"}]}
        call = Routes({("GET", "/orders/o1"): (200, pending)})
        sleeps: list[float] = []
        self.assertEqual(
            _invoice_lines(call, "o1", sleeps.append),
            ["Talão: the invoice for order o1 is still being issued; the order page will show it"],
        )
        self.assertEqual(sum(sleeps), 20)


HISTORY = {"seed": 4815162342, "firstDay": "2026-10-20", "lastDay": "2026-12-12", "days": 54, "payments": 782}


class SampleHistoryTest(unittest.TestCase):
    def line(self, answer):
        call = Routes({("POST", "/sample-history"): answer})
        line = _sample_history(call)
        self.assertEqual(call.requests, [("POST", "/sample-history")])
        return line

    def test_reports_the_history_with_its_seed(self):
        expected = "Vintém: sample history 20/10/2026–12/12/2026, 782 payments (seed 4815162342)"
        self.assertEqual(self.line((201, HISTORY)), expected)
        self.assertEqual(self.line((200, HISTORY)), expected)

    def test_says_when_the_stack_has_it_off(self):
        self.assertEqual(self.line((404, None)), "Vintém: sample history is off in this stack")

    def test_says_when_the_merchant_already_had_payments(self):
        self.assertEqual(
            self.line((409, {"type": "https://vintem.dev/problems/sample-history-unavailable"})),
            "Vintém: no sample history (the merchant already had payments)",
        )

    def test_other_answers_fail_the_seed(self):
        with self.assertRaisesRegex(SeedError, "sample history answered 503"):
            self.line((503, None))
