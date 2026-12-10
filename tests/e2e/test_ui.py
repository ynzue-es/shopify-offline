"""The real page in a real browser: what the user SEES, not what the server returns.

Runs the installed Google Chrome through Playwright (no browser download).
Without Chrome: `.venv/bin/playwright install chromium` and set E2E_BROWSER=chromium.
"""

import os
import threading

import pytest
import requests

import app
from tests.fixtures import line, order
from tests.test_app import FakeShopify

pytestmark = pytest.mark.e2e
playwright = pytest.importorskip("playwright.sync_api")

# A 1x1 red PNG: the thumbnail the page must show from the local copy.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de"
    "0000000c4944415408d763f8cfc000000301010018dd8db00000000049454e44ae426082"
)
PACK = {"id": "g1", "title": "Service pack", "customAttributes": [{"key": "Colour", "value": "Matte black"}]}


class Site(str):
    """The page's URL, carrying the store so a test can check what was saved."""


@pytest.fixture
def site():
    store = app.Store(":memory:")
    store.save(
        [
            order(
                [line("Bell", "Silver", image="https://cdn/bell.png")],
                id="o1",
                name="#1001",
                updatedAt="2026-12-01T10:00:00Z",
            ),
            order(
                [line("Service pack", "Full", group=PACK), line("Chain oil", group=PACK)],
                id="o2",
                name="#1582",
                updatedAt="2026-12-02T10:00:00Z",
                note="<img src=x onerror=window.pwned=1>",
                metafields={"nodes": [{"namespace": "custom", "key": "manual", "value": "See https://example.com/m"}]},
            ),
            order(
                [line("Helmet")],
                id="o3",
                name="#1600",
                updatedAt="2026-12-03T10:00:00Z",
                customer={"firstName": "Ana", "lastName": "Lopez"},
                shippingAddress={"city": "Porto"},
            ),
        ]
    )
    store.save_image("https://cdn/bell.png", "image/png", PNG)
    sync = app.Sync(store, FakeShopify(error=requests.ConnectionError("no network")))
    srv = app.server(store, sync, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = Site(f"http://127.0.0.1:{srv.server_port}")
    url.store = store
    yield url
    srv.shutdown()
    srv.server_close()
    store.db.close()


@pytest.fixture
def page():
    with playwright.sync_playwright() as p:
        name = os.environ.get("E2E_BROWSER", "chrome")
        browser = p.chromium.launch(channel=None if name == "chromium" else name)
        yield browser.new_page(locale="en-US")
        browser.close()


def test_search_and_read_an_order(site, page):
    expect = playwright.expect
    page.goto(site)
    expect(page.locator("#count")).to_have_text("3 orders")
    expect(page.locator("#rows tr").first).to_contain_text("#1600")  # most recent first

    page.fill("#q", "porto")
    expect(page.locator("#count")).to_have_text("1 order")
    expect(page.locator("#detail h2")).to_have_text("#1600")  # single result opens by itself

    page.fill("#q", "zoe -1001")
    expect(page.locator("#count")).to_have_text("1 order")

    page.fill("#q", "1582")
    detail = page.locator("#detail")
    expect(detail.locator("h2")).to_have_text("#1582")
    item = detail.locator(".item").first
    expect(item).to_contain_text("Service pack")
    expect(item).to_contain_text("+ Chain oil")  # bundle component on the same card
    expect(item.locator(".prop")).to_have_text("Colour Matte black")
    expect(detail.locator("a[href='https://example.com/m']")).to_be_visible()  # links in metafields
    expect(detail).to_contain_text("<img src=x onerror=window.pwned=1>")  # shown as text…
    assert page.evaluate("window.pwned") is None  # …never run


def test_click_an_order(site, page):
    page.goto(site)
    page.locator("#rows tr", has_text="#1001").click()
    playwright.expect(page.locator("#detail h2")).to_have_text("#1001")
    playwright.expect(page.locator("#rows tr.selected")).to_contain_text("#1001")
    img = page.locator("#detail .item img.thumb")
    playwright.expect(img).to_be_visible()
    assert img.evaluate("i => i.complete && i.naturalWidth") == 1  # served offline, from the database


def test_sync_without_network_says_offline(site, page):
    expect = playwright.expect
    page.goto(site)
    expect(page.locator("#status-text")).to_have_text("Synced never · 3 orders")
    page.click("#sync")
    expect(page.locator("#status")).to_have_class("offline")
    expect(page.locator("#status-text")).to_have_text("Offline · copy from never · 3 orders")
    expect(page.locator("#count")).to_have_text("3 orders")  # the copy is still there


def test_settings_language_and_fields(site, page):
    expect = playwright.expect
    page.goto(site)
    expect(page.locator("#count")).to_have_text("3 orders")
    page.click("#open-settings")
    dialog = page.locator("#settings")
    expect(dialog).to_be_visible()
    expect(dialog.locator("input[name=field]")).to_have_count(8)
    expect(dialog.locator("textarea[name=aliases]")).to_be_visible()
    page.select_option("select[name=lang]", "fr")
    dialog.locator("input[value=images]").uncheck()
    dialog.locator("input[value=metafields]").uncheck()
    dialog.locator("button[type=submit]").click()
    expect(dialog).to_be_hidden()
    expect(page.locator("#count")).to_have_text("3 commandes")
    expect(page.locator("#sync")).to_have_text("Synchroniser")
    assert "images" not in site.store.settings()["fields"]
    assert "metafields" not in site.store.settings()["fields"]
    assert site.store.settings()["lang"] == "fr"
    page.reload()  # the choice is remembered
    expect(page.locator("#count")).to_have_text("3 commandes")
    page.click("#open-settings")
    expect(dialog.locator("input[value=images]")).not_to_be_checked()
    expect(dialog.locator("input[value=customer]")).to_be_checked()


def test_french_browser_gets_french(site):
    with playwright.sync_playwright() as p:
        name = os.environ.get("E2E_BROWSER", "chrome")
        browser = p.chromium.launch(channel=None if name == "chromium" else name)
        page = browser.new_page(locale="fr-FR")
        page.goto(site)
        playwright.expect(page.locator("#count")).to_have_text("3 commandes")
        playwright.expect(page.locator("#status-text")).to_have_text("À jour jamais · 3 commandes")
        browser.close()


def test_pagination(site, page):
    expect = playwright.expect
    site.store.save(
        [order([line("Tube")], id=f"p{n}", name=f"#{n}", updatedAt="2026-12-04T10:00:00Z") for n in range(2000, 2060)]
    )
    page.goto(site)
    expect(page.locator("#count")).to_have_text("63 orders")
    expect(page.locator("#pager-text")).to_have_text("1–50 of 63")  # noqa: RUF001 - the en dash the page shows
    expect(page.locator("#prev")).to_be_disabled()
    expect(page.locator("#rows tr")).to_have_count(50)
    page.click("#next")
    expect(page.locator("#pager-text")).to_have_text("51–63 of 63")  # noqa: RUF001 - the en dash the page shows
    expect(page.locator("#rows tr")).to_have_count(13)
    expect(page.locator("#rows tr").last).to_contain_text("#1001")
    expect(page.locator("#next")).to_be_disabled()
    page.fill("#q", "porto")  # a new search starts again at page 1
    expect(page.locator("#count")).to_have_text("1 order")
    expect(page.locator("#pager")).to_be_hidden()


def test_filters(site, page):
    expect = playwright.expect
    site.store.save(
        [
            order([line("Poster", "30x40", attrs=[("Couleur", "Noir")])], id="f1", name="#3001"),
            order([line("Poster", "30x40", attrs=[("Colour", "Black")])], id="f2", name="#3002"),
            order([line("Poster", "40x50", attrs=[("Couleur", "Noir"), ("Wrap", "Wrapped")])], id="f3", name="#3003"),
        ]
    )
    site.store.save_settings(
        list(app.core.FIELDS), "", "Couleur: Colour\nNoir: Black\nSize: Option 1\n🎁 Gift: Wrapped"
    )
    page.goto(site)
    expect(page.locator("#count")).to_have_text("6 orders")
    expect(page.locator("#rows tr", has_text="#3002").locator(".b-mark")).to_have_count(0)
    size = page.locator("#filters details", has_text="Size")
    size.locator("summary").click()
    size.get_by_label("30x40").check()
    expect(page.locator("#count")).to_have_text("2 orders")
    expect(page.locator("#filters details.on summary")).to_have_text("Size: 30x40")
    size.get_by_label("40x50").check()  # same filter: either size
    expect(page.locator("#count")).to_have_text("3 orders")
    colour = page.locator("#filters details", has_text="Couleur")
    colour.locator("summary").click()
    expect(size).not_to_have_attribute("open", "")  # one menu open at a time
    colour.get_by_label("Noir").check()  # another filter: both at once, Black grouped under Noir
    expect(page.locator("#count")).to_have_text("3 orders")
    page.fill("#q", "3003")
    expect(page.locator("#count")).to_have_text("1 order")
    expect(page.locator("#rows .b-mark")).to_have_text("🎁 Gift")  # read at a glance on the row
    expect(page.locator("#detail .b-mark")).to_have_text("🎁 Gift")
    page.fill("#q", "")
    page.click("#clear")
    expect(page.locator("#count")).to_have_text("6 orders")
    expect(page.locator("#filters details.on")).to_have_count(0)


def test_highlight_not_repeated_as_add_on(site, page):
    expect = playwright.expect
    nfc = {"id": "g9", "title": "Poster", "customAttributes": [{"key": "NFC", "value": "Add chip"}]}
    site.store.save([order([line("Poster", group=nfc), line("NFC chip", group=nfc)], id="n1", name="#4001")])
    site.store.save_settings(list(app.core.FIELDS), "", "📲 NFC chip: Add chip")
    page.goto(site)
    row = page.locator("#rows tr", has_text="#4001")
    expect(row.locator(".b-mark")).to_have_text("📲 NFC chip")
    expect(row.locator(".b-blue")).to_have_count(0)  # the add-on line says the same thing


def test_strict_filters(site, page):
    expect = playwright.expect
    site.store.save(
        [
            order([line("Poster", "30x40", attrs=[("Colour", "Black")])], id="s1", name="#5001"),
            order(
                [
                    line("Poster", "30x40", attrs=[("Colour", "Black")]),
                    line("Poster", "50x70", attrs=[("Colour", "White")]),
                ],
                id="s2",
                name="#5002",
            ),
        ]
    )
    page.goto(site)
    size = page.locator("#filters details", has_text="Option 1")
    size.locator("summary").click()
    size.get_by_label("30x40").check()
    expect(page.locator("#count")).to_have_text("2 orders")  # at least one 30x40
    expect(page.locator("#strict")).not_to_be_checked()
    page.locator("#strict").check()
    expect(page.locator("#count")).to_have_text("1 order")  # nothing but 30x40
    expect(page.locator("#rows tr")).to_contain_text("#5001")
    page.click("#clear")
    expect(page.locator("#count")).to_have_text("5 orders")
    expect(page.locator("#strict")).to_have_count(0)  # only offered with a filter chosen


def test_filter_none(site, page):
    expect = playwright.expect
    site.store.save([order([line("Poster", attrs=[("NFC", "Add chip")])], id=f"w{n}", name=f"#600{n}") for n in (1, 2)])
    page.goto(site)
    nfc = page.locator("#filters details", has_text="NFC")
    nfc.locator("summary").click()
    nfc.get_by_label("None").check()  # every order of the fixture, not the two with the chip
    expect(page.locator("#count")).to_have_text("3 orders")
    expect(page.locator("#filters details.on summary")).to_have_text("NFC: None")
    expect(page.locator("#rows")).not_to_contain_text("#600")


def test_mark_done_and_printed_day(site, page):
    expect = playwright.expect
    page.goto(site)
    row = page.locator("#rows tr", has_text="#1600")
    row.locator(".done").check()
    expect(row).to_have_class("done")
    expect(page.locator("#detail .empty")).to_be_visible()  # ticking does not open the order
    expect(row.locator(".na")).to_have_text("N/A")  # not printed yet
    row.locator(".na").click()
    row.locator(".printed").fill("2026-12-10")
    expect(page.locator("#filters details", has_text="Printed on")).to_be_visible()
    printed = page.locator("#filters details", has_text="Printed on")
    printed.locator("summary").click()
    printed.get_by_label("Dec 10, 2026").check()
    expect(page.locator("#count")).to_have_text("1 order")
    expect(page.locator("#rows tr")).to_have_count(1)
    assert site.store.marks() == {"o3": (1, "2026-12-10")}
    page.reload()  # kept by the app, not by the page
    expect(page.locator("#rows tr", has_text="#1600").locator(".done")).to_be_checked()
    expect(page.locator("#rows tr", has_text="#1600").locator(".printed")).to_have_value("2026-12-10")
    done = page.locator("#filters details", has_text="Done")
    done.locator("summary").click()
    done.get_by_label("None").check()
    expect(page.locator("#count")).to_have_text("2 orders")
