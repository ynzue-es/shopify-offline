"""Pure rules of core.py. This file alone must kill every mutant (make mutation)."""

import pytest

import core
from tests.fixtures import line, order

BUNDLE = {"id": "g1", "title": "Bike service pack", "customAttributes": [{"key": "Colour", "value": "Matte black"}]}


def test_norm():
    assert core.norm("#Zoë ÉTÉ") == " zoe ete"
    assert core.norm(1001) == "1001"


def test_props():
    assert core.props([{"key": "a", "value": "1"}, {"key": "b", "value": "2"}]) == {"a": "1", "b": "2"}
    assert core.props(None) == {}


def test_item():
    li = line("Brake pads", "Front", qty=0, ordered=2, attrs=[("Colour", "Red"), ("Note", "urgent")])
    assert core.item(li, {"Colour": "Black", "Size": "M"}) == {
        "title": "Brake pads",
        "variant": "Front",
        "sku": "SKU-1",
        "qty": 0,
        "ordered": 2,
        "removed": True,
        "props": {"Colour": "Red", "Size": "M", "Note": "urgent"},
        "image": None,
    }
    assert core.item(line("Bell", image="https://cdn/b.jpg"))["image"] == "https://cdn/b.jpg"
    assert core.item(line("Bell"))["removed"] is False
    assert core.item(line("Bell"))["props"] == {}


def test_image_urls():
    o = order(
        [
            line("A", image="https://cdn/a.jpg"),
            line("B"),
            line("C", image="https://cdn/c.jpg"),
            line("A again", image="https://cdn/a.jpg"),
            {**line("D"), "image": {"url": None}},
        ]
    )
    assert core.image_urls(o) == ["https://cdn/a.jpg", "https://cdn/c.jpg"]
    assert core.image_urls(order()) == []


def test_view_groups_a_bundle_into_one_item():
    v = core.view(
        order(
            [
                line("Service pack", "Full", group=BUNDLE),
                line("Chain oil", group=BUNDLE, attrs=[("Size", "50 ml")]),
                line("Gift wrap", group=BUNDLE),
                line("Bell", "Silver"),
            ]
        )
    )
    pack, bell = v["items"]
    assert pack["title"] == "Service pack"
    assert pack["group"] == "Bike service pack"
    assert pack["props"] == {"Colour": "Matte black"}
    assert [(c["title"], c["props"]) for c in pack["components"]] == [
        ("Chain oil", {"Colour": "Matte black", "Size": "50 ml"}),
        ("Gift wrap", {"Colour": "Matte black"}),
    ]
    assert bell["components"] == []
    assert "group" not in bell


def test_view_loose_line_before_a_bundle():
    v = core.view(order([line("Bell"), line("Pack", group=BUNDLE), line("Oil", group=BUNDLE)]))
    assert [(i["title"], [c["title"] for c in i["components"]]) for i in v["items"]] == [
        ("Bell", []),
        ("Pack", ["Oil"]),
    ]


def test_view_two_bundles_stay_apart():
    g2 = {"id": "g2", "title": "Other", "customAttributes": None}
    v = core.view(order([line("A", group=BUNDLE), line("B", group=g2), line("B+", group=g2)]))
    assert [(i["title"], [c["title"] for c in i["components"]]) for i in v["items"]] == [("A", []), ("B", ["B+"])]
    assert v["items"][1]["props"] == {}


def test_view_header():
    o = order(
        name="#1582",
        cancelledAt="2026-12-02T00:00:00Z",
        note="Ring twice",
        tags=["vip"],
        displayFinancialStatus="REFUNDED",
        displayFulfillmentStatus="FULFILLED",
        fulfillments=[
            {"trackingInfo": [{"number": "6A1", "company": "Post", "url": "https://t/6A1"}]},
            {"trackingInfo": None},
        ],
        metafields={"nodes": [{"namespace": "custom", "key": "link", "value": "https://example.com/x"}]},
    )
    v = core.view(o)
    assert {
        k: v[k]
        for k in (
            "id",
            "name",
            "number",
            "date",
            "cancelled",
            "payment",
            "fulfillment",
            "customer",
            "email",
            "phone",
            "shipping",
            "note",
            "tags",
            "tracking",
            "metafields",
        )
    } == {
        "id": "gid://shopify/Order/1",
        "name": "#1582",
        "number": 1582,
        "date": "2026-12-01T10:00:00Z",
        "cancelled": True,
        "payment": "REFUNDED",
        "fulfillment": "FULFILLED",
        "customer": "Zoë Martin",
        "email": "zoe@example.com",
        "phone": "+33600000001",
        "shipping": "Standard",
        "note": "Ring twice",
        "tags": ["vip"],
        "tracking": [{"number": "6A1", "company": "Post", "url": "https://t/6A1"}],
        "metafields": [{"key": "custom.link", "value": "https://example.com/x"}],
    }
    assert v["total"] == {"amount": "49.90", "currencyCode": "EUR"}
    assert v["address"]["city"] == "Lyon"
    assert v["items"] == []


