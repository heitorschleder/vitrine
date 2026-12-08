"""`./demo journey`: the whole buyer journey across the four showcases, checked step by step.

A buyer orders coffee on Balaio and gets a Pix code; Ana, a Vintém wallet holder, pays it from the wallet;
Balaio confirms the order and Talão authorizes its invoice; the sample courier picks the package up and
sends a GPS point; tracking shows it; Prosa's copilot says where the order is and proposes a full refund,
which the operator confirms; then every showcase must show the refund: Vintém's payment, Ana's balance,
Balaio's order, Talão's invoice and the package.

Each step depends on the one before, so after the first failure the rest are skipped.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from vitrine.http import Unreachable
from vitrine.http import call as http_call
from vitrine.seed import (
    COFFEE,
    COURIER_AUTH,
    ORDERS,
    PAYMENTS,
    SHIPPING,
    SeedError,
    _checkout,
    _claim_shipment,
    _expect,
    _poll,
    _run_id,
)
from vitrine.wiring import AUTH as MERCHANT_AUTH

WALLET = "http://localhost:8413"
TALAO_HEALTH = "http://127.0.0.1:8430/actuator/health"
AGENT = "http://127.0.0.1:8611"
ADMIN_AUTH = {"Authorization": "Bearer sandbox-admin-token"}
OPERATOR_AUTH = {"Authorization": "Bearer sandbox-operator-token"}
# Ana Lima (sample), a wallet holder Vintém's compose seeds; sandbox values from vintem's README.
ANA = {"document": "52998224725", "password": "vintem-sandbox"}
RESTOCK_UNITS = 10
# A copilot turn on a 7B model on the host takes 10-50 s; on the CPU in Docker, longer.
COPILOT_TIMEOUT_S = 180
# Webhooks and Kafka consumers carry the refund to Balaio, Talão and shipping within seconds; the
# reconciler is the fallback when the webhook is lost.
SETTLE_S = 60


class StepFailed(SeedError):
    pass


Call = Callable[..., tuple[int, Any]]


@dataclass
class Journey:
    run: str
    call: Call
    sleep: Callable[[float], None]
    order_id: str = ""
    total: int = 0
    copy_paste: str = ""
    token: str = ""
    balance_before: int = 0
    payment_id: str = ""
    shipment_id: str = ""
    tracking_code: str = ""
    conversation_id: str = ""
    action_id: str = ""

    def key(self, step: str) -> dict[str, str]:
        return {"Idempotency-Key": f"vitrine-journey-{self.run}-{step}"}

    def wallet(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    def order(self) -> dict:
        return _expect(self.call("GET", f"{ORDERS}/orders/{self.order_id}"), "order", 200)

    def balance(self) -> int:
        return int(
            _expect(self.call("GET", f"{WALLET}/me", headers=self.wallet()), "wallet /me", 200)[
                "balanceMinor"
            ]
        )

    def wait_for(self, fetch: Callable[[], Any], done: Callable[[Any], bool], seconds: int, what: str) -> Any:
        try:
            return _poll(fetch, done, seconds, self.sleep, what)
        except SeedError as error:
            raise StepFailed(f"{error} ({seconds} s)") from error


def brl(minor: int) -> str:
    reais, cents = divmod(minor, 100)
    return f"R$ {reais:,}".replace(",", ".") + f",{cents:02d}"


def _stock(j: Journey) -> str:
    url = f"{ORDERS}/admin/stock/{COFFEE}"
    available = _expect(j.call("GET", url, headers=ADMIN_AUTH), "stock", 200)["available"]
    if available >= 1:
        return f"{available} packs of coffee available"
    _expect(
        j.call(
            "POST",
            f"{url}/adjustments",
            headers=ADMIN_AUTH | j.key("restock"),
            body={"delta": RESTOCK_UNITS, "reason": "vitrine journey restock (sample)"},
        ),
        "stock adjustment",
        200,
        201,
    )
    return f"coffee was sold out; restocked {RESTOCK_UNITS} packs"


def _order(j: Journey) -> str:
    order = _checkout(j.call, 1)
    j.order_id, j.total = order["id"], int(order["totalMinor"])
    pending = _expect(
        j.call(
            "POST",
            f"{ORDERS}/orders/{j.order_id}/payments",
            headers=j.key("order-pix"),
            body={"method": "PIX"},
        ),
        "Pix order payment",
        202,
    )
    j.copy_paste = pending["payment"]["pix"]["copyPaste"]
    return f"order {j.order_id}, {brl(j.total)}, Pix code issued"


def _sign_in(j: Journey) -> str:
    session = _expect(j.call("POST", f"{WALLET}/sessions", body=ANA), "wallet sign-in", 200, 201)
    j.token = session["token"]
    j.balance_before = j.balance()
    return f"balance {brl(j.balance_before)}"


def _read_code(j: Journey) -> str:
    read = _expect(
        j.call("POST", f"{WALLET}/pix/codes/read", headers=j.wallet(), body={"copyPaste": j.copy_paste}),
        "reading the Pix code",
        200,
    )
    charge = read.get("charge") or {}
    if (
        read.get("kind") != "CHARGE"
        or charge.get("amountMinor") != j.total
        or charge.get("status") != "PENDING"
    ):
        raise StepFailed(f"expected a PENDING charge of {brl(j.total)}, the wallet read {read}")
    return f"charge from {charge['merchantName']}, {brl(charge['amountMinor'])}"


def _pay(j: Journey) -> str:
    paid = _expect(
        j.call(
            "POST",
            f"{WALLET}/pix/charge-payments",
            headers=j.wallet() | j.key("wallet-pay"),
            body={"copyPaste": j.copy_paste},
        ),
        "paying the charge",
        200,
        201,
    )
    if paid["status"] != "COMPLETED":
        raise StepFailed(f"the wallet payment is {paid['status']}, expected COMPLETED")
    j.payment_id = paid["paymentId"]
    balance = j.balance()
    if balance != j.balance_before - j.total:
        raise StepFailed(f"Ana's balance is {brl(balance)}, expected {brl(j.balance_before - j.total)}")
    return f"Vintém payment {j.payment_id}; Ana's balance {brl(balance)}"


def _confirmed(j: Journey) -> str:
    started = time.monotonic()
    j.wait_for(j.order, lambda o: o["status"] == "CONFIRMED", 15, "the order to be CONFIRMED")
    return f"CONFIRMED {time.monotonic() - started:.1f} s after payment"


def _invoice(j: Journey) -> str:
    # Balaio retries invoicing while Talão is down, so a stopped Talão would only look like a slow invoice.
    _expect(j.call("GET", TALAO_HEALTH, timeout=5), "Talão health", 200)
    order = j.wait_for(
        j.order,
        lambda o: bool(o.get("invoices")) and all(i["status"] != "PENDING" for i in o["invoices"]),
        30,
        "the order's invoice (was Balaio started with Talão? ./demo up wires them)",
    )
    invoices = order["invoices"]
    if any(i["status"] != "AUTHORIZED" for i in invoices):
        raise StepFailed("invoices are " + ", ".join(f"{i['sellerName']} {i['status']}" for i in invoices))
    return ", ".join(f"NF-e {i['number']} AUTHORIZED for {i['sellerName']}" for i in invoices)


def _courier(j: Journey) -> str:
    claimed = _claim_shipment(j.call, j.order_id, 1, j.sleep)
    j.shipment_id, j.tracking_code = claimed["id"], claimed["trackingCode"]
    base = f"{SHIPPING}/courier/shipments/{j.shipment_id}"
    _expect(j.call("POST", f"{base}/pickup", headers=COURIER_AUTH), "pickup", 200)
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _expect(
        j.call(
            "POST",
            f"{base}/positions",
            headers=COURIER_AUTH,
            body={"positions": [{"lat": -25.4284, "lng": -49.2733, "recordedAt": now}]},
        ),
        "GPS position",
        200,
        201,
        202,
        204,
    )
    return f"package {j.tracking_code} claimed, picked up, one GPS point in Curitiba"


def _tracking(j: Journey) -> str:
    view = _expect(j.call("GET", f"{SHIPPING}/tracking/{j.tracking_code}"), "tracking", 200)
    if view.get("status") != "PICKED_UP" or not view.get("currentPosition"):
        raise StepFailed(f"tracking shows {view.get('status')} with no live position")
    city = (view.get("destination") or {}).get("city", "?")
    return f"PICKED_UP, live position shown, on its way to {city}"


def _ask(j: Journey, text: str) -> dict:
    return _expect(
        j.call(
            "POST",
            f"{AGENT}/conversations/{j.conversation_id}/messages",
            headers=OPERATOR_AUTH,
            body={"text": text},
            timeout=COPILOT_TIMEOUT_S,
        ),
        "copilot",
        200,
    )


def _short(text: str, limit: int = 160) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _copilot_tracks(j: Journey) -> str:
    j.conversation_id = _expect(
        j.call("POST", f"{AGENT}/conversations", headers=OPERATOR_AUTH), "new conversation", 200, 201
    )["id"]
    turn = _ask(j, f"Where is order {j.order_id}?")
    tracked = [c for c in turn["toolCalls"] if c["name"] == "track_order" and not c.get("isError")]
    if not tracked or not turn["reply"].strip():
        raise StepFailed(f"the copilot did not look the order up: {_short(turn['reply'])!r}")
    return f'"{_short(turn["reply"])}"'


def _copilot_proposes(j: Journey) -> str:
    asks = [
        f"The buyer cancelled order {j.order_id}."
        f" Refund the full {brl(j.total)} on Vintém payment {j.payment_id}.",
        f"Call propose_refund with paymentId {j.payment_id} and amountMinor {j.total}.",
    ]
    reply = ""
    for text in asks:
        turn = _ask(j, text)
        reply = turn["reply"]
        for action in turn["actions"]:
            if (
                action.get("kind") == "refund"
                and action.get("status") == "PENDING"
                and action.get("paymentId") == j.payment_id
                and action.get("amountMinor") == j.total
            ):
                j.action_id = action["id"]
                return f"refund of {brl(j.total)} proposed, waiting for the operator"
    raise StepFailed(
        f"no refund of {brl(j.total)} proposed after {len(asks)} asks; last reply: {_short(reply)!r}"
    )


def _operator_confirms(j: Journey) -> str:
    action = _expect(
        j.call("POST", f"{AGENT}/actions/{j.action_id}/confirm", headers=OPERATOR_AUTH, timeout=30),
        "confirming the refund",
        200,
    )
    if action["status"] != "EXECUTED":
        raise StepFailed(f"the refund action is {action['status']}: {action.get('error')}")
    return "EXECUTED"


def _vintem_refunded(j: Journey) -> str:
    payment = _expect(
        j.call("GET", f"{PAYMENTS}/payments/{j.payment_id}", headers=MERCHANT_AUTH), "Vintém payment", 200
    )
    if payment["status"] != "REFUNDED":
        raise StepFailed(f"Vintém shows {payment['status']}")
    return "REFUNDED"


def _balance_restored(j: Journey) -> str:
    balance = j.wait_for(j.balance, lambda b: b == j.balance_before, 10, "Ana's balance to be restored")
    return f"back to {brl(balance)}"


def _order_refunded(j: Journey) -> str:
    order = j.wait_for(j.order, lambda o: o["status"] == "REFUNDED", SETTLE_S, "the order to be REFUNDED")
    if order.get("refundedMinor") != j.total:
        raise StepFailed(f"refunded {brl(order.get('refundedMinor') or 0)} of {brl(j.total)}")
    return f"REFUNDED, {brl(j.total)}"


def _invoice_cancelled(j: Journey) -> str:
    order = j.wait_for(
        j.order,
        lambda o: all(i["status"] == "CANCELLED" for i in o.get("invoices") or []),
        SETTLE_S,
        "the invoice to be CANCELLED",
    )
    return ", ".join(f"NF-e {i['number']} CANCELLED" for i in order["invoices"])


def _shipment_handled(j: Journey) -> str:
    def fetch() -> list:
        return _expect(j.call("GET", f"{SHIPPING}/orders/{j.order_id}/shipments"), "shipments", 200)

    shipments = j.wait_for(
        fetch,
        lambda ss: bool(ss) and all(s["status"] == "CANCELLED" or s.get("returnToSeller") for s in ss),
        SETTLE_S,
        "the package to be cancelled or sent back",
    )
    return ", ".join(
        f"{s['trackingCode']} cancelled"
        if s["status"] == "CANCELLED"
        else f"{s['trackingCode']} flagged: return to seller"
        for s in shipments
    )


@dataclass(frozen=True)
class Step:
    title: str
    run: Callable[[Journey], str]


STEPS = [
    Step("Balaio has coffee in stock", _stock),
    Step("A buyer orders on Balaio and gets a Pix code", _order),
    Step("Ana signs in to her Vintém wallet", _sign_in),
    Step("The wallet reads the code as a merchant charge", _read_code),
    Step("Ana pays it from the wallet", _pay),
    Step("Balaio confirms the order", _confirmed),
    Step("Talão authorizes the invoice", _invoice),
    Step("The courier claims, picks up and sends GPS", _courier),
    Step("Tracking shows the package on its way", _tracking),
    Step("Prosa's copilot says where the order is", _copilot_tracks),
    Step("The copilot proposes a full refund", _copilot_proposes),
    Step("The operator confirms the refund", _operator_confirms),
    Step("Vintém shows the payment REFUNDED", _vintem_refunded),
    Step("Ana's balance is restored", _balance_restored),
    Step("Balaio marks the order REFUNDED", _order_refunded),
    Step("Talão cancels the invoice", _invoice_cancelled),
    Step("Shipping cancels or flags the package", _shipment_handled),
]


def run_journey(
    out: Callable[[str], None],
    call: Call = http_call,
    sleep: Callable[[float], None] = time.sleep,
    run_id: str | None = None,
) -> int:
    """Runs every step against the running showcases; 0 when all pass, 1 otherwise."""
    j = Journey(run=run_id or _run_id(), call=call, sleep=sleep)
    out(f"Journey {j.run} against the running showcases")
    passed = 0
    failed = False
    try:
        for number, step in enumerate(STEPS, 1):
            label = f"{number:2}. {step.title}"
            if failed:
                out(f"SKIP  {label}")
                continue
            try:
                detail = step.run(j)
            except (SeedError, Unreachable) as error:
                out(f"FAIL  {label}: {error}")
                failed = True
                continue
            except (KeyError, TypeError, IndexError, ValueError, AttributeError) as error:
                out(f"FAIL  {label}: unexpected answer ({error!r})")
                failed = True
                continue
            out(f"PASS  {label}: {detail}")
            passed += 1
    finally:
        if j.token:
            with contextlib.suppress(Unreachable):
                j.call("DELETE", f"{WALLET}/sessions/current", headers=j.wallet())
    if failed:
        out(f"Journey failed: {passed} of {len(STEPS)} steps passed")
        return 1
    out(f"Journey passed: {passed} of {len(STEPS)} steps")
    return 0
