import unittest

from vitrine.seed import SeedError, _claim_shipment, _pix_txid, _poll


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
