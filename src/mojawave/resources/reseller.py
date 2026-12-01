"""Reseller resource: manage customers attached to you.

Only available to accounts MojaWave has made a reseller (others get 403), and the
API key needs the ``reseller:manage`` permission.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Mapping, Optional, Sequence, cast

from .._transport import Transport


def _obj(data: Any) -> Dict[str, Any]:
    return cast(Dict[str, Any], data)


def _list(data: Any) -> List[Dict[str, Any]]:
    return cast(List[Dict[str, Any]], data)


def _tiers(tiers: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    return [{"min_credits": t["min_credits"], "price_per_credit": str(t["price_per_credit"])} for t in tiers]


class ResellerResource:
    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    def customers(self) -> List[Dict[str, Any]]:
        """Customers attached to you."""
        return _list(self._transport.request("GET", "/reseller/customers"))

    def create_customer(
        self,
        *,
        name: str,
        owner_name: str,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        business_type: Optional[str] = None,
        managed_by_reseller: bool = False,
        external_ref: Optional[str] = None,
        prices: Optional[Sequence[Mapping[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Create a customer.

        managed_by_reseller=True: a customer you fully manage. email is optional, phone (a
        Tanzanian number) required, and no MojaWave login is created (MojaWave never emails
        it). Otherwise email is required and its owner gets a password-setup email.
        external_ref: your own id; creating again with it returns the same customer.
        prices: SMS retail card, set in the same transaction.
        """
        body: Dict[str, Any] = {"name": name, "owner_name": owner_name}
        for key, value in (("email", email), ("phone", phone), ("business_type", business_type),
                           ("external_ref", external_ref)):
            if value is not None:
                body[key] = value
        if managed_by_reseller:
            body["managed_by_reseller"] = True
        if prices is not None:
            body["prices"] = _tiers(prices)
        return _obj(self._transport.request("POST", "/reseller/customers", json=body))

    def customer_by_external_ref(self, external_ref: str) -> Optional[Dict[str, Any]]:
        """The customer you created with this external ref, or None."""
        found = _list(self._transport.request("GET", "/reseller/customers", params={"external_ref": external_ref}))
        return found[0] if found else None

    def customer(self, customer_id: str) -> Dict[str, Any]:
        return _obj(self._transport.request("GET", f"/reseller/customers/{customer_id}"))

    def set_prices(
        self,
        customer_id: str,
        tiers: Sequence[Mapping[str, Any]],
        channel: str = "sms",
    ) -> None:
        """Set what a customer pays per credit. Refused below your own cost."""
        body = {
            "channel": channel,
            "tiers": [
                {"min_credits": t["min_credits"], "price_per_credit": str(t["price_per_credit"])}
                for t in tiers
            ],
        }
        self._transport.request("PUT", f"/reseller/customers/{customer_id}/prices", json=body)

    def transfer(
        self,
        customer_id: str,
        *,
        credits: int,
        service_type: str = "sms",
        note: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Move credits from your wallet to a customer's. Safe to retry with the same key."""
        body: Dict[str, Any] = {"credits": credits, "service_type": service_type}
        if note is not None:
            body["note"] = note
        return _obj(self._transport.request(
            "POST",
            f"/reseller/customers/{customer_id}/wallet/transfer",
            json=body,
            extra_headers={"Idempotency-Key": idempotency_key or str(uuid.uuid4())},
        ))

    def usage(self, customer_id: str, days: int = 30) -> Dict[str, Any]:
        return _obj(self._transport.request(
            "GET", f"/reseller/customers/{customer_id}/usage", params={"days": days}
        ))

    def prices(self, customer_id: str, channel: str = "sms") -> Dict[str, Any]:
        """What a customer pays now, and its source (retail, retail_default or standard)."""
        return _obj(self._transport.request("GET", f"/reseller/customers/{customer_id}/prices",
                                            params={"channel": channel}))

    def default_prices(self, channel: str = "sms") -> Dict[str, Any]:
        return _obj(self._transport.request("GET", "/reseller/prices/default-retail", params={"channel": channel}))

    def set_default_prices(self, tiers: Sequence[Mapping[str, Any]], channel: str = "sms") -> None:
        """What every customer of yours without its own card pays. Refused below your cost."""
        self._transport.request("PUT", "/reseller/prices/default-retail",
                                json={"channel": channel, "tiers": _tiers(tiers)})

    def clear_default_prices(self, channel: str = "sms") -> None:
        self._transport.request("DELETE", "/reseller/prices/default-retail", params={"channel": channel})

    def transfers(
        self,
        *,
        customer_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Your transfers, newest first. With idempotency_key: the transfer made with it, if any."""
        params = {k: v for k, v in (("customer_id", customer_id), ("idempotency_key", idempotency_key),
                                    ("cursor", cursor), ("limit", limit)) if v is not None}
        return _obj(self._transport.request("GET", "/reseller/transfers", params=params))

    def get_transfer(self, transfer_id: str) -> Dict[str, Any]:
        return _obj(self._transport.request("GET", f"/reseller/transfers/{transfer_id}"))

    def reverse_transfer(
        self,
        transfer_id: str,
        *,
        credits: int,
        reason: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Take back unspent credits of a transfer (within 30 days; partials allowed)."""
        body: Dict[str, Any] = {"credits": credits}
        if reason is not None:
            body["reason"] = reason
        return _obj(self._transport.request(
            "POST", f"/reseller/transfers/{transfer_id}/reverse", json=body,
            extra_headers={"Idempotency-Key": idempotency_key or str(uuid.uuid4())},
        ))

    def close_customer(self, customer_id: str, *, unused_credits: str = "return_to_reseller",
                       reason: Optional[str] = None) -> Dict[str, Any]:
        """Close a customer you manage: sending stops; unused credits return to you (or are forfeited)."""
        body: Dict[str, Any] = {"unused_credits": unused_credits}
        if reason is not None:
            body["reason"] = reason
        return _obj(self._transport.request("POST", f"/reseller/customers/{customer_id}/close", json=body))

    def detach_customer(self, customer_id: str, *, email: Optional[str] = None,
                        owner_name: Optional[str] = None) -> Dict[str, Any]:
        """Release a customer as an independent MojaWave customer (a managed one needs an email)."""
        body = {k: v for k, v in (("email", email), ("owner_name", owner_name)) if v is not None}
        return _obj(self._transport.request("POST", f"/reseller/customers/{customer_id}/detach", json=body))

    def set_low_balance_threshold(self, customer_id: str, threshold: int, service_type: str = "sms") -> None:
        """Below this balance the customer's wallet sends credits.low (to it and to you)."""
        self._transport.request("PUT", f"/reseller/customers/{customer_id}/low-balance-threshold",
                                json={"threshold": threshold, "service_type": service_type})

    def set_default_low_balance_threshold(self, threshold: int, *, service_type: str = "sms",
                                          apply_to_existing: bool = False) -> Dict[str, Any]:
        """Default threshold for customers you create; apply_to_existing also updates current ones."""
        return _obj(self._transport.request("PUT", "/reseller/low-balance-threshold", json={
            "threshold": threshold, "service_type": service_type, "apply_to_existing": apply_to_existing}))

    def commissions(self) -> Dict[str, Any]:
        """Commissions earned when your customers buy credits directly from MojaWave."""
        return _obj(self._transport.request("GET", "/reseller/commissions"))
