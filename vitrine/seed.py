"""Sample activity through the real APIs, so the dashboards and the tracking page have something to show.

Every description, buyer and address here is sample data, and the payments use Vintém's sandbox cards.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from vitrine.http import call as http_call
from vitrine.state import State
from vitrine.wiring import AUTH as VINTEM_AUTH

Call = Callable[..., tuple[int, Any]]

PAYMENTS = "http://localhost:8411"
ORDERS = "http://localhost:8421"
SHIPPING = "http://localhost:8422"
COURIER_AUTH = {"Authorization": "Bearer ck_test_SampleCourierJoaoSandbox00000001"}
CARD_ORDER_UNITS = 2
COFFEE = "00000000-0000-4000-b200-000000000002"
CARD_OK = {
    "number": "4111111111111111",
    "expMonth": 12,
    "expYear": 2030,
    "cvc": "123",
    "holderName": "Ana Lima",
}
CARD_DECLINED = {**CARD_OK, "number": "4000000000070005"}
# A valid sample CPF (check digits right); Balaio puts it on the order's invoice.
BUYER = {"name": "Ana Lima (sample)", "email": "ana@example.com", "taxId": "529.982.247-25"}
ADDRESS = {
    "street": "Rua das Flores",
    "number": "120",
    "district": "Centro",
    "city": "Curitiba",
    "state": "PR",
    "postalCode": "80010-000",
}


class SeedError(RuntimeError):
    pass


class PollTimeout(SeedError):
    pass


def _expect(result: tuple[int, Any], what: str, *statuses: int) -> Any:
    status, body = result
    if status not in statuses:
        raise SeedError(f"{what} answered {status}: {body}")
    return body


def _key(run_id: str, step: str) -> dict[str, str]:
    return {"Idempotency-Key": f"vitrine-{run_id}-{step}"}


def _run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%d%H%M%S")


def _day(iso: str) -> str:
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d/%m/%Y")


def _sample_history(call: Call) -> str:
    """Asks Vintém for the sample merchant's generated history (written at startup in compose); one line."""
    # A history not yet written takes a few seconds; one that exists comes back at once.
    status, body = call("POST", f"{PAYMENTS}/sample-history", headers=VINTEM_AUTH, body={}, timeout=120)
    if status in (200, 201):
        return (
            f"Vintém: sample history {_day(body['firstDay'])}–{_day(body['lastDay'])}, "
            f"{body['payments']} payments (seed {body['seed']})"
        )
    if status == 404:
        return "Vintém: sample history is off in this stack"
    if status == 409:
        return "Vintém: no sample history (the merchant already had payments)"
    raise SeedError(f"sample history answered {status}: {body}")


def seed_pay(state: State, call: Call = http_call, run_id: str | None = None) -> list[str]:
    run = run_id or _run_id()
    # Before the live payments below: Vintém writes history only for a merchant with none yet.
    history = _sample_history(call)
    card = _expect(
        call(
            "POST",
            f"{PAYMENTS}/payments/card",
            headers=VINTEM_AUTH | _key(run, "card"),
            body={
                "amountMinor": 12000,
                "currency": "BRL",
                "description": "Sample order 2001 (sample)",
                "card": CARD_OK,
            },
        ),
        "card payment",
        200,
        201,
    )
    _expect(
        call("POST", f"{PAYMENTS}/payments/{card['id']}/capture", headers=VINTEM_AUTH | _key(run, "capture")),
        "capture",
        200,
        201,
    )
    _expect(
        call(
            "POST",
            f"{PAYMENTS}/payments/{card['id']}/refunds",
            headers=VINTEM_AUTH | _key(run, "refund"),
            body={"amountMinor": 2000},
        ),
        "refund",
        200,
        201,
    )
    pix = _expect(
        call(
            "POST",
            f"{PAYMENTS}/payments/pix",
            headers=VINTEM_AUTH | _key(run, "pix"),
            body={"amountMinor": 4590, "currency": "BRL", "description": "Sample order 2002 (sample)"},
        ),
        "Pix charge",
        200,
        201,
    )
    _expect(
        call("POST", f"{PAYMENTS}/sandbox/pix/{pix['pix']['txid']}/pay"), "sandbox Pix payment", 200, 201, 204
    )
    declined = _expect(
        call(
            "POST",
            f"{PAYMENTS}/payments/card",
            headers=VINTEM_AUTH | _key(run, "declined"),
            body={
                "amountMinor": 8990,
                "currency": "BRL",
                "description": "Sample order 2003 (sample)",
                "card": CARD_DECLINED,
            },
        ),
        "declined card payment",
        200,
        201,
    )
    return [
        history,
        f"Vintém: card R$ 120,00 captured, R$ 20,00 refunded ({card['id']})",
        f"Vintém: Pix R$ 45,90 paid ({pix['id']})",
        f"Vintém: card R$ 89,90 {declined['status'].lower()} ({declined['id']})",
    ]


