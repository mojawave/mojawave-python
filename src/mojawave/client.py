"""The public :class:`MojaWave` client — the main entry point to the SDK."""

from __future__ import annotations

import os
from typing import Optional

import requests

from ._transport import DEFAULT_BASE_URL, RateLimit, Transport
from .resources import CreditsResource, ResellerResource, SMSResource

# Environments share a host; the key prefix (sk_live_ / sk_test_) selects live
# vs. sandbox server-side. We keep the enum for clarity and forward-compat.
_ENVIRONMENTS = {"live", "sandbox"}

#: Header a reseller sends to act as one of its customers.
ON_BEHALF_HEADER = "X-MojaWave-On-Behalf-Of"


class MojaWave:
    """Client for the MojaWave REST API.

    Example:
        >>> from mojawave import MojaWave
        >>> client = MojaWave(api_key="sk_test_mw_...")
        >>> msg = client.sms.send(to="+255712345678", message="Hi!")
        >>> print(msg.status)

    Args:
        api_key: Your MojaWave API key. Falls back to the ``MOJAWAVE_API_KEY``
            environment variable when omitted.
        environment: ``"live"`` or ``"sandbox"``. Informational; the key prefix
            is what actually selects the environment server-side.
        base_url: Override the API base URL (useful for testing/self-hosting).
        timeout: Per-request timeout in seconds.
        max_retries: How many times to retry 429 / 5xx responses with backoff.
        session: An existing ``requests.Session`` to reuse (e.g. for custom
            adapters, proxies, or connection pooling).
        on_behalf_of: Resellers only: act as this customer (its id from
            ``reseller.create_customer``). Sends ``X-MojaWave-On-Behalf-Of`` on every
            request. Your key needs ``reseller:manage`` and ``sms:send``. Prefer
            :meth:`for_customer`.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        environment: str = "live",
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        max_retries: int = 2,
        session: Optional[requests.Session] = None,
        on_behalf_of: Optional[str] = None,
    ) -> None:
        api_key = api_key or os.environ.get("MOJAWAVE_API_KEY")
        if not api_key:
            raise ValueError(
                "An API key is required. Pass api_key=... or set the "
                "MOJAWAVE_API_KEY environment variable."
            )
        if environment not in _ENVIRONMENTS:
            raise ValueError(
                f"environment must be one of {sorted(_ENVIRONMENTS)}, got {environment!r}"
            )

        self.environment = environment
        self.on_behalf_of = on_behalf_of
        self._api_key = api_key
        self._base_url = base_url
        self._timeout = timeout
        self._max_retries = max_retries
        self._transport = Transport(
            api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
            session=session,
            default_headers={ON_BEHALF_HEADER: on_behalf_of} if on_behalf_of else None,
        )

        self.sms = SMSResource(self._transport)
        self.credits = CreditsResource(self._transport)
        self.reseller = ResellerResource(self._transport)

    def for_customer(self, customer_id: str) -> "MojaWave":
        """Resellers only: a client that acts as one of your customers.

        Sends, bulk jobs, message lookups and balance checks then use that customer's
        wallet and sender IDs. The returned client shares this client's HTTP session.

        Example:
            >>> shop = client.for_customer(customer_id)
            >>> shop.sms.send(to="+255712345678", sender="DUKAMASTA", message="Ofa leo!")
        """

        if not customer_id:
            raise ValueError("for_customer needs a customer id.")
        return MojaWave(
            self._api_key,
            environment=self.environment,
            base_url=self._base_url,
            timeout=self._timeout,
            max_retries=self._max_retries,
            session=self._transport._session,
            on_behalf_of=customer_id,
        )

    @property
    def rate_limit(self) -> Optional[RateLimit]:
        """Rate-limit headers from the most recent response, if any."""

        return self._transport.last_rate_limit

    def close(self) -> None:
        """Close the underlying HTTP session."""

        self._transport.close()

    def __enter__(self) -> "MojaWave":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
