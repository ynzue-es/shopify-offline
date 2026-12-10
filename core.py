"""Pure rules: turn a Shopify order into something readable and searchable.

No network and no database here, so everything is covered by pytest and
validated by mutation testing (`make mutation`, 100 % of mutants killed).
"""

import json
import re
import unicodedata
from datetime import datetime, timedelta

# Incremental sync re-reads a small overlap: `updatedAt` has one-second
# resolution, and an order edited during the previous pass must not slip through.
OVERLAP = timedelta(minutes=10)
# Friendly words added to the search index, so "refunded" or "unfulfilled"
# find orders even though Shopify stores REFUNDED / UNFULFILLED.
STATUS_WORDS = {
    "PAID": "paid payee",
    "PENDING": "pending en attente",
    "AUTHORIZED": "authorized autorisee",
    "REFUNDED": "refunded remboursee",
    "PARTIALLY_REFUNDED": "partially refunded remboursee partiellement",
    "PARTIALLY_PAID": "partially paid payee partiellement",
    "VOIDED": "voided annulee",
    "FULFILLED": "fulfilled shipped expediee traitee",
    "UNFULFILLED": "unfulfilled non traitee",
    "PARTIALLY_FULFILLED": "partially fulfilled partiellement traitee",
}


# What can be downloaded, by group: each one can be ticked or unticked in the
# settings. The order number, dates, statuses and the products themselves are
# always read. `scope` is the Shopify access scope the group needs.
FIELDS = {
    "customer": {"order": "email phone customer { firstName lastName email phone }", "scope": "read_customers"},
    "address": {
        "order": "shippingAddress { name company address1 address2 zip city province country phone }",
        "scope": "read_customers",
    },
    "prices": {"order": "totalPriceSet { shopMoney { amount currencyCode } }"},
    "shipping": {"order": "shippingLine { title } fulfillments { trackingInfo { number company url } }"},
    "notes": {"order": "note tags"},
    "metafields": {"order": "metafields(first: 20) { nodes { namespace key value } }"},
    "properties": {"line": "customAttributes { key value } lineItemGroup { id title customAttributes { key value } }"},
    "images": {"line": "image { url(transform: { maxWidth: THUMB, maxHeight: THUMB }) }"},
}
QUERY = """query($q: String!, $c: String) { orders(first: PAGE, after: $c, query: $q, sortKey: UPDATED_AT) {
  pageInfo { hasNextPage endCursor }
  nodes { id name createdAt updatedAt cancelledAt displayFinancialStatus displayFulfillmentStatus ORDER
    lineItems(first: 100) { nodes { title variantTitle sku quantity currentQuantity LINE } } } } }"""


def clean_fields(chosen):
    """Ticked groups, known ones only, in a stable order; None means all of them."""
    return list(FIELDS) if chosen is None else [f for f in FIELDS if f in chosen]


def build_query(fields, page=25, thumb=160):
    """The orders query for the ticked groups: what is not ticked is never downloaded."""
    part = lambda kind: " ".join(FIELDS[f][kind] for f in fields if kind in FIELDS[f])  # noqa: E731
    return (
        QUERY.replace("ORDER", part("order"))
        .replace("LINE", part("line"))
        .replace("PAGE", str(page))
        .replace("THUMB", str(thumb))
    )


def schema(version, fields):
    """Changes when the query changes, which makes the next sync re-read every order."""
    return f"{version}:{','.join(fields)}"


def norm(s):
    """Lower case, no accents, no "#": "#Zoë" and "zoe" match the same orders."""
    s = unicodedata.normalize("NFKD", str(s).lower())
    return "".join(c for c in s if not unicodedata.combining(c)).replace("#", " ")


def props(attributes):
    """Shopify `customAttributes` ([{key, value}]) -> {key: value}."""
    return {a["key"]: a["value"] for a in attributes or []}