def _checkout(call: Call, quantity: int) -> dict:
    cart = _expect(call("POST", f"{ORDERS}/carts"), "new cart", 200, 201)
    _expect(
        call("PUT", f"{ORDERS}/carts/{cart['id']}/items/{COFFEE}", body={"quantity": quantity}),
        "cart item",
        200,
    )
    return _expect(
        call(
            "POST", f"{ORDERS}/carts/{cart['id']}/checkout", body={"buyer": BUYER, "shippingAddress": ADDRESS}
        ),
        "checkout",
        200,
        201,
    )


def _poll(
    fetch: Callable[[], Any],
    done: Callable[[Any], bool],
    seconds: int,
    sleep: Callable[[float], None],
    what: str,
) -> Any:
    for _ in range(seconds * 2):
        value = fetch()
        if done(value):
            return value
        sleep(0.5)
    raise PollTimeout(f"timed out waiting for {what}")


def _pix_txid(call: Call, copy_paste: str) -> str:
    payments = _expect(call("GET", f"{PAYMENTS}/payments?limit=20", headers=VINTEM_AUTH), "payment list", 200)
    for payment in payments["data"]:
        if (payment.get("pix") or {}).get("copyPaste") == copy_paste:
            return payment["pix"]["txid"]
    raise SeedError("the Pix charge Balaio created is not among Vintém's latest 20 payments")


def _invoice_lines(call: Call, order_id: str, sleep: Callable[[float], None]) -> list[str]:
    """What Talão issued for this confirmed order, once no invoice is pending.

    Balaio issues invoices from its own Kafka consumer, so they appear a moment after confirmation. The
    order has no `invoices` when Balaio runs without TALAO_URL; then there is nothing to report.
    """
    try:
        order = _poll(
            lambda: _expect(call("GET", f"{ORDERS}/orders/{order_id}"), "order", 200),
            lambda order: all(invoice["status"] != "PENDING" for invoice in order.get("invoices") or []),
            20,
            sleep,
            "the order's invoices",
        )
    except PollTimeout:
        return [f"Talão: the invoice for order {order_id} is still being issued; the order page will show it"]
    lines = []
    for invoice in order.get("invoices") or []:
        if invoice["status"] == "AUTHORIZED":
            lines.append(
                f"Talão: NF-e {invoice['number']} authorized for {invoice['sellerName']}"
                f" ({invoice['accessKey']})"
            )
        else:
            reason = f": {invoice['reason']}" if invoice.get("reason") else ""
            lines.append(f"Talão: invoice for {invoice['sellerName']} {invoice['status'].lower()}{reason}")
    return lines


