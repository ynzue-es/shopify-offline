<p align="center"><img src="docs/banner.svg" alt="Shopify Offline" width="100%"></p>

<p align="center"><b>English</b> · <a href="README.fr.md">Français</a></p>

**Shopify Offline** keeps a copy of your Shopify orders on your own computer, so you can still search and read them
where the network is bad or missing: a workshop, a garage, a warehouse, a market stall, a basement packing room.

It syncs by itself whenever the network is back, and you can sync by hand with one click.
It only **reads** your store: it never changes an order.

<p align="center"><img src="docs/screenshot.png" alt="Searching for an order" width="100%"></p>

## What you get

- **Search anything.** Order number, customer, email, phone, address, city, product, variant, SKU, line item
  properties, metafields, tracking number, tags, notes. Type a few words in any order: every word must appear somewhere
  in the order. Accents and case don't matter. Put `-` in front of a word to exclude it.
- **Filters, like in the Shopify admin.** Variant (size, colour…) and item properties become filter menus by
  themselves, with the number of orders behind each value. Two values of one filter add up (30x40 or 40x50), two
  filters narrow down (30x40 and black), and they work together with the search bar. Tick **Only these** for
  orders holding nothing else: only 30x40 black, no 40x50 or white besides. Customers who write properties
  in their own language? Group "Black", "Schwarz" and "Noir" under one label in the settings.
- **The whole order on one screen.** Items with their variant, SKU and properties (engraving, colour, size, gift
  message…). Bundles and add-ons are shown on the card of the item they belong to. Links in properties and
  metafields are clickable.
- **Works offline.** The copy lives in a single SQLite file. A green dot means up to date, a red dot means offline and
  tells you how old the copy is.
- **Automatic sync**, every 5 minutes by default. Only what changed since the last sync is downloaded, and a failed
  attempt is retried every minute until the network comes back. The **Sync** button syncs right away.
- **You choose what is kept.** A settings panel (the gear) lists what can be downloaded: customer, address,
  totals, shipping and tracking, notes and tags, metafields, item properties, thumbnails. Untick what you don't need
  and it is never downloaded.
- **English or French**, picked from your browser and changeable in the settings.
- **Product thumbnails**, small (160 px) and stored in the copy, so you recognise an item at a glance, offline too.
- **Nothing to host.** A small Python program and a web page at `http://127.0.0.1:8777`, visible from your computer only.

## Quick start

### With Docker (recommended)

You need **Docker** ([Docker Desktop](https://www.docker.com/products/docker-desktop/) on Mac and Windows).

```bash
git clone https://github.com/ynzue-es/shopify-offline.git
cd shopify-offline
cp .env.example .env         # then put your store and your key in .env
docker compose up -d         # or: make up
```

Open `http://127.0.0.1:8777`. The app restarts with the computer, and your copy of the orders lives in a Docker
volume that survives updates (`git pull && docker compose up -d --build`). `docker compose logs -f` shows what it
does, `docker compose down` stops it.

The container runs as an unprivileged user on a read-only filesystem, without Linux capabilities, and is published
on `127.0.0.1` only. Your key is read from `.env` at run time and never copied into the image.

### Without Docker

You need **Python 3.11 or newer** ([python.org](https://www.python.org/downloads/)).

```bash
make install                 # or: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env
make run                     # or: .venv/bin/python app.py
```

The first sync reads all your orders (about 20 seconds for 700 orders), the next ones only read what changed.

## Getting your API key

The app needs read access to your orders. The simplest way is a **custom app** made in your Shopify admin:

1. **Settings › Apps and sales channels › Develop apps › Create an app.** Name it "Shopify Offline".
2. **Configure Admin API scopes** and tick:
   - `read_orders`
   - `read_all_orders`, if you want orders older than 60 days (Shopify may ask you to request it)
   - `read_customers`, to see customer names and addresses
3. **Install app**, then reveal the **Admin API access token** (it starts with `shpat_`). Shopify shows it only once.
4. Put it in `.env`:

   ```ini
   SHOPIFY_STORE=your-store.myshopify.com
   SHOPIFY_ACCESS_TOKEN=shpat_...
   ```

Already have an app from the Shopify **Dev Dashboard**, installed on your own store? Use its client ID and secret
instead of the token (`SHOPIFY_CLIENT_ID`, `SHOPIFY_CLIENT_SECRET`). The app renews its 24-hour token by itself.

## Search examples

| You type | You get |
|---|---|
| `1582` or `#1582` | order #1582 first, then any order containing "1582" |
| `lopez porto` | orders where both words appear: customer, address, anything |
| `engraving` | every order with an "Engraving" property |
| `oak 30x40` | orders with both an oak option and a 30x40 variant |
| `refunded`, `unfulfilled`, `cancelled` | orders by status |
| `gift -cancelled` | orders mentioning a gift, except cancelled ones |
| `6A123456789` | the order with this tracking number |

## Settings

What to download and the language are set in the app (the gear, top right). Saving re-reads every order with
your choice. The rest is optional, in `.env`:

| Setting | Default | |
|---|---|---|
| `SYNC_MINUTES` | `5` | time between two automatic syncs |
| `PORT` | `8777` | the page is at `http://127.0.0.1:PORT` |
| `DATABASE` | `orders.db` | where the local copy is stored |

## Privacy and security

- Your orders stay on your computer, in `orders.db`. Nothing is sent anywhere except to Shopify's own API.
- The page only listens on `127.0.0.1`: other devices on the network can't open it. It also refuses requests made
  from other websites, so a page open in your browser can't read your orders through it.
- `.env` (your key) and `orders.db` (your customers' data) are git-ignored, so they can't end up on GitHub.
- The key only needs read scopes. Keep the computer locked: the copy holds your customers' names and addresses.

## Limits

- Read-only on purpose: fulfilling, editing or refunding stays in Shopify.
- Only a small thumbnail per product is stored, not the full-size pictures.
- Up to 100 line items and 20 metafields per order are copied. The list shows 50 orders per page.

## Development

```bash
make dev        # Python dev tools + eslint (needs Node.js)
make check      # everything below, cheapest first
make lint       # ruff (Python) and eslint (JavaScript)
make test       # unit and integration tests, no network
make mutation   # mutation testing: 100 % of the mutants of core.py must be killed
make e2e        # the real page in Chrome, through Playwright
make docker     # build the image and check it starts healthy, refuses other sites and stops cleanly
```

`core.py` holds the pure rules (reading an order, building the search index), `app.py` the database, the Shopify
client, the sync and the web server, `static/` the page. No framework, one runtime dependency (`requests`).

## License

[MIT](LICENSE). Shopify Offline is an independent project, not affiliated with or endorsed by Shopify Inc.
"Shopify" is a trademark of Shopify Inc.