def item(line, group_props=None):
    """One line item. Its own properties win over those of its bundle."""
    qty = line["currentQuantity"]
    return {
        "title": line["title"],
        "variant": line.get("variantTitle"),
        "sku": line.get("sku"),
        "qty": qty,
        "ordered": line["quantity"],
        "removed": qty == 0,
        "props": {**(group_props or {}), **props(line.get("customAttributes"))},
        "image": (line.get("image") or {}).get("url"),
    }


def image_urls(o):
    """Thumbnails of an order's line items, each once, in order of appearance."""
    urls = ((line.get("image") or {}).get("url") for line in o["lineItems"]["nodes"])
    return list(dict.fromkeys(u for u in urls if u))


def view(o):
    """The order as a person reads it.

    Lines that share a `lineItemGroup` (a bundle, or a product split by a Cart
    Transform into a main item plus add-ons) come back as ONE entry: the first
    line is the item, the others are its `components`. The group's properties
    apply to every line of the group.
    """
    groups, items = {}, []
    for line in o["lineItems"]["nodes"]:
        g = line.get("lineItemGroup")
        if not g:
            items.append(item(line) | {"components": []})
            continue
        if g["id"] not in groups:
            groups[g["id"]] = item(line, props(g.get("customAttributes"))) | {"components": [], "group": g["title"]}
            items.append(groups[g["id"]])
        else:
            groups[g["id"]]["components"].append(item(line, props(g.get("customAttributes"))))
    c = o.get("customer") or {}
    a = o.get("shippingAddress") or {}
    return {
        "id": o["id"],
        "name": o["name"],
        "number": int(re.sub(r"\D", "", o["name"]) or 0),
        "date": o["createdAt"],
        "cancelled": bool(o.get("cancelledAt")),
        "payment": o.get("displayFinancialStatus"),
        "fulfillment": o.get("displayFulfillmentStatus"),
        "total": (o.get("totalPriceSet") or {}).get("shopMoney") or {},
        "customer": " ".join(x for x in (c.get("firstName"), c.get("lastName")) if x) or a.get("name") or "",
        "email": o.get("email") or c.get("email"),
        "phone": o.get("phone") or c.get("phone") or a.get("phone"),
        "address": a,
        "shipping": (o.get("shippingLine") or {}).get("title"),
        "note": o.get("note"),
        "tags": o.get("tags") or [],
        "tracking": [t for f in o.get("fulfillments") or [] for t in f.get("trackingInfo") or []],
        "metafields": [
            {"key": f"{m['namespace']}.{m['key']}", "value": m["value"]}
            for m in (o.get("metafields") or {}).get("nodes") or []
        ],
        "items": items,
    }


# Filters. A variant title is its options joined by " / " ("30x40 / Black"), in
# the product's option order: each part is its own filter, "Option 1", "Option 2"…
# The title is kept and not the variant's current options, which describe the
# product as it is today: an option removed since then would vanish from past
# orders. The real option names are not in the order; the user names them with
# a grouping ("Size: Option 1"), and "Option" reads the same in French.
OPTION = "Option "
# The filter value meaning "the order has no value for this filter". Empty, so
# it can never collide with a real value: facets() skips empty values.
NONE = ""
# A property longer than this, or holding a link, is free text (an engraving, a
# message, a file), not something to filter on.
FILTER_MAX_LENGTH = 60
# Marks the user sets in this app, never sent to Shopify: the order is done, and
# the day it was printed. They are filters like any other, kept even when a single
# order carries them (one order printed on a given day is still a day to filter on).
DONE, DONE_VALUE, PRINTED = "Done", "Yes", "Printed"
MARKS = (DONE, PRINTED)
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def facets(o):
    """(name, value) pairs an order can be filtered on: the variant options of
    each line still in the order, and its short properties (colour, add-on…).
    Nothing is decided per store: the filters are whatever the orders carry."""
    out = set()
    for i in view(o)["items"]:
        for x in [i, *i["components"]]:
            if x["removed"]:
                continue
            for k, part in enumerate((x["variant"] or "").split(" / ")):
                if part:
                    out.add((f"{OPTION}{k + 1}", part))
            for k, v in x["props"].items():
                if v and not k.startswith("_") and len(v) <= FILTER_MAX_LENGTH and "://" not in v:
                    out.add((k, v))
    return sorted(out)