def _claim_shipment(call: Call, order_id: str, item_count: int, sleep: Callable[[float], None]) -> dict:
    """Claims this order's package as the sample courier.

    The available list hides tracking codes, so the only proof is claiming. Every claim or release is a
    tracking event on that shipment, so try only packages shaped like ours (seller, district, item count),
    newest first: ours was created a moment ago, and the list is oldest first.
    """
    shipments = _poll(
        lambda: _expect(call("GET", f"{SHIPPING}/orders/{order_id}/shipments"), "shipments", 200),
        bool,
        10,
        sleep,
        "the order's shipment",
    )
    ours = shipments[0]
    available = _expect(
        call("GET", f"{SHIPPING}/courier/shipments/available?limit=100", headers=COURIER_AUTH),
        "available shipments",
        200,
    )
    for candidate in reversed(available):
        if (candidate.get("sellerName"), candidate.get("district"), candidate.get("itemCount")) != (
            ours["sellerName"],
            ADDRESS["district"],
            item_count,
        ):
            continue
        claimed = _expect(
            call("POST", f"{SHIPPING}/courier/shipments/{candidate['id']}/claim", headers=COURIER_AUTH),
            "claim",
            200,
            409,
        )
        if not isinstance(claimed, dict) or "trackingCode" not in claimed:
            continue  # another courier won it
        if claimed["trackingCode"] == ours["trackingCode"]:
            return claimed
        _expect(
            call("POST", f"{SHIPPING}/courier/shipments/{candidate['id']}/release", headers=COURIER_AUTH),
            "release",
            200,
        )
    raise SeedError(f"shipment {ours['trackingCode']} is not available to the sample courier")


def seed_market(
    state: State,
    call: Call = http_call,
    sleep: Callable[[float], None] = time.sleep,
    run_id: str | None = None,
) -> list[str]:
    run = run_id or _run_id()
    card_order = _checkout(call, CARD_ORDER_UNITS)
    paid = _expect(
        call(
            "POST",
            f"{ORDERS}/orders/{card_order['id']}/payments",
            headers=_key(run, "order-card"),
            body={"method": "CARD", "card": CARD_OK},
        ),
        "card order payment",
        200,
    )
    if paid["status"] != "CONFIRMED":
        raise SeedError(f"card order is {paid['status']}, expected CONFIRMED")

    pix_order = _checkout(call, 1)
    pending = _expect(
        call(
            "POST",
            f"{ORDERS}/orders/{pix_order['id']}/payments",
            headers=_key(run, "order-pix"),
            body={"method": "PIX"},
        ),
        "Pix order payment",
        202,
    )
    txid = _pix_txid(call, pending["payment"]["pix"]["copyPaste"])
    _expect(call("POST", f"{PAYMENTS}/sandbox/pix/{txid}/pay"), "sandbox Pix payment", 200, 201, 204)
    started = time.monotonic()
    _poll(
        lambda: _expect(call("GET", f"{ORDERS}/orders/{pix_order['id']}"), "order", 200),
        lambda order: order["status"] == "CONFIRMED",
        15,
        sleep,
        "the Pix order to be confirmed",
    )
    confirmed_in = time.monotonic() - started

    shipment = _claim_shipment(call, card_order["id"], CARD_ORDER_UNITS, sleep)
    _expect(
        call("POST", f"{SHIPPING}/courier/shipments/{shipment['id']}/pickup", headers=COURIER_AUTH),
        "pickup",
        200,
    )
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    _expect(
        call(
            "POST",
            f"{SHIPPING}/courier/shipments/{shipment['id']}/positions",
            headers=COURIER_AUTH,
            body={"positions": [{"lat": -25.4284, "lng": -49.2733, "recordedAt": now}]},
        ),
        "position",
        200,
        201,
        202,
        204,
    )

    # Last, so the Pix order and the courier steps give Balaio time to issue the card order's invoices.
    invoices = _invoice_lines(call, card_order["id"], sleep)

    state.data["sample_order"] = card_order["id"]
    return [
        f"Balaio: order {card_order['id']} paid by card, package {shipment['trackingCode']} on its way",
        f"Balaio: order {pix_order['id']} paid by Pix, confirmed {confirmed_in:.1f} s after payment",
        *invoices,
        f"Order page: http://localhost:8423/orders/{card_order['id']}",
    ]
