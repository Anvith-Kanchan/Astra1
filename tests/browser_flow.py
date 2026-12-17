"""Playwright acceptance checks. Only run against a disposable local demo database."""
from playwright.sync_api import sync_playwright, expect
from urllib.request import Request, urlopen

API = "http://127.0.0.1:8000/api/"
errors = []


def open_app(browser, port, width):
    page = browser.new_page(viewport={"width": width, "height": 860})
    page.set_default_timeout(8000)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(f"http://127.0.0.1:{port}")
    page.wait_for_selector("header nav")
    check_width(page)
    return page


def check_width(page):
    assert page.evaluate("document.body.scrollWidth <= innerWidth"), page.url


def handoff(c, o):
    c.click("#demo")
    c.click("button.wide")
    c.click("#new")
    c.fill("textarea", "Door dent after parking")
    c.click("#claim .actions button:last-child")
    c.check('[value="RC"]')
    c.click("#add")
    c.fill("[aria-label=Item]", "Door")
    c.fill("input[type=number]", "30000")
    check_width(c)
    c.click("#claim .actions button:last-child")
    c.get_by_text("File claim", exact=True).click()
    c.wait_for_selector("#reload")
    check_width(c)

    o.click("#refresh")
    o.get_by_text("CL-0117", exact=True).click()
    o.fill("#note", "Private test")
    o.click("form button")
    o.get_by_text("Internal note saved").wait_for()
    with c.expect_response("**/api/me"):
        c.click("#reload")
    for doc in c.locator("[name=doc]").all():
        doc.check()
    c.click("form button")
    c.get_by_text("Claim updated").wait_for()
    assert "Private test" not in c.inner_text("body")

    o.click("#back")
    o.get_by_text("CL-0117", exact=True).click()
    o.select_option("#action", "SETTLED")
    o.fill("#note", "Payment complete")
    o.on("dialog", lambda dialog: dialog.accept())
    o.click("form button")
    o.get_by_text("Claim updated").wait_for()
    c.click("#reload")
    c.get_by_text("Payment complete", exact=True).wait_for()
    assert "Private test" not in c.inner_text("body")
    print("Filed, added documents, settled and verified customer privacy")


def copilot(c, o):
    o.set_viewport_size({"width": 375, "height": 850})
    o.click("#back")
    o.get_by_text("CL-0116", exact=True).click()
    o.click("#investigate")
    o.get_by_text("Tool calls (4)").click()
    check_width(o)
    o.click("#discard")
    expect(o.locator("#note")).to_have_value("")
    o.click("#investigate")
    o.fill("#draft", "We are checking your theft report.")
    o.click("#use")
    expect(o.locator("#action")).to_have_value("MESSAGE")
    o.click("form button")
    o.get_by_text("Claim updated").wait_for()
    c.click("#back")
    c.locator('[data-id="CL-0116"]').click()
    c.click("#reload")
    c.get_by_text("We are checking your theft report.", exact=True).wait_for()
    expect(c.locator(".badge")).to_have_text("Senior review")
    print("Reviewed tool evidence, discarded a draft, edited another, sent only on confirmation")


def ncb(c):
    c.click("#demo")
    c.click("button.wide")
    c.click("#new")
    c.select_option("[name=kind]", "glass")
    c.fill("textarea", "Stone hit the windscreen")
    c.click("#claim .actions button:last-child")
    for doc in c.locator("[name=doc]").all():
        doc.check()
    c.click("#add")
    c.fill("[aria-label=Item]", "Glass")
    c.select_option("[aria-label=Material]", "glass")
    c.fill("input[type=number]", "2500")
    c.click("#claim .actions button:last-child")
    c.get_by_text("File claim", exact=True).click()
    c.get_by_text("Your decision", exact=True).first.wait_for()
    c.click('[value="continue"]')
    expect(c.locator(".badge")).to_have_text("In review")
    print("Confirmed no-claim bonus advisory")


if __name__ == "__main__":
    with urlopen(Request(API+"admin/reset", data=b"{}", headers={"Content-Type":"application/json"})) as r:
        assert r.status == 200
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        customer = open_app(browser, 3000, 390)
        ops = open_app(browser, 3001, 1360)
        handoff(customer, ops)
        copilot(customer, ops)
        with urlopen(Request(API+"admin/reset", data=b"{}", headers={"Content-Type":"application/json"})):
            ncb(open_app(browser, 3000, 1360))
        browser.close()
    assert not errors, errors