def read_aliases(text):
    """Grouping lines from the settings, "Label: alias | alias" -> {alias: label}.

    "|" and not a comma between aliases: values carry commas ("+4,90 €",
    "Wrapped, ready to give"), splitting on them cut every such value in two.

    Customers write properties in their own language: "Colour: Black" and
    "Couleur: Noir" are the same filter only if the user says so. One table
    serves names and values alike; the label is an alias of itself."""
    out = {}
    for row in text.splitlines():
        label, sep, rest = row.partition(":")
        label = label.strip()
        if sep and label:
            for a in [label, *rest.split("|")]:
                if a.strip():
                    out[norm(a).strip()] = label
    return out


def canonical(s, aliases):
    """The label a name or a value is shown and filtered under."""
    return aliases.get(norm(s).strip(), s)


def filter_list(rows, aliases, total, minimum=2):
    """Facet rows (order id, name, value) -> the filters the page offers.

    A property value seen in fewer than `minimum` orders is dropped: it is text
    typed once, not a choice. Variant options always stay, a size sold once
    included. Options come first, then names alphabetically; values by popularity.
    Each filter ends with NONE, the orders (out of `total`) that have no value
    for it: "without NFC chip" when the shop only ever writes "with"."""
    orders, options, named = {}, set(), {}
    for oid, name, value in rows:
        key = (canonical(name, aliases), canonical(value, aliases))
        orders.setdefault(key, set()).add(oid)
        named.setdefault(key[0], set()).add(oid)
        if name.startswith(OPTION) or name in MARKS:
            options.add(key)
    out = {}
    for (name, value), ids in orders.items():
        if (name, value) in options or len(ids) >= minimum:
            out.setdefault(name, []).append({"value": value, "count": len(ids)})
    first = {name for name, _ in options}
    return [
        {
            "name": n,
            "values": sorted(out[n], key=lambda v: (-v["count"], v["value"]))
            + ([{"value": NONE, "count": total - len(named[n])}] if total > len(named[n]) else []),
        }
        for n in sorted(out, key=lambda n: (n not in first, norm(n)))
    ]


def mark_facets(done, printed):
    """Filter pairs for the user's marks: "Done: Yes", "Printed: 2026-12-10"."""
    return ([(DONE, DONE_VALUE)] if done else []) + ([(PRINTED, printed)] if printed else [])


def clean_mark(body):
    """POST /api/mark body -> (order id, done, printed day or "").

    The day is the <input type="date"> value, YYYY-MM-DD; anything else is
    refused rather than stored, it would become a filter value."""
    printed = str(body.get("printed") or "")
    if not body.get("id") or (printed and not DAY.fullmatch(printed)):
        raise ValueError("bad mark")
    return str(body["id"]), bool(body.get("done")), printed


def highlights(o, aliases):
    """Labels shown on the order's row in the list, to read it at a glance.

    The user decides which, with no setting of its own: a grouping label that
    starts with an emoji ("🎁 Gift wrapped: …", "📲 NFC chip: …") is a value
    worth seeing without opening the order. Every other value stays in the detail."""
    labels = (canonical(v, aliases) for _, v in facets(o))
    return list(dict.fromkeys(x for x in labels if unicodedata.category(x[0]) == "So"))


def parse_filters(raw):
    """The `f` URL parameter (JSON [[name, value], …]) -> list of pairs; anything
    else is ignored rather than failing the search."""
    try:
        pairs = json.loads(raw)
        return [(str(n), str(v)) for n, v in pairs]
    except (TypeError, ValueError):
        return []


