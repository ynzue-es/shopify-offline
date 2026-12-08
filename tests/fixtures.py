"""Fake orders shaped like the Admin GraphQL answer, shared by the tests."""


def line(title, variant=None, qty=1, attrs=(), group=None, sku="SKU-1", ordered=None, image=None):
    return {
        "image": {"url": image} if image else None,
        "title": title,
        "variantTitle": variant,
        "sku": sku,
        "quantity": qty if ordered is None else ordered,
        "currentQuantity": qty,
        "customAttributes": [{"key": k, "value": v} for k, v in attrs],
        "lineItemGroup": group,
    }


def order(lines=(), **kw):
    o = {
        "id": "gid://shopify/Order/1",
        "name": "#1001",
        "createdAt": "2026-12-01T10:00:00Z",
        "updatedAt": "2026-12-01T10:00:00Z",
        "cancelledAt": None,
        "displayFinancialStatus": "PAID",
        "displayFulfillmentStatus": "UNFULFILLED",
        "email": None,
        "phone": None,
        "note": None,
        "tags": [],
        "totalPriceSet": {"shopMoney": {"amount": "49.90", "currencyCode": "EUR"}},
        "customer": {"firstName": "Zoë", "lastName": "Martin", "email": "zoe@example.com", "phone": "+33600000001"},
        "shippingAddress": {
            "name": "Z. Martin",
            "address1": "1 rue de la Paix",
            "zip": "69001",
            "city": "Lyon",
            "country": "France",
            "phone": "+33600000002",
        },
        "shippingLine": {"title": "Standard"},
        "fulfillments": [],
        "metafields": {"nodes": []},
        "lineItems": {"nodes": list(lines)},
    }
    o.update(kw)
    return o