def test_view_fallbacks():
    v = core.view(
        order(
            customer=None,
            email="o@example.com",
            phone="+1",
            shippingLine=None,
            totalPriceSet=None,
            fulfillments=None,
            tags=None,
            metafields=None,
        )
    )
    assert (
        v["customer"],
        v["email"],
        v["phone"],
        v["shipping"],
        v["total"],
        v["tracking"],
        v["tags"],
        v["metafields"],
        v["cancelled"],
    ) == ("Z. Martin", "o@example.com", "+1", None, {}, [], [], [], False)
    v = core.view(order(customer={"lastName": "Alone"}, shippingAddress=None, metafields={"nodes": None}))
    assert (v["customer"], v["phone"], v["address"], v["metafields"]) == ("Alone", None, {}, [])
    v = core.view(order(customer=None, shippingAddress={"phone": "+3"}))
    assert (v["customer"], v["phone"], v["email"]) == ("", "+3", None)
    assert core.view(order(name="Draft"))["number"] == 0
    assert core.view(order(name="EU-1002"))["number"] == 1002


def test_values_skips_ids_keys_and_booleans():
    assert list(core.values({"id": "gid://1", "value": "Black", "n": [1, None, True, {"k": "v"}], "b": False})) == [
        "Black",
        "1",
        "v",
    ]


def test_search_text():
    o = order(
        [line("Brake pads", "Front", attrs=[("Colour", "Röd")])],
        displayFinancialStatus="REFUNDED",
        displayFulfillmentStatus="FULFILLED",
        cancelledAt="x",
    )
    t = core.search_text(o, core.view(o))
    assert t.endswith(" refunded remboursee fulfilled shipped expediee traitee cancelled annulee")
    for word in (
        "brake pads",
        "front",
        "rod",
        "refunded",
        "fulfilled shipped",
        "cancelled",
        "zoe martin",
        "lyon",
        "69001",
        "1001",
    ):
        assert word in t, word
    assert "displayfinancialstatus" not in t  # JSON keys are not indexed
    assert "gid://" not in t
    assert t == core.norm(t)


def test_search_text_plain_order():
    o = order(displayFinancialStatus="OTHER", displayFulfillmentStatus=None)
    t = core.search_text(o, core.view(o))
    assert t == core.norm(" ".join([*core.values(o), "Zoë Martin", "", ""]))
    for absent in ("cancelled", "paid", "fulfilled", "refunded"):
        assert absent not in t, absent


@pytest.mark.parametrize(("status", "word"), sorted(core.STATUS_WORDS.items()))
def test_search_text_status_words(status, word):
    for field in ("displayFinancialStatus", "displayFulfillmentStatus"):
        o = order(**{field: status})
        assert word in core.search_text(o, core.view(o))


@pytest.mark.parametrize(
    ("q", "terms"),
    [
        ("#1582", (["1582"], [])),
        ("  Zoë   LYON ", (["zoe", "lyon"], [])),
        ("red -refunded", (["red"], ["refunded"])),
        ("- -", ([], [])),
        ("-a", ([], ["a"])),
        ("a-b", (["a-b"], [])),
        ("", ([], [])),
    ],
)
def test_query_terms(q, terms):
    assert core.query_terms(q) == terms


def test_like():
    assert core.like("a%b_c\\d") == "%a\\%b\\_c\\\\d%"


def test_exact_number():
    assert core.exact_number(["1582"]) == 1582
    assert core.exact_number(["1582", "lyon"]) is None
    assert core.exact_number(["lyon"]) is None
    assert core.exact_number([]) is None


def test_sync_filter():
    assert core.sync_filter(None) == ""
    assert core.sync_filter("") == ""
    assert core.sync_filter("2026-12-08T10:00:00+00:00") == "updated_at:>='2026-12-08T09:50:00+00:00'"
    assert core.sync_filter("2026-12-08T10:00:00Z") == "updated_at:>='2026-12-08T09:50:00+00:00'"