def filter_groups(chosen, stored, aliases):
    """Chosen (name, value) labels -> per name, the stored (name, value) pairs that
    match and, when NONE is chosen, the stored names whose ABSENCE matches.
    Values of one name are alternatives (30x40 OR 40x50 OR none); names add up
    (30x40 AND black)."""
    groups = {}
    for name, value in chosen:
        group = groups.setdefault(name, {"pairs": [], "absent": []})
        for n, v in stored:
            if canonical(n, aliases) != name:
                continue
            if value == NONE:
                if n not in group["absent"]:
                    group["absent"].append(n)
            elif canonical(v, aliases) == value:
                group["pairs"].append((n, v))
    return list(groups.values())


def filter_excluded(chosen, stored, aliases):
    """Strict filtering: the stored pairs of a chosen filter whose value is NOT
    chosen. An order carrying one of them has something else besides the chosen
    values ("30x40 black" plus a 40x50), so strict mode leaves it out. Lines
    without that filter at all (a gift card, a service) do not count."""
    names = {n for n, _ in chosen}
    keep = set(chosen)
    return [
        (n, v)
        for n, v in stored
        if canonical(n, aliases) in names and (canonical(n, aliases), canonical(v, aliases)) not in keep
    ]


def values(x):
    """Every VALUE of a JSON document, never its keys: indexing keys made
    "alu" match every order, through the key "value"."""
    if isinstance(x, dict):
        for k, y in x.items():
            if k != "id":
                yield from values(y)
    elif isinstance(x, list):
        for y in x:
            yield from values(y)
    elif x is not None and not isinstance(x, bool):
        yield str(x)


def search_text(o, v):
    """What the search bar looks into: every value of the order, plus status words."""
    words = [*values(o), v["customer"], STATUS_WORDS.get(v["payment"], ""), STATUS_WORDS.get(v["fulfillment"], "")]
    return norm(" ".join(words)) + (" cancelled annulee" if v["cancelled"] else "")


def query_terms(q):
    """What the user typed -> (terms that must appear, terms that must not).

    Every term may appear anywhere in the order, in any order. "-word" excludes.
    """
    keep, drop = [], []
    for w in norm(q).split():
        if w.startswith("-") and len(w) > 1:
            drop.append(w[1:])
        elif w != "-":
            keep.append(w)
    return keep, drop


def like(term):
    """LIKE pattern matching `term` literally: a typed % or _ is not a wildcard."""
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def exact_number(terms):
    """An order number typed alone ("1582", "#1582"), which goes first; else None."""
    return int(terms[0]) if len(terms) == 1 and terms[0].isdigit() else None


def sync_filter(last_update):
    """Shopify search query for an incremental pass; empty the first time (read everything)."""
    if not last_update:
        return ""
    since = datetime.fromisoformat(last_update) - OVERLAP
    return f"updated_at:>='{since.isoformat()}'"


def read_env(text):
    """Contents of a .env file -> dict, without quotes or comments."""
    out = {}
    for line in text.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip("\"'")
    return out


def check_config(env):
    """List of problems with the configuration; empty when it can run."""
    problems = []
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.myshopify\.com", str(env.get("SHOPIFY_STORE"))):
        problems.append("SHOPIFY_STORE must look like your-store.myshopify.com")
    if not env.get("SHOPIFY_ACCESS_TOKEN") and not (env.get("SHOPIFY_CLIENT_ID") and env.get("SHOPIFY_CLIENT_SECRET")):
        problems.append("set SHOPIFY_ACCESS_TOKEN, or SHOPIFY_CLIENT_ID and SHOPIFY_CLIENT_SECRET")
    return problems


def page_number(raw, total, per_page):
    """Page asked in the URL -> a valid page (1 = most recent), so a stale or
    typed-in number never shows an empty list."""
    try:
        n = int(raw)
    except (TypeError, ValueError):
        n = 1
    last = max(1, -(-total // per_page))
    return min(max(n, 1), last)
