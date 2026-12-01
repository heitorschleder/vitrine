import unittest

from vitrine.stacks import resolve


class ResolveTest(unittest.TestCase):
    def test_resolve_market_pulls_pay_first(self):
        self.assertEqual([s.key for s in resolve(["market"])], ["pay", "market"])

    def test_resolve_all_orders_by_dependency(self):
        self.assertEqual([s.key for s in resolve(["all"])], ["pay", "fiscal", "market", "assist"])

    def test_resolve_dedupes(self):
        self.assertEqual([s.key for s in resolve(["assist", "pay"])], ["pay", "market", "assist"])

    def test_fiscal_starts_before_market(self):
        # Balaio's orders service is told where Talão is, so Talão comes first whatever order is asked for.
        self.assertEqual([s.key for s in resolve(["market", "fiscal"])], ["pay", "fiscal", "market"])

    def test_market_alone_does_not_start_fiscal(self):
        self.assertNotIn("fiscal", [s.key for s in resolve(["market"])])
        self.assertNotIn("fiscal", [s.key for s in resolve(["assist"])])

    def test_resolve_fiscal_alone(self):
        self.assertEqual([s.key for s in resolve(["fiscal"])], ["fiscal"])

    def test_resolve_unknown_raises(self):
        with self.assertRaisesRegex(
            ValueError, "unknown showcase 'shop'; choose pay, fiscal, market, assist or all"
        ):
            resolve(["shop"])
