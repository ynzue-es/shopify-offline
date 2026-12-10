"""Database, Shopify client, sync and web server, without any network."""

import json
import threading
import time
import urllib.request
from urllib.error import HTTPError

import pytest
import requests

import app
from tests.fixtures import line, order


def make(n, updated="2026-12-01T10:00:00Z", **kw):
    return order([line("Brake pads", "Front")], id=f"gid://shopify/Order/{n}", name=f"#{n}", updatedAt=updated, **kw)


@pytest.fixture
def store():
    s = app.Store(":memory:")
    yield s
    s.db.close()


# ------------------------------------------------------------------ Store
def test_store_search(store):
    store.save(
        [
            make(1001),
            make(1002, customer={"firstName": "Ana", "lastName": "Lopez"}),
            make(1582, note="100% cotton_blend"),
            make(10015),
        ]
    )
    names = lambda q: [o["name"] for o in store.search(q)[0]]  # noqa: E731
    assert store.count() == 4
    assert names("") == ["#10015", "#1582", "#1002", "#1001"]  # most recent first
    assert names("1001") == ["#1001", "#10015"]  # exact number first
    assert names("#1582") == ["#1582"]
    assert names("ana LOPEZ") == ["#1002"]
    assert names("zoe -1001") == ["#1582"]  # -1001 also drops #10015
    assert names("100%") == ["#1582"]  # % is literal
    assert names("n_blend") == ["#1582"]  # _ is literal
    assert names("x_x") == []
    assert store.search("brake", limit=2)[1] == 4
    assert len(store.search("brake", limit=2)[0]) == 2


def test_store_search_pages(store):
    store.save([make(n) for n in range(1001, 1008)])
    names = lambda offset: [o["name"] for o in store.search("", 3, offset)[0]]  # noqa: E731
    assert names(0) == ["#1007", "#1006", "#1005"]
    assert names(3) == ["#1004", "#1003", "#1002"]
    assert names(6) == ["#1001"]
    assert store.search("", 3, 6)[1] == 7


def test_server_pages_the_list(server, store):
    url, _ = server
    store.save([make(n) for n in range(2000, 2000 + app.PER_PAGE + 5)])  # 2 + 55 orders
    d = json.loads(get(url + "/api/orders?page=2")[2])
    assert (d["page"], d["per_page"], d["total"], len(d["orders"])) == (2, app.PER_PAGE, 57, 7)
    assert d["orders"][-1]["name"] == "#1001"
    assert json.loads(get(url + "/api/orders?page=9")[2])["page"] == 2
    assert json.loads(get(url + "/api/orders")[2])["orders"][0]["name"] == "#2054"


def test_store_save_replaces(store):
    store.save([make(1001)])
    store.save([make(1001, note="edited")])
    assert store.count() == 1
    assert store.search("edited")[1] == 1


def test_store_state(store):
    assert store.get("x") is None
    store.set(x=1, y="two")
    assert (store.get("x"), store.get("y")) == ("1", "two")


# ------------------------------------------------------------------ Shopify
class Response:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self.data


def test_shopify_access_token(monkeypatch):
    calls = []
    monkeypatch.setattr(
        app.requests, "post", lambda url, **kw: calls.append((url, kw)) or Response({"data": {"ok": 1}})
    )
    s = app.Shopify({"SHOPIFY_STORE": "a.myshopify.com", "SHOPIFY_ACCESS_TOKEN": "shpat_x"})
    assert s.graphql("q", {"v": 1}) == {"ok": 1}
    ((url, kw),) = calls
    assert url == f"https://a.myshopify.com/admin/api/{app.API_VERSION}/graphql.json"
    assert kw["headers"] == {"X-Shopify-Access-Token": "shpat_x"}
    assert kw["json"] == {"query": "q", "variables": {"v": 1}}