def test_read_env():
    assert core.read_env("# comment\nA=1\n B = \"two\" \nC='three=3'\nD=Xylophone\nno equals\n  # X=4\n") == {
        "A": "1",
        "B": "two",
        "C": "three=3",
        "D": "Xylophone",
    }


@pytest.mark.parametrize(
    ("env", "problems"),
    [
        ({"SHOPIFY_STORE": "my-shop.myshopify.com", "SHOPIFY_ACCESS_TOKEN": "t"}, 0),
        ({"SHOPIFY_STORE": "my-shop.myshopify.com", "SHOPIFY_CLIENT_ID": "i", "SHOPIFY_CLIENT_SECRET": "s"}, 0),
        ({"SHOPIFY_STORE": "my-shop.myshopify.com", "SHOPIFY_CLIENT_ID": "i"}, 1),
        ({"SHOPIFY_STORE": "my-shop.myshopify.com", "SHOPIFY_CLIENT_SECRET": "s"}, 1),
        ({"SHOPIFY_STORE": "my-shop.myshopify.com"}, 1),
        ({"SHOPIFY_STORE": "www.my-shop.com", "SHOPIFY_ACCESS_TOKEN": "t"}, 1),
        ({"SHOPIFY_STORE": "https://my-shop.myshopify.com", "SHOPIFY_ACCESS_TOKEN": "t"}, 1),
        ({"SHOPIFY_STORE": "my-shop.myshopify.com/", "SHOPIFY_ACCESS_TOKEN": "t"}, 1),
        ({}, 2),
    ],
)
def test_check_config(env, problems):
    assert len(core.check_config(env)) == problems


def test_check_config_messages():
    assert core.check_config({}) == [
        "SHOPIFY_STORE must look like your-store.myshopify.com",
        "set SHOPIFY_ACCESS_TOKEN, or SHOPIFY_CLIENT_ID and SHOPIFY_CLIENT_SECRET",
    ]


def test_clean_fields():
    assert core.clean_fields(None) == list(core.FIELDS)
    assert core.clean_fields([]) == []
    assert core.clean_fields(["images", "nope", "customer"]) == ["customer", "images"]


def test_build_query_only_ticked_groups():
    q = core.build_query(["customer", "images"], page=7, thumb=99)
    assert "orders(first: 7, after: $c" in q
    assert "customer { firstName lastName email phone }" in q
    assert "image { url(transform: { maxWidth: 99, maxHeight: 99 }) }" in q
    for absent in ("shippingAddress", "metafields", "customAttributes", "totalPriceSet", "note", "fulfillments"):
        assert absent not in q, absent
    assert "ORDER" not in q and "LINE" not in q and "PAGE" not in q and "THUMB" not in q
    q = core.build_query([])
    assert "orders(first: 25," in q
    assert "currentQuantity  } }" in q  # nothing optional on the lines
    assert "displayFulfillmentStatus \n" in q  # nothing optional on the order
    assert "maxWidth" not in core.build_query(["customer"])


def test_build_query_default_thumb():
    assert "maxWidth: 160, maxHeight: 160" in core.build_query(["images"])


def test_every_field_group_is_used():
    q = core.build_query(list(core.FIELDS))
    for f in core.FIELDS.values():
        assert f.get("order", f.get("line")).split()[0] in q


def test_schema():
    assert core.schema("3", ["customer", "images"]) == "3:customer,images"
    assert core.schema("3", []) == "3:"


def test_build_query_joins_groups_with_a_space():
    q = core.build_query(["prices", "notes"])
    assert "displayFulfillmentStatus totalPriceSet { shopMoney { amount currencyCode } } note tags\n" in q


@pytest.mark.parametrize(
    ("raw", "total", "page"),
    [
        ("1", 120, 1),
        ("2", 120, 2),
        ("3", 120, 3),
        ("4", 120, 3),
        ("0", 120, 1),
        ("-2", 120, 1),
        ("x", 120, 1),
        (None, 120, 1),
        ("2", 100, 2),
        ("3", 100, 2),
        ("1", 0, 1),
        ("5", 0, 1),
        ("2", 51, 2),
        ("2", 50, 1),
    ],
)
def test_page_number(raw, total, page):
    assert core.page_number(raw, total, 50) == page


