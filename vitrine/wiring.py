"""Registers Balaio's orders service as a webhook endpoint on Vintém, once."""

from __future__ import annotations

from vitrine.http import call
from vitrine.state import State

# Vintém's payments container reaches Balaio's orders port on the host.
WEBHOOK_URL = "http://host.docker.internal:8421/webhooks/vintem"
# Vintém's sample merchant, the one Balaio and Prosa use by default (a sandbox value from vintem's README).
SAMPLE_KEY = "vk_test_SamplePadariaCentralSandbox00001"
AUTH = {"Authorization": f"Bearer {SAMPLE_KEY}"}


class WiringError(RuntimeError):
    pass


def _check(status: int, body: object, what: str) -> None:
    if not 200 <= status < 300:
        raise WiringError(f"{what} answered {status}: {body}")


def ensure_webhook(payments_url: str, state: State) -> str:
    """Returns the whsec_ secret of Balaio's endpoint; creates the endpoint when Vintém lacks ours."""
    status, body = call("GET", f"{payments_url}/webhook-endpoints", headers=AUTH)
    _check(status, body, "GET /webhook-endpoints")
    endpoints = body["data"] if isinstance(body, dict) else body
    known = state.data.get("webhook")
    if known and any(endpoint["id"] == known["id"] for endpoint in endpoints):
        return known["secret"]

    if known:
        # Our endpoint is gone, so Vintém lost its data (a reset outside ./demo): its sample activity too.
        seeded = state.data.get("seeded", [])
        if "pay" in seeded:
            seeded.remove("pay")
    # Vintém shows a secret only once, so an endpoint we have no secret for is useless: replace it.
    for endpoint in endpoints:
        if endpoint["url"] == WEBHOOK_URL:
            status, body = call("DELETE", f"{payments_url}/webhook-endpoints/{endpoint['id']}", headers=AUTH)
            _check(status, body, "DELETE /webhook-endpoints")
    status, body = call("POST", f"{payments_url}/webhook-endpoints", headers=AUTH, body={"url": WEBHOOK_URL})
    _check(status, body, "POST /webhook-endpoints")
    state.data["webhook"] = {"id": body["id"], "secret": body["secret"]}
    state.save()
    return body["secret"]
