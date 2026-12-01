import json

import responses

BASE = "https://api.mojawave.test/v1"


@responses.activate
def test_create_customer_maps_fields(client):
    responses.post(f"{BASE}/reseller/customers", status=201, json={"data": {"id": "c1", "name": "FPCT"}})
    c = client.reseller.create_customer(name="FPCT", email="a@b.co", owner_name="Head Teacher")
    assert c["id"] == "c1"
    assert json.loads(responses.calls[0].request.body) == {"name": "FPCT", "email": "a@b.co", "owner_name": "Head Teacher"}


@responses.activate
def test_transfer_always_carries_an_idempotency_key(client):
    responses.post(f"{BASE}/reseller/customers/c1/wallet/transfer", status=201,
                   json={"data": {"transfer_id": "t1", "credits": 500, "your_balance": 1500}})
    r = client.reseller.transfer("c1", credits=500)
    assert r["your_balance"] == 1500
    assert responses.calls[0].request.headers["Idempotency-Key"]


@responses.activate
def test_set_prices_sends_strings(client):
    responses.put(f"{BASE}/reseller/customers/c1/prices", json={"data": {"updated": True}})
    client.reseller.set_prices("c1", [{"min_credits": 1, "price_per_credit": 15}])
    body = json.loads(responses.calls[0].request.body)
    assert body["tiers"] == [{"min_credits": 1, "price_per_credit": "15"}]


_BALANCE = {"data": {"sms": {"service_type": "sms", "balance": 5, "total_purchased": 5, "total_consumed": 0,
                              "low_balance_threshold": 1, "is_low_balance": False}}}


@responses.activate
def test_for_customer_sends_the_on_behalf_header_and_the_parent_does_not(client):
    responses.post(f"{BASE}/sms/send", status=201, json={"data": {"id": "m1", "status": "queued", "to": "+255712345678"}})
    responses.get(f"{BASE}/credits", json=_BALANCE)
    shop = client.for_customer("cust-123")
    assert shop.on_behalf_of == "cust-123"

    shop.sms.send(to="+255712345678", sender="DUKAMASTA", message="Ofa leo")
    shop.credits.balance()
    client.credits.balance()

    sent, shop_balance, own_balance = (c.request.headers for c in responses.calls)
    assert sent["X-MojaWave-On-Behalf-Of"] == "cust-123"
    assert sent["Idempotency-Key"]  # per-request headers still added
    assert shop_balance["X-MojaWave-On-Behalf-Of"] == "cust-123"
    assert "X-MojaWave-On-Behalf-Of" not in own_balance


@responses.activate
def test_on_behalf_of_option_and_shared_session_stays_open(client):
    responses.get(f"{BASE}/credits", json=_BALANCE)
    shop = client.for_customer("c9")
    shop.close()  # must not close the parent's session
    client.credits.balance()
    assert "X-MojaWave-On-Behalf-Of" not in responses.calls[0].request.headers

    from mojawave import MojaWave
    direct = MojaWave(api_key="sk_test_mw_unit", base_url=BASE, on_behalf_of="c9")
    responses.get(f"{BASE}/credits", json=_BALANCE)
    direct.credits.balance()
    assert responses.calls[1].request.headers["X-MojaWave-On-Behalf-Of"] == "c9"


def test_for_customer_refuses_an_empty_id(client):
    import pytest
    with pytest.raises(ValueError):
        client.for_customer("")


@responses.activate
def test_managed_customer_fields(client):
    responses.post(f"{BASE}/reseller/customers", status=201, json={"data": {"id": "c1", "email": None}})
    client.reseller.create_customer(name="Ngosha", owner_name="Juma", phone="0712345678",
                                    managed_by_reseller=True, external_ref="dm:1",
                                    prices=[{"min_credits": 1, "price_per_credit": 25}])
    body = json.loads(responses.calls[0].request.body)
    assert body == {"name": "Ngosha", "owner_name": "Juma", "phone": "0712345678", "external_ref": "dm:1",
                    "managed_by_reseller": True, "prices": [{"min_credits": 1, "price_per_credit": "25"}]}


@responses.activate
def test_customer_by_external_ref_and_transfer_lookup(client):
    responses.get(f"{BASE}/reseller/customers", json={"data": []})
    responses.get(f"{BASE}/reseller/transfers", json={"data": {"items": [{"transfer_id": "t1"}], "next_cursor": None}})
    assert client.reseller.customer_by_external_ref("none") is None
    page = client.reseller.transfers(idempotency_key="sms_purchase:1")
    assert page["items"][0]["transfer_id"] == "t1"
    assert "idempotency_key=sms_purchase%3A1" in responses.calls[1].request.url


@responses.activate
def test_reverse_close_detach_thresholds(client):
    responses.post(f"{BASE}/reseller/transfers/t1/reverse", status=201, json={"data": {}})
    responses.post(f"{BASE}/reseller/customers/c1/close", json={"data": {}})
    responses.post(f"{BASE}/reseller/customers/c1/detach", json={"data": {}})
    responses.put(f"{BASE}/reseller/low-balance-threshold", json={"data": {"defaults": {"sms": 50}}})
    client.reseller.reverse_transfer("t1", credits=100, reason="payment_reversed")
    client.reseller.close_customer("c1", unused_credits="forfeit")
    client.reseller.detach_customer("c1", email="a@b.co")
    client.reseller.set_default_low_balance_threshold(50, apply_to_existing=True)
    rev, close, detach, thr = responses.calls
    assert rev.request.headers["Idempotency-Key"]
    assert json.loads(close.request.body) == {"unused_credits": "forfeit"}
    assert json.loads(detach.request.body) == {"email": "a@b.co"}
    assert json.loads(thr.request.body)["apply_to_existing"] is True