# ------------------------------------------------------------------ filters
def test_facets():
    o = order(
        [
            line("Poster", "30x40 / Black", attrs=[("Colour", "Matt"), ("_hidden", "x"), ("Empty", "")]),
            line("Poster", "30x40", attrs=[("Engraving", "a" * 61), ("Cover", "https://cdn/x.png")]),
            line("Gone", "50x70", qty=0, attrs=[("Colour", "White")]),
            line("Pack", "Full", group=BUNDLE),
            line("Oil", group=BUNDLE),
            line("Card", "A /  / B", attrs=[("Message", "a" * 60)]),
        ]
    )
    assert core.facets(o) == [
        ("Colour", "Matt"),
        ("Colour", "Matte black"),
        ("Message", "a" * 60),
        ("Option 1", "30x40"),
        ("Option 1", "A"),
        ("Option 1", "Full"),
        ("Option 2", "Black"),
        ("Option 3", "B"),  # an empty option is skipped, the next keeps its place
    ]


def test_facets_skip_removed_bundle_components():
    o = order(
        [
            line("Pack", "Full", group=BUNDLE),
            line("Oil", "1 l", qty=0, group=BUNDLE),
            line("Chain", "Gold", group=BUNDLE),
        ]
    )
    assert core.facets(o) == [("Colour", "Matte black"), ("Option 1", "Full"), ("Option 1", "Gold")]


def test_read_aliases():
    text = "Black: Noir | Schwarz|\nno colon here\n: orphan\nCouleur:\n  Size : Taille"
    assert core.read_aliases(text) == {
        "black": "Black",
        "noir": "Black",
        "schwarz": "Black",
        "couleur": "Couleur",
        "size": "Size",
        "taille": "Size",
    }
    assert core.read_aliases("") == {}
    assert core.read_aliases("Time: 10:30") == {"time": "Time", "10:30": "Time"}
    assert core.read_aliases("NFC: Add (+4,90 €)") == {"nfc": "NFC", "add (+4,90 €)": "NFC"}
    assert core.read_aliases("Weiß: Blänc")["blanc"] == "Weiß"


def test_canonical():
    aliases = core.read_aliases("Black: Noir")
    assert core.canonical(" NOIR ", aliases) == "Black"
    assert core.canonical("Blanc", aliases) == "Blanc"


ROWS = [
    ("o1", "Option 1", "30x40"),
    ("o2", "Option 1", "30x40"),
    ("o3", "Option 1", "50x70"),
    ("o3", "Option 2", "Blanc"),
    ("o1", "Couleur", "Noir"),
    ("o2", "Colour", "Black"),
    ("o3", "Colour", "White"),
    ("o3", "Engraving", "Happy birthday"),
    ("o3", "Size", "S"),
    ("o4", "Size", "S"),
    ("o4", "Size", "S"),
    ("o5", "Size", "M"),
    ("o6", "Size", "M"),
    ("o7", "Size", "M"),
]


def test_filter_list():
    aliases = core.read_aliases("Couleur: Colour | Option 2\nNoir: Black\nFormat: Option 1")
    assert core.filter_list(ROWS, aliases, 0) == [
        {"name": "Couleur", "values": [{"value": "Noir", "count": 2}, {"value": "Blanc", "count": 1}]},
        {"name": "Format", "values": [{"value": "30x40", "count": 2}, {"value": "50x70", "count": 1}]},
        {"name": "Size", "values": [{"value": "M", "count": 3}, {"value": "S", "count": 2}]},
    ]


def test_filter_list_none():
    rows = [("o1", "NFC", "Yes"), ("o2", "NFC", "Yes"), ("o2", "Option 1", "S"), ("o3", "Chip", "Yes")]
    aliases = core.read_aliases("NFC: Chip")
    assert core.filter_list(rows, aliases, total=5) == [
        {"name": "Option 1", "values": [{"value": "S", "count": 1}, {"value": "", "count": 4}]},
        {"name": "NFC", "values": [{"value": "Yes", "count": 3}, {"value": "", "count": 2}]},  # o4, o5
    ]
    full = [("o1", "NFC", "Yes"), ("o2", "NFC", "Yes")]
    assert core.filter_list(full, {}, total=2) == [{"name": "NFC", "values": [{"value": "Yes", "count": 2}]}]
    assert core.filter_list(full, {}, total=3)[0]["values"][-1] == {"value": "", "count": 1}


def test_filter_list_options_first():
    rows = [("o1", "Option 1", "S"), ("o1", "Colour", "Red"), ("o2", "Colour", "Red")]
    assert [f["name"] for f in core.filter_list(rows, {}, 0)] == ["Option 1", "Colour"]


def test_filter_list_minimum_and_ties():
    rows = [("o1", "b", "y"), ("o2", "b", "x"), ("o3", "a", "z"), ("o3", "B2", "q")]
    assert core.filter_list(rows, {}, 0, minimum=1) == [
        {"name": "a", "values": [{"value": "z", "count": 1}]},
        {"name": "b", "values": [{"value": "x", "count": 1}, {"value": "y", "count": 1}]},
        {"name": "B2", "values": [{"value": "q", "count": 1}]},
    ]
    assert core.filter_list(rows, {}, 0) == []


