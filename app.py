#!/usr/bin/env python3
"""Shopify Offline: your Shopify orders, searchable without a network.

A local copy (SQLite) of your store's orders, served at http://127.0.0.1:8777.
It syncs by itself every few minutes when the network is there, and on demand
with the "Sync" button. Without a network, you browse the last copy.

Configuration lives in .env (see .env.example). Pure rules are in core.py;
this file holds the network, the database and the web server.

    .venv/bin/python app.py
"""

import contextlib
import json
import os
import sqlite3
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

import core

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
API_VERSION = "2026-10"
PAGE_SIZE = 25  # orders per GraphQL page, kept low so a page stays under the query cost limit
RESULTS = 200  # orders returned per search; the total count is sent separately
RETRY_SECONDS = 60  # after a failed sync (no network), try again sooner
# Bump when the query reads new fields: the next sync then re-reads every order
# instead of only those changed since the last pass (2: line item images).
SCHEMA = "2"
# Thumbnails are stored IN the database, so they show offline too. Shopify's
# CDN resizes them: 160 px is enough to recognise a product, about 8 KB each.
THUMBNAIL = 160
DOWNLOADS = 8  # thumbnails downloaded in parallel
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}

ORDERS = """query($q: String!, $c: String) { orders(first: PAGE_SIZE, after: $c, query: $q, sortKey: UPDATED_AT) {
  pageInfo { hasNextPage endCursor }
  nodes { id name createdAt updatedAt cancelledAt displayFinancialStatus displayFulfillmentStatus
    email phone note tags
    totalPriceSet { shopMoney { amount currencyCode } }
    customer { firstName lastName email phone }
    shippingAddress { name company address1 address2 zip city province country phone }
    shippingLine { title }
    fulfillments { trackingInfo { number company url } }
    metafields(first: 20) { nodes { namespace key value } }
    lineItems(first: 100) { nodes { title variantTitle sku quantity currentQuantity
      image { url(transform: { maxWidth: THUMBNAIL, maxHeight: THUMBNAIL }) }
      customAttributes { key value }
      lineItemGroup { id title customAttributes { key value } } } } } } }""".replace(
    "PAGE_SIZE", str(PAGE_SIZE)
).replace("THUMBNAIL", str(THUMBNAIL))