def test_shopify_client_credentials_renewed_once(monkeypatch):
    calls = []

    def post(url, **kw):
        calls.append(url)
        if url.endswith("/access_token"):
            assert kw["json"] == {"grant_type": "client_credentials", "client_id": "i", "client_secret": "s"}
            return Response({"access_token": "tok", "expires_in": 86399})
        assert kw["headers"]["X-Shopify-Access-Token"] == "tok"
        return Response({"data": {}})

    monkeypatch.setattr(app.requests, "post", post)
    s = app.Shopify({"SHOPIFY_STORE": "a.myshopify.com", "SHOPIFY_CLIENT_ID": "i", "SHOPIFY_CLIENT_SECRET": "s"})
    s.graphql("q", {})
    s.graphql("q", {})
    assert [c.rsplit("/", 1)[1] for c in calls] == ["access_token", "graphql.json", "graphql.json"]
    s.expires = time.time() + 60  # about to expire: renewed
    s.graphql("q", {})
    assert calls[-2].endswith("/access_token")


def test_shopify_throttled_then_ok(monkeypatch):
    answers = iter([Response({"errors": [{"extensions": {"code": "THROTTLED"}}]}), Response({"data": {"n": 2}})])
    monkeypatch.setattr(app.requests, "post", lambda url, **kw: next(answers))
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    assert app.Shopify({"SHOPIFY_STORE": "a", "SHOPIFY_ACCESS_TOKEN": "t"}).graphql("q", {}) == {"n": 2}


def test_shopify_errors(monkeypatch):
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    s = app.Shopify({"SHOPIFY_STORE": "a", "SHOPIFY_ACCESS_TOKEN": "t"})
    monkeypatch.setattr(app.requests, "post", lambda url, **kw: Response({"errors": [{"message": "bad field"}]}))
    with pytest.raises(RuntimeError, match="bad field"):
        s.graphql("q", {})
    monkeypatch.setattr(
        app.requests, "post", lambda url, **kw: Response({"errors": [{"extensions": {"code": "THROTTLED"}}]})
    )
    with pytest.raises(RuntimeError, match="throttling"):
        s.graphql("q", {})
    monkeypatch.setattr(app.requests, "post", lambda url, **kw: Response({}, 401))
    with pytest.raises(requests.HTTPError):
        s.graphql("q", {})


# ------------------------------------------------------------------ Sync
class FakeShopify:
    """Pages of orders, or an exception to play the network being down."""

    def __init__(self, pages=(), error=None):
        self.pages, self.error, self.queries = list(pages), error, []

    def graphql(self, query, variables):
        self.queries.append(variables)
        if self.error:
            raise self.error
        nodes = self.pages.pop(0)
        return {
            "orders": {
                "nodes": nodes,
                "pageInfo": {"hasNextPage": bool(self.pages), "endCursor": f"c{len(self.pages)}"},
            }
        }


def test_sync_pages_then_incremental(store):
    shop = FakeShopify([[make(1001, "2026-12-01T10:00:00Z")], [make(1002, "2026-12-03T10:00:00Z")]])
    sync = app.Sync(store, shop)
    assert sync.run() == "2 order(s) read"
    assert shop.queries == [{"q": "", "c": None}, {"q": "", "c": "c1"}]
    assert store.count() == 2
    assert store.get("last_update") == "2026-12-03T10:00:00Z"
    assert store.get("last_error") == ""
    assert store.get("last_success")
    shop.pages = [[]]
    assert sync.run() == "0 order(s) read"
    assert shop.queries[-1] == {"q": "updated_at:>='2026-12-03T09:50:00+00:00'", "c": None}
    assert store.get("last_update") == "2026-12-03T10:00:00Z"  # nothing new: unchanged


def test_sync_offline_keeps_the_copy(store):
    store.save([make(1001)])
    shop = FakeShopify(error=requests.ConnectionError("no route to host"))
    sync = app.Sync(store, shop)
    assert sync.run().startswith("failed: no route to host")
    assert store.count() == 1
    assert "ConnectionError: no route to host" in store.get("last_error")
    assert not sync.running.locked()  # released, the next attempt can run


def test_sync_runs_once_at_a_time(store):
    sync = app.Sync(store, FakeShopify([[]]))
    sync.running.acquire()
    assert sync.run() == "already running"


def test_sync_loop_waits_less_after_a_failure(store, monkeypatch):
    sync = app.Sync(store, FakeShopify(), every=300)
    results, waits = iter(["failed: x", "1 order(s) read"]), []
    monkeypatch.setattr(sync, "run", lambda: next(results))

    def sleep(s):
        waits.append(s)
        if len(waits) == 2:
            raise SystemExit

    monkeypatch.setattr(app.time, "sleep", sleep)
    with pytest.raises(SystemExit):
        sync.loop()
    assert waits == [app.RETRY_SECONDS, 300]


