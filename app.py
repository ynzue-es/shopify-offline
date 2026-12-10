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
import signal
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
PER_PAGE = 50  # orders per page of the list, like the Shopify admin
RETRY_SECONDS = 60  # after a failed sync (no network), try again sooner
# Bump when the query reads new fields: the next sync then re-reads every order
# instead of only those changed since the last pass (2: line item images,
# 3: fields chosen in the settings).
SCHEMA = "3"
# Version of the filter rules (core.facets): a change refiles the local copy.
FACETS = "2"
# Thumbnails are stored IN the database, so they show offline too. Shopify's
# CDN resizes them: 160 px is enough to recognise a product, about 8 KB each.
THUMBNAIL = 160
LANGS = ("en", "fr")
DOWNLOADS = 8  # thumbnails downloaded in parallel
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}


# --------------------------------------------------------------------------
# Local database
# --------------------------------------------------------------------------
class Store:
    """The copy of the orders and the sync state. One SQLite connection is shared
    by the server threads and the sync thread, so EVERY statement, reads
    included, runs under one lock: a read slipping into another thread's open
    transaction returned settings from before a save (seen in the tests)."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self._write(
            "create table if not exists orders (id text primary key, number integer, updated text, "
            "raw text, search text)"
        )
        self._write("create table if not exists state (key text primary key, value text)")
        self._write("create table if not exists images (url text primary key, type text, data blob)")
        # What each order can be filtered on (core.facets), kept apart so a filter
        # is an indexed lookup and not a scan of every order's JSON.
        self._write("create table if not exists facets (order_id text, name text, value text)")
        self._write("create index if not exists facets_pair on facets (name, value)")
        # The user's own marks on an order (core.mark_facets): kept here only,
        # never sent to Shopify, and untouched by a sync.
        self._write("create table if not exists marks (order_id text primary key, done integer, printed text)")
        if self.get("facets") != FACETS:
            # A copy made before filters existed, or with older rules: refile every
            # order from what is stored, no need to download anything.
            self.index_facets([json.loads(raw) for (raw,) in self._read("select raw from orders")])
            self.set(facets=FACETS)

    def _read(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def _write(self, sql, rows=None):
        with self.lock:
            if rows is None:
                self.db.execute(sql)
            else:
                self.db.executemany(sql, rows)
            self.db.commit()

    def get(self, key):
        r = self._read("select value from state where key=?", (key,))
        return r[0][0] if r else None

    def set(self, **kw):
        self._write("insert or replace into state values (?,?)", [(k, str(v)) for k, v in kw.items()])

    def save(self, orders):
        rows = []
        for o in orders:
            v = core.view(o)
            rows.append(
                (o["id"], v["number"], o["updatedAt"], json.dumps(o, ensure_ascii=False), core.search_text(o, v))
            )
        self._write("insert or replace into orders values (?,?,?,?,?)", rows)
        self.index_facets(orders)

    def index_facets(self, orders):
        marks = self.marks()
        with self.lock:
            self.db.executemany("delete from facets where order_id=?", [(o["id"],) for o in orders])
            self.db.executemany(
                "insert into facets values (?,?,?)",
                [
                    (o["id"], n, v)
                    for o in orders
                    for n, v in core.facets(o) + core.mark_facets(*marks.get(o["id"], (0, "")))
                ],
            )
            self.db.commit()

    def marks(self):
        return {oid: (done, printed) for oid, done, printed in self._read("select * from marks")}

    def mark(self, order_id, done, printed):
        """Ticks the order done and/or sets its print day, then refiles its filters."""
        self._write("insert or replace into marks values (?,?,?)", [(order_id, int(done), printed)])
        self.index_facets([json.loads(raw) for (raw,) in self._read("select raw from orders where id=?", (order_id,))])

    def filters(self):
        """The filters the page offers, with the number of orders behind each value."""
        rows = self._read("select order_id, name, value from facets")
        return core.filter_list(rows, self.aliases(), self.count())

    def aliases(self):
        return core.read_aliases(self.get("aliases") or "")

    def missing_images(self):
        """Thumbnails of every stored order that are not downloaded yet."""
        have = {r[0] for r in self._read("select url from images")}
        urls = (u for (raw,) in self._read("select raw from orders") for u in core.image_urls(json.loads(raw)))
        return [u for u in dict.fromkeys(urls) if u not in have]

    def save_image(self, url, content_type, data):
        self._write("insert or replace into images values (?,?,?)", [(url, content_type, data)])

    def image(self, url):
        r = self._read("select type, data from images where url=?", (url,))
        return r[0] if r else None

    def settings(self):
        """Ticked field groups and interface language, as saved from the settings panel."""
        fields = self.get("fields")
        return {
            "fields": core.clean_fields(json.loads(fields) if fields else None),
            "lang": self.get("lang") or "",
            "aliases": self.get("aliases") or "",
        }

    def save_settings(self, fields, lang, aliases=""):
        self.set(fields=json.dumps(core.clean_fields(fields)), lang=lang if lang in LANGS else "", aliases=aliases)

    def count(self):
        return self._read("select count(*) from orders")[0][0]

    def search(self, q, limit=PER_PAGE, offset=0, filters=(), strict=False):
        """Every typed term must appear somewhere in the order; "-term" excludes.
        Filters narrow it further (see core.filter_groups).
        An exact order number comes first, then the most recent orders."""
        keep, drop = core.query_terms(q)
        clauses = ["search like ? escape '\\'"] * len(keep) + ["search not like ? escape '\\'"] * len(drop)
        args = [core.like(t) for t in keep + drop]
        if filters:
            stored = self._read("select distinct name, value from facets")
            for group in core.filter_groups(filters, stored, self.aliases()):
                either = []
                if group["pairs"]:
                    pairs = " or ".join(["(name=? and value=?)"] * len(group["pairs"]))
                    either.append(f"id in (select order_id from facets where {pairs})")  # noqa: S608 - only "?"
                    args += [x for pair in group["pairs"] for x in pair]
                if group["absent"]:
                    names = ",".join("?" * len(group["absent"]))
                    either.append(f"id not in (select order_id from facets where name in ({names}))")  # noqa: S608
                    args += group["absent"]
                # Nothing left to match (a value no order has anymore): no order.
                clauses.append("(" + (" or ".join(either) or "0") + ")")
            excluded = core.filter_excluded(filters, stored, self.aliases()) if strict else []
            if excluded:
                # Strict: nothing else under the chosen filters ("only 30x40 black").
                pairs = " or ".join(["(name=? and value=?)"] * len(excluded))
                clauses.append(f"id not in (select order_id from facets where {pairs})")  # noqa: S608 - only "?"
                args += [x for pair in excluded for x in pair]
        where = (" where " + " and ".join(clauses)) if clauses else ""
        rows = self._read(
            f"select raw from orders{where} order by (number = ?) desc, number desc limit ? offset ?",  # noqa: S608 - only "?" placeholders
            [*args, core.exact_number(keep), limit, offset],
        )
        total = self._read(f"select count(*) from orders{where}", args)[0][0]  # noqa: S608
        aliases, marks = self.aliases(), self.marks()
        orders = [json.loads(r[0]) for r in rows]
        return [
            core.view(o)
            | {"highlights": core.highlights(o, aliases)}
            | dict(zip(("done", "printed"), marks.get(o["id"], (0, "")), strict=True))
            for o in orders
        ], total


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
            fields = self.store.settings()["fields"]
            version = core.schema(SCHEMA, fields)
            query = core.build_query(fields, PAGE_SIZE, THUMBNAIL)
            fresh = self.store.get("schema") != version
            q = "" if fresh else core.sync_filter(self.store.get("last_update"))
            start, cursor, n, latest = time.time(), None, 0, self.store.get("last_update") or ""
            while True:
                d = self.shopify.graphql(query, {"q": q, "c": cursor})["orders"]
                self.store.save(d["nodes"])
                latest = max([latest, *(o["updatedAt"] for o in d["nodes"])])
                n += len(d["nodes"])
                self.store.set(progress=n)
                if not d["pageInfo"]["hasNextPage"]:
                    break
                cursor = d["pageInfo"]["endCursor"]
            if "images" in fields:
                self.images()
            self.store.set(
                schema=version,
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

        def local(self):
            """Only this computer's own page may talk to the server. The Host check
            stops DNS rebinding (a website pointing its own name at 127.0.0.1 to read
            the orders); the Origin check stops other sites from posting to it."""
            port = self.server.server_port
            allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in allowed and (origin is None or origin.removeprefix("http://") in allowed)

        def do_GET(self):
            if not self.local():
                return self.send({"error": "forbidden"}, code=403)
            u = urlparse(self.path)
            if u.path == "/api/settings":
                return self.send(
                    store.settings()
                    | {"available": [{"key": k, "scope": v.get("scope")} for k, v in core.FIELDS.items()]}
                )
            if u.path == "/api/orders":
                qs = parse_qs(u.query)
                q = qs.get("q", [""])[0]
                chosen = core.parse_filters(qs.get("f", ["[]"])[0])
                strict = qs.get("strict", [""])[0] == "1"
                total = store.search(q, limit=0, filters=chosen, strict=strict)[1]
                page = core.page_number(qs.get("page", ["1"])[0], total, PER_PAGE)
                orders, total = store.search(q, PER_PAGE, (page - 1) * PER_PAGE, chosen, strict)
                return self.send({"orders": orders, "total": total, "page": page, "per_page": PER_PAGE})
            if u.path == "/api/filters":
                return self.send(store.filters())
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
            if not self.local():
                return self.send({"error": "forbidden"}, code=403)
            if self.path == "/api/settings":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                    fields, lang = list(body["fields"]), str(body.get("lang", ""))
                    aliases = str(body.get("aliases", ""))
                except (ValueError, KeyError, TypeError):
                    return self.send({"error": "bad request"}, code=400)
                store.save_settings(fields, lang, aliases)
                # New fields: the sync re-reads every order with the new query.
                threading.Thread(target=sync.run, daemon=True).start()
                return self.send(store.settings())
            if self.path == "/api/mark":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                    order_id, done, printed = core.clean_mark(body)
                except (ValueError, AttributeError):
                    return self.send({"error": "bad request"}, code=400)
                store.mark(order_id, done, printed)
                return self.send({"id": order_id, "done": done, "printed": printed})
            if self.path == "/api/sync":
                threading.Thread(target=sync.run, daemon=True).start()
                return self.send({"ok": True})
            return self.send({"error": "not found"}, code=404)

    return Handler


def server(store, sync, port, host="127.0.0.1"):
    """127.0.0.1 by default: nothing else on the network can reach the orders.
    The container listens on 0.0.0.0 because its 127.0.0.1 is its own, unreachable
    from the computer; Docker then publishes the port on the computer's 127.0.0.1
    only (compose.yaml), and the Host check still refuses any other name."""
    return ThreadingHTTPServer((host, port), handler(store, sync))


def stop(*_):
    """SIGTERM (docker stop, a service manager) ends like Ctrl+C. Without it,
    Python running as PID 1 in a container ignores SIGTERM and Docker has to kill
    it after 10 seconds, possibly in the middle of writing the database."""
    raise KeyboardInterrupt


def load_env():
    """.env, then the process environment on top (handy for a service manager)."""
    env_file = HERE / ".env"
    env = core.read_env(env_file.read_text()) if env_file.exists() else {}
    return env | {
        k: v
        for k, v in os.environ.items()
        if k.startswith("SHOPIFY_") or k in ("HOST", "PORT", "SYNC_MINUTES", "DATABASE")
    }


def main():
    env = load_env()
    problems = core.check_config(env)
    if problems:
        sys.exit("Configuration incomplete (copy .env.example to .env):\n  - " + "\n  - ".join(problems))
    store = Store(env.get("DATABASE", HERE / "orders.db"))
    sync = Sync(store, Shopify(env), every=int(env.get("SYNC_MINUTES", "5")) * 60)
    threading.Thread(target=sync.loop, daemon=True).start()
    srv = server(store, sync, int(env.get("PORT", "8777")), env.get("HOST", "127.0.0.1"))
    signal.signal(signal.SIGTERM, stop)
    url = f"http://127.0.0.1:{srv.server_port}"
    print(f"Shopify Offline running at {url}  (Ctrl+C to stop)")
    if not os.environ.get("NO_BROWSER"):
        webbrowser.open(url)
    with contextlib.suppress(KeyboardInterrupt):
        srv.serve_forever()


if __name__ == "__main__":
    main()