# --------------------------------------------------------------------------
# Local database
# --------------------------------------------------------------------------
class Store:
    """The copy of the orders and the sync state. One connection shared by the
    server threads and the sync thread; writes happen under a lock."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.execute(
            "create table if not exists orders (id text primary key, number integer, updated text, "
            "raw text, search text)"
        )
        self.db.execute("create table if not exists state (key text primary key, value text)")
        self.db.execute("create table if not exists images (url text primary key, type text, data blob)")

    def get(self, key):
        r = self.db.execute("select value from state where key=?", (key,)).fetchone()
        return r[0] if r else None

    def set(self, **kw):
        with self.lock:
            self.db.executemany("insert or replace into state values (?,?)", [(k, str(v)) for k, v in kw.items()])
            self.db.commit()

    def save(self, orders):
        rows = []
        for o in orders:
            v = core.view(o)
            rows.append(
                (o["id"], v["number"], o["updatedAt"], json.dumps(o, ensure_ascii=False), core.search_text(o, v))
            )
        with self.lock:
            self.db.executemany("insert or replace into orders values (?,?,?,?,?)", rows)
            self.db.commit()

    def missing_images(self):
        """Thumbnails of every stored order that are not downloaded yet."""
        have = {r[0] for r in self.db.execute("select url from images")}
        urls = (u for (raw,) in self.db.execute("select raw from orders") for u in core.image_urls(json.loads(raw)))
        return [u for u in dict.fromkeys(urls) if u not in have]

    def save_image(self, url, content_type, data):
        with self.lock:
            self.db.execute("insert or replace into images values (?,?,?)", (url, content_type, data))
            self.db.commit()

    def image(self, url):
        return self.db.execute("select type, data from images where url=?", (url,)).fetchone()

    def count(self):
        return self.db.execute("select count(*) from orders").fetchone()[0]

    def search(self, q, limit=RESULTS):
        """Every typed term must appear somewhere in the order; "-term" excludes.
        An exact order number comes first, then the most recent orders."""
        keep, drop = core.query_terms(q)
        clauses = ["search like ? escape '\\'"] * len(keep) + ["search not like ? escape '\\'"] * len(drop)
        where = (" where " + " and ".join(clauses)) if clauses else ""
        args = [core.like(t) for t in keep + drop]
        rows = self.db.execute(
            f"select raw from orders{where} order by (number = ?) desc, number desc limit ?",  # noqa: S608 - only "?" placeholders
            [*args, core.exact_number(keep), limit],
        ).fetchall()
        total = self.db.execute(f"select count(*) from orders{where}", args).fetchone()[0]  # noqa: S608
        return [core.view(json.loads(r[0])) for r in rows], total


# --------------------------------------------------------------------------
# Shopify
# --------------------------------------------------------------------------
class Shopify:
    """Admin GraphQL API, with either a fixed access token (custom app made in
    the Shopify admin) or client credentials (app from the Dev Dashboard,
    whose token lasts 24 h and is renewed one hour before it expires)."""

    def __init__(self, env):
        self.env = env
        self.token = env.get("SHOPIFY_ACCESS_TOKEN") or None
        self.expires = float("inf") if self.token else 0

    def _token(self):
        if self.expires > time.time() + 3600:
            return self.token
        r = requests.post(
            f"https://{self.env['SHOPIFY_STORE']}/admin/oauth/access_token",
            timeout=20,
            json={
                "grant_type": "client_credentials",
                "client_id": self.env["SHOPIFY_CLIENT_ID"],
                "client_secret": self.env["SHOPIFY_CLIENT_SECRET"],
            },
        )
        r.raise_for_status()
        d = r.json()
        self.token, self.expires = d["access_token"], time.time() + int(d.get("expires_in", 86399))
        return self.token

    def graphql(self, query, variables):
        for attempt in range(5):
            r = requests.post(
                f"https://{self.env['SHOPIFY_STORE']}/admin/api/{API_VERSION}/graphql.json",
                timeout=60,
                headers={"X-Shopify-Access-Token": self._token()},
                json={"query": query, "variables": variables},
            )
            r.raise_for_status()
            d = r.json()
            if not d.get("errors"):
                return d["data"]
            if any((e.get("extensions") or {}).get("code") == "THROTTLED" for e in d["errors"]):
                time.sleep(2**attempt)
                continue
            raise RuntimeError(d["errors"])
        raise RuntimeError("Shopify kept throttling the request")


class Sync:
    """Re-reads what changed since the last successful pass. A failure (no
    network) is recorded and erases nothing: the copy stays browsable."""

    def __init__(self, store, shopify, every=300, download=None):
        self.store, self.shopify, self.every = store, shopify, every
        self.download = download or (lambda url: requests.get(url, timeout=20))
        self.running = threading.Lock()

    def images(self):
        """Downloads the thumbnails not stored yet. One that fails is skipped
        and tried again at the next sync: a missing picture never blocks the orders.
        Only raster images are kept: the page serves them from its own origin,
        so an HTML or SVG answer would be a way to run script there."""

        def fetch(url):
            try:
                r = self.download(url)
                r.raise_for_status()
            except requests.RequestException:
                return url, None
            return url, r

        got = 0
        # A few at a time: the first sync of a store has hundreds of them.
        with ThreadPoolExecutor(DOWNLOADS) as pool:
            for url, r in pool.map(fetch, self.store.missing_images()):
                kind = r.headers.get("Content-Type", "").split(";")[0].strip().lower() if r else ""
                if kind in IMAGE_TYPES:
                    self.store.save_image(url, kind, r.content)
                    got += 1
        return got

    def run(self):
        if not self.running.acquire(blocking=False):
            return "already running"
        try:
            fresh = self.store.get("schema") != SCHEMA
            q = "" if fresh else core.sync_filter(self.store.get("last_update"))
            start, cursor, n, latest = time.time(), None, 0, self.store.get("last_update") or ""
            while True:
                d = self.shopify.graphql(ORDERS, {"q": q, "c": cursor})["orders"]
                self.store.save(d["nodes"])
                latest = max([latest, *(o["updatedAt"] for o in d["nodes"])])
                n += len(d["nodes"])
                self.store.set(progress=n)
                if not d["pageInfo"]["hasNextPage"]:
                    break
                cursor = d["pageInfo"]["endCursor"]
            self.images()
            self.store.set(
                schema=SCHEMA,
                last_update=latest,
                last_success=datetime.now(UTC).isoformat(),
                last_error="",
                last_count=n,
                last_duration=round(time.time() - start, 1),
            )
            return f"{n} order(s) read"
        except Exception as e:  # noqa: BLE001 - offline: record it, keep the copy
            self.store.set(last_error=f"{datetime.now(UTC).isoformat()} {type(e).__name__}: {e}"[:300])
            return f"failed: {e}"
        finally:
            self.running.release()

    def loop(self):
        while True:
            result = self.run()
            time.sleep(RETRY_SECONDS if result.startswith("failed") else self.every)


# --------------------------------------------------------------------------
# Web server
# --------------------------------------------------------------------------
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
}


def handler(store, sync):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, body, content_type="application/json; charset=utf-8", code=200):
            b = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/api/orders":
                orders, total = store.search(parse_qs(u.query).get("q", [""])[0])
                return self.send({"orders": orders, "total": total})
            if u.path == "/api/image":
                found = store.image(parse_qs(u.query).get("u", [""])[0])
                if found:
                    return self.send(found[1], found[0])
                return self.send({"error": "not found"}, code=404)
            if u.path == "/api/status":
                return self.send(
                    {k: store.get(k) for k in ("last_success", "last_error", "progress")}
                    | {"orders": store.count(), "running": sync.running.locked()}
                )
            f = STATIC / ("index.html" if u.path == "/" else u.path.lstrip("/"))
            # Only files sitting directly in static/: never ../.env or the database.
            if f.resolve().parent == STATIC and f.suffix in TYPES and f.is_file():
                return self.send(f.read_bytes(), TYPES[f.suffix])
            return self.send({"error": "not found"}, code=404)

        def do_POST(self):
            if self.path == "/api/sync":
                threading.Thread(target=sync.run, daemon=True).start()
                return self.send({"ok": True})
            return self.send({"error": "not found"}, code=404)

    return Handler


def server(store, sync, port):
    return ThreadingHTTPServer(("127.0.0.1", port), handler(store, sync))


def load_env():
    """.env, then the process environment on top (handy for a service manager)."""
    env_file = HERE / ".env"
    env = core.read_env(env_file.read_text()) if env_file.exists() else {}
    return env | {
        k: v for k, v in os.environ.items() if k.startswith("SHOPIFY_") or k in ("PORT", "SYNC_MINUTES", "DATABASE")
    }


def main():
    env = load_env()
    problems = core.check_config(env)
    if problems:
        sys.exit("Configuration incomplete (copy .env.example to .env):\n  - " + "\n  - ".join(problems))
    store = Store(env.get("DATABASE", HERE / "orders.db"))
    sync = Sync(store, Shopify(env), every=int(env.get("SYNC_MINUTES", "5")) * 60)
    threading.Thread(target=sync.loop, daemon=True).start()
    srv = server(store, sync, int(env.get("PORT", "8777")))
    url = f"http://127.0.0.1:{srv.server_port}"
    print(f"Shopify Offline running at {url}  (Ctrl+C to stop)")
    if not os.environ.get("NO_BROWSER"):
        webbrowser.open(url)
    with contextlib.suppress(KeyboardInterrupt):
        srv.serve_forever()


if __name__ == "__main__":
    main()