# ------------------------------------------------------------------ server
@pytest.fixture
def server(store):
    store.save([make(1001), make(1002)])
    sync = app.Sync(store, FakeShopify([[make(1003)]]))
    srv = app.server(store, sync, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", sync
    srv.shutdown()
    srv.server_close()


def get(url):
    with urllib.request.urlopen(url, timeout=5) as r:  # noqa: S310 - local test server
        return r.status, r.headers["Content-Type"], r.read()


def test_server_pages(server):
    url, _ = server
    assert get(url + "/")[1].startswith("text/html")
    assert get(url + "/app.js")[1].startswith("text/javascript")
    assert get(url + "/style.css")[1].startswith("text/css")
    assert get(url + "/icon.svg")[1] == "image/svg+xml"


@pytest.mark.parametrize("path", ["/../.env", "/%2e%2e/.env", "/../app.py", "/nothing.js", "/api/nope", "/README.md"])
def test_server_refuses(server, path):
    url, _ = server
    with pytest.raises(HTTPError) as e:
        get(url + path)
    e.value.close()
    assert e.value.code == 404


def test_server_api(server):
    url, _ = server
    _, _, body = get(url + "/api/orders?q=" + urllib.request.quote("#1002"))
    d = json.loads(body)
    assert (d["total"], d["orders"][0]["name"]) == (1, "#1002")
    status = json.loads(get(url + "/api/status")[2])
    assert (status["orders"], status["running"], status["last_success"]) == (2, False, None)

    req = urllib.request.Request(url + "/api/sync", method="POST")  # noqa: S310 - local test server
    with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310
        assert json.loads(r.read()) == {"ok": True}
    for _ in range(100):
        if json.loads(get(url + "/api/status")[2])["orders"] == 3:
            break
        time.sleep(0.02)
    assert json.loads(get(url + "/api/status")[2])["orders"] == 3
    with pytest.raises(HTTPError) as e:
        urllib.request.urlopen(urllib.request.Request(url + "/api/other", method="POST"), timeout=5)  # noqa: S310
    e.value.close()


# ------------------------------------------------------------------ configuration
def test_load_env(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("SHOPIFY_STORE=a.myshopify.com\nPORT=9000\nOTHER=x\n")
    monkeypatch.setattr(app, "HERE", tmp_path)
    monkeypatch.setenv("PORT", "9100")
    monkeypatch.setenv("HOST", "0.0.0.0")  # noqa: S104 - the container's setting
    monkeypatch.setenv("HOME_SECRET", "not read")
    env = app.load_env()
    assert env["SHOPIFY_STORE"] == "a.myshopify.com"
    assert env["PORT"] == "9100"  # the environment wins over .env
    assert env["HOST"] == "0.0.0.0"  # noqa: S104
    assert "HOME_SECRET" not in env


def test_server_host(store):
    every = "0.0.0.0"  # noqa: S104 - what the container asks for
    srv = app.server(store, None, 0, every)
    assert srv.server_address[0] == every
    srv.server_close()
    srv = app.server(store, None, 0)
    assert srv.server_address[0] == "127.0.0.1"  # never the network by default
    srv.server_close()


def test_sigterm_stops_like_ctrl_c():
    with pytest.raises(KeyboardInterrupt):
        app.stop(15, None)


def test_main_refuses_incomplete_config(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "HERE", tmp_path)
    for k in ("SHOPIFY_STORE", "SHOPIFY_ACCESS_TOKEN", "SHOPIFY_CLIENT_ID", "SHOPIFY_CLIENT_SECRET"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(SystemExit, match="SHOPIFY_STORE must look like"):
        app.main()


# ------------------------------------------------------------------ thumbnails
class Image:
    def __init__(self, kind, body=b"img", status=200):
        self.headers, self.content, self.status_code = {"Content-Type": kind}, body, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def test_sync_downloads_each_thumbnail_once(store):
    answers = {
        "https://cdn/a.jpg": Image("image/jpeg; charset=binary", b"A"),
        "https://cdn/b.svg": Image("image/svg+xml"),  # could carry script: refused
        "https://cdn/c.htm": Image("text/html"),
        "https://cdn/d.png": Image("image/png", status=404),
    }
    asked = []

    def download(url):
        asked.append(url)
        if url == "https://cdn/e.png":
            raise requests.ConnectionError("offline")
        return answers[url]

    lines = [line("A", image=u) for u in [*answers, "https://cdn/e.png", "https://cdn/a.jpg"]]
    shop = FakeShopify(
        [[order(lines, id="o1", name="#1")], [order([line("A", image="https://cdn/a.jpg")], id="o2", name="#2")]]
    )
    sync = app.Sync(store, shop, download=download)
    assert sync.run() == "2 order(s) read"
    assert sorted(asked) == sorted([*answers, "https://cdn/e.png"])  # each once, a.jpg shared by two orders
    assert store.image("https://cdn/a.jpg") == ("image/jpeg", b"A")
    for refused in ("https://cdn/b.svg", "https://cdn/c.htm", "https://cdn/d.png", "https://cdn/e.png"):
        assert store.image(refused) is None
    asked.clear()
    shop.pages = [[]]
    sync.run()
    assert "https://cdn/a.jpg" not in asked  # stored: never downloaded again
    assert "https://cdn/e.png" in asked  # failed: tried again


def test_new_schema_rereads_everything(store):
    store.set(last_update="2026-12-03T10:00:00Z", schema="1")
    shop = FakeShopify([[]])
    app.Sync(store, shop).run()
    assert shop.queries[0]["q"] == ""
    assert store.get("schema") == f"{app.SCHEMA}:{','.join(app.core.FIELDS)}"


def test_server_image(server, store):
    url, _ = server
    store.save_image("https://cdn/a.jpg", "image/jpeg", b"JPEG")
    assert get(url + "/api/image?u=" + urllib.request.quote("https://cdn/a.jpg", safe="")) == (
        200,
        "image/jpeg",
        b"JPEG",
    )
    with pytest.raises(HTTPError) as e:
        get(url + "/api/image?u=https://cdn/none.jpg")
    e.value.close()
    assert e.value.code == 404


# ------------------------------------------------------------------ filters
def poster(n, size, colour_key, colour, removed=None):
    lines = [line("Poster", size, attrs=[(colour_key, colour)])]
    if removed:
        lines.append(line("Old", removed, qty=0))
    return order(lines, id=f"o{n}", name=f"#{n}")


def test_store_filters(store):
    store.save(
        [
            poster(1, "30x40", "Couleur", "Noir"),
            poster(2, "30x40", "Colour", "Black", removed="50x70"),
            poster(3, "40x50", "Couleur", "Blanc"),
            poster(4, "40x50", "Couleur", "Blanc"),
        ]
    )
    names = lambda r: sorted(o["name"] for o in r[0])  # noqa: E731
    assert store.filters()[0] == {
        "name": "Option 1",
        "values": [{"value": "30x40", "count": 2}, {"value": "40x50", "count": 2}],
    }
    assert [f["name"] for f in store.filters()] == ["Option 1", "Couleur"]  # "Colour: Black" is seen once only
    assert names(store.search("", filters=[("Option 1", "30x40"), ("Option 1", "40x50")])) == [
        "#1",
        "#2",
        "#3",
        "#4",
    ]  # OR
    assert names(store.search("", filters=[("Option 1", "40x50"), ("Couleur", "Blanc")])) == ["#3", "#4"]  # AND
    assert names(store.search("", filters=[("Option 1", "50x70")])) == []  # removed lines are not filters
    assert names(store.search("noir", filters=[("Option 1", "30x40")])) == ["#1"]  # with the search bar
    store.save_settings(list(app.core.FIELDS), "", "Couleur: Colour\nNoir: Black")
    assert store.filters()[1] == {
        "name": "Couleur",
        "values": [{"value": "Blanc", "count": 2}, {"value": "Noir", "count": 2}],
    }
    assert names(store.search("", filters=[("Couleur", "Noir")])) == ["#1", "#2"]
    store.save([poster(1, "40x50", "Couleur", "Blanc")])  # an edited order is filed again
    assert names(store.search("", filters=[("Option 1", "30x40")])) == ["#2"]


def test_store_strict_filters(store):
    def multi(n, *lines):
        return order(
            [line("Poster", size, attrs=[("Couleur", colour)]) for size, colour in lines], id=f"o{n}", name=f"#{n}"
        )

    store.save(
        [
            multi(1, ("30x40", "Noir")),
            multi(2, ("30x40", "Noir"), ("40x50", "Blanc")),
            multi(3, ("30x40", "Noir"), ("30x40", "Blanc")),
            order([line("Poster", "30x40", attrs=[("Couleur", "Noir")]), line("Gift card")], id="o4", name="#4"),
        ]
    )
    names = lambda r: sorted(o["name"] for o in r[0])  # noqa: E731
    chosen = [("Option 1", "30x40"), ("Couleur", "Noir")]
    assert names(store.search("", filters=chosen)) == ["#1", "#2", "#3", "#4"]  # at least one
    assert names(store.search("", filters=chosen, strict=True)) == ["#1", "#4"]  # only that; a gift card is fine
    assert names(store.search("", strict=True)) == ["#1", "#2", "#3", "#4"]  # strict alone filters nothing


def test_store_filter_none(store):
    store.save(
        [
            order([line("Poster", attrs=[("NFC", "Yes")])], id="o1", name="#1"),
            order([line("Poster", attrs=[("NFC", "Yes")])], id="o2", name="#2"),
            order([line("Poster", attrs=[("Chip", "Yes")])], id="o3", name="#3"),
            order([line("Poster")], id="o4", name="#4"),
        ]
    )
    store.save_settings(list(app.core.FIELDS), "", "NFC: Chip")
    names = lambda r: sorted(o["name"] for o in r[0])  # noqa: E731
    assert store.filters() == [{"name": "NFC", "values": [{"value": "Yes", "count": 3}, {"value": "", "count": 1}]}]
    assert names(store.search("", filters=[("NFC", "")])) == ["#4"]  # without, any language
    assert names(store.search("", filters=[("NFC", ""), ("NFC", "Yes")])) == ["#1", "#2", "#3", "#4"]  # either
    assert names(store.search("", filters=[("NFC", "")], strict=True)) == ["#4"]


def test_store_fills_filters_of_an_older_copy(tmp_path):
    path = tmp_path / "old.db"
    s = app.Store(path)
    s.save([poster(1, "30x40", "Couleur", "Noir")])
    s.db.execute("delete from facets")
    s.db.commit()
    s.db.close()
    s = app.Store(path)
    assert s.filters() == []  # same rules version: nothing refiled
    s.set(facets="1")  # older rules: refiled at the next start
    s.db.close()
    s = app.Store(path)
    assert s.get("facets") == app.FACETS
    assert s.filters()[0]["values"] == [{"value": "30x40", "count": 1}]
    s.db.close()


def test_server_filters(server, store):
    url, _ = server
    store.save([poster(1, "30x40", "Couleur", "Noir"), poster(2, "30x40", "Couleur", "Noir")])
    assert json.loads(get(url + "/api/filters")[2])[1]["name"] == "Couleur"
    f = urllib.request.quote(json.dumps([["Couleur", "Noir"]]))
    d = json.loads(get(url + "/api/orders?f=" + f)[2])
    assert (d["total"], d["page"]) == (2, 1)
    assert json.loads(get(url + "/api/orders?f=garbage")[2])["total"] == 4  # a bad filter is ignored
    store.save([order([line("Poster", "30x40", attrs=[("Couleur", "Noir")]), line("P", "40x50")], id="o3", name="#3")])
    f = urllib.request.quote(json.dumps([["Option 1", "30x40"]]))
    assert json.loads(get(url + "/api/orders?f=" + f)[2])["total"] == 3
    assert json.loads(get(url + "/api/orders?strict=1&f=" + f)[2])["total"] == 2


# ------------------------------------------------------------------ settings
def test_settings_default_and_saved(store):
    assert store.settings() == {"fields": list(app.core.FIELDS), "lang": "", "aliases": ""}
    store.save_settings(["images", "bogus"], "fr", "Black: Noir")
    assert store.settings() == {"fields": ["images"], "lang": "fr", "aliases": "Black: Noir"}
    store.save_settings([], "xx")
    assert store.settings() == {"fields": [], "lang": "", "aliases": ""}


def test_sync_follows_the_settings(store):
    store.save_settings(["customer"], "en")
    shop = FakeShopify([[order([line("A", image="https://cdn/a.jpg")], id="o1")]])
    asked = []
    sync = app.Sync(store, shop, download=lambda u: asked.append(u))
    sync.run()
    assert asked == []  # images unticked: none downloaded
    assert store.get("schema") == f"{app.SCHEMA}:customer"
    store.save_settings(["customer", "notes"], "en")
    shop.pages = [[]]
    sync.run()
    assert shop.queries[-1]["q"] == ""  # new fields: every order is read again


def post(url, body, headers=None):
    req = urllib.request.Request(  # noqa: S310 - local test server
        url,
        data=json.dumps(body).encode() if not isinstance(body, bytes) else body,
        method="POST",
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310
        return json.loads(r.read())


def test_server_settings(server, store):
    url, _ = server
    d = json.loads(get(url + "/api/settings")[2])
    assert d["fields"] == list(app.core.FIELDS)
    assert {"key": "customer", "scope": "read_customers"} in d["available"]
    saved = post(url + "/api/settings", {"fields": ["notes"], "lang": "fr", "aliases": "Black: Noir"})
    assert saved == {"fields": ["notes"], "lang": "fr", "aliases": "Black: Noir"}
    assert store.settings()["lang"] == "fr"
    for bad in (b"not json", {"lang": "fr"}, {"fields": 3}):
        with pytest.raises(HTTPError) as e:
            post(url + "/api/settings", bad)
        e.value.close()
        assert e.value.code == 400


@pytest.mark.parametrize("headers", [{"Host": "evil.example:8777"}, {"Origin": "https://evil.example"}])
def test_server_refuses_other_sites(server, headers):
    url, _ = server
    for call in (lambda: get_with(url + "/api/orders", headers), lambda: post(url + "/api/sync", {}, headers)):
        with pytest.raises(HTTPError) as e:
            call()
        e.value.close()
        assert e.value.code == 403


def get_with(url, headers):
    req = urllib.request.Request(url, headers=headers)  # noqa: S310 - local test server
    with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310
        return r.read()


def test_server_accepts_its_own_origin(server):
    url, _ = server
    port = url.rsplit(":", 1)[1]
    assert get_with(url + "/api/status", {"Origin": f"http://127.0.0.1:{port}"})
    assert get_with(url.replace("127.0.0.1", "localhost") + "/api/status", {})


def test_marks_are_local_filters_kept_across_syncs(store):
    store.save([make(1001), make(1002)])
    oid = "gid://shopify/Order/1001"
    store.mark(oid, True, "2026-12-10")
    found = {o["name"]: o for o in store.search("")[0]}
    assert (found["#1001"]["done"], found["#1001"]["printed"]) == (1, "2026-12-10")
    assert (found["#1002"]["done"], found["#1002"]["printed"]) == (0, "")
    names = lambda f: [o["name"] for o in store.search("", filters=f)[0]]  # noqa: E731
    assert names([("Printed", "2026-12-10")]) == ["#1001"]
    assert names([("Done", "")]) == ["#1002"]
    store.save([make(1001, updated="2026-12-02T10:00:00Z")])  # a sync re-reads the order: marks stay
    assert names([("Done", "Yes")]) == ["#1001"]
    store.mark(oid, False, "")
    assert names([("Done", "Yes")]) == []
    assert [f["name"] for f in store.filters()] == ["Option 1"]


def test_server_mark(server, store):
    url, _ = server
    oid = "gid://shopify/Order/1001"
    assert post(url + "/api/mark", {"id": oid, "done": True, "printed": "2026-12-10"}) == {
        "id": oid,
        "done": True,
        "printed": "2026-12-10",
    }
    assert store.marks() == {oid: (1, "2026-12-10")}
    for bad in (b"not json", [1], {"id": oid, "printed": "demain"}):
        with pytest.raises(HTTPError) as e:
            post(url + "/api/mark", bad)
        e.value.close()
        assert e.value.code == 400