@pytest.mark.parametrize(
    ("raw", "pairs"),
    [
        ('[["", "30x40"], ["Colour", 1]]', [("", "30x40"), ("Colour", "1")]),
        ("[]", []),
        ("not json", []),
        ('[["only one"]]', []),
        ("[1]", []),
        (None, []),
    ],
)
def test_parse_filters(raw, pairs):
    assert core.parse_filters(raw) == pairs


def test_filter_groups():
    stored = [
        ("Option 1", "30x40"),
        ("Option 1", "50x70"),
        ("Couleur", "Noir"),
        ("Colour", "Black"),
        ("Colour", "White"),
    ]
    aliases = core.read_aliases("Couleur: Colour\nNoir: Black")
    chosen = [("Option 1", "30x40"), ("Option 1", "50x70"), ("Couleur", "Noir"), ("Size", "XL")]
    assert core.filter_groups(chosen, stored, aliases) == [
        {"pairs": [("Option 1", "30x40"), ("Option 1", "50x70")], "absent": []},
        {"pairs": [("Couleur", "Noir"), ("Colour", "Black")], "absent": []},
        {"pairs": [], "absent": []},
    ]


def test_filter_groups_none():
    stored = [("Couleur", "Noir"), ("Colour", "Black"), ("Colour", "White"), ("Option 1", "S")]
    aliases = core.read_aliases("Couleur: Colour\nNoir: Black")
    assert core.filter_groups([("Couleur", core.NONE), ("Couleur", "Noir")], stored, aliases) == [
        {"pairs": [("Couleur", "Noir"), ("Colour", "Black")], "absent": ["Couleur", "Colour"]},  # each name once
    ]


def test_highlights():
    o = order(
        [
            line("Poster", "30x40", attrs=[("Gift", "Wrapped"), ("NFC", "Add chip"), ("Colour", "Black")]),
            line("Card", attrs=[("Gift", "Wrapped")]),
        ]
    )
    aliases = core.read_aliases("🎁 Wrapped: Wrapped\n📲 NFC chip: Add chip\n★ Size: 30x40")
    assert core.highlights(o, aliases) == ["🎁 Wrapped", "📲 NFC chip", "★ Size"]  # once each, in filter order
    assert core.highlights(o, {}) == []


def test_filter_excluded():
    stored = [
        ("Option 1", "30x40"),
        ("Option 1", "40x50"),
        ("Couleur", "Noir"),
        ("Colour", "Black"),
        ("Colour", "White"),
    ]
    aliases = core.read_aliases("Couleur: Colour\nNoir: Black")
    chosen = [("Option 1", "30x40"), ("Couleur", "Noir")]
    assert core.filter_excluded(chosen, stored, aliases) == [("Option 1", "40x50"), ("Colour", "White")]
    assert core.filter_excluded([], stored, aliases) == []


def test_mark_facets():
    assert core.mark_facets(0, "") == []
    assert core.mark_facets(1, "") == [("Done", "Yes")]
    assert core.mark_facets(0, "2026-12-10") == [("Printed", "2026-12-10")]
    assert core.mark_facets(True, "2026-12-10") == [("Done", "Yes"), ("Printed", "2026-12-10")]


def test_clean_mark():
    assert core.clean_mark({"id": "o1", "done": True, "printed": "2026-12-10"}) == ("o1", True, "2026-12-10")
    assert core.clean_mark({"id": 7}) == ("7", False, "")
    assert core.clean_mark({"id": "o1", "done": 0, "printed": None}) == ("o1", False, "")
    for bad in ({}, {"id": ""}, {"id": "o1", "printed": "10/12/2026"}, {"id": "o1", "printed": "2026-12-10x"}):
        with pytest.raises(ValueError, match=r"^bad mark$"):
            core.clean_mark(bad)


def test_filter_list_keeps_marks_seen_once():
    # A day with a single printed order is still a day to filter on; a typed
    # property seen once is not.
    rows = [("o1", "Printed", "2026-12-10"), ("o1", "Done", "Yes"), ("o1", "Engraving", "Hi")]
    assert core.filter_list(rows, {}, 1) == [
        {"name": "Done", "values": [{"value": "Yes", "count": 1}]},
        {"name": "Printed", "values": [{"value": "2026-12-10", "count": 1}]},
    ]
