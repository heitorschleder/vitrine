import unittest

from vitrine.stacks import resolve


class ResolveTest(unittest.TestCase):
    def test_resolve_market_pulls_pay_first(self):
        self.assertEqual([s.key for s in resolve(["market"])], ["pay", "market"])

    def test_resolve_all_orders_by_dependency(self):
        self.assertEqual([s.key for s in resolve(["all"])], ["pay", "market", "assist"])

    def test_resolve_dedupes(self):
        self.assertEqual([s.key for s in resolve(["assist", "pay"])], ["pay", "market", "assist"])

    def test_resolve_unknown_raises(self):
        with self.assertRaisesRegex(ValueError, "unknown showcase 'shop'; choose pay, market, assist or all"):
            resolve(["shop"])
