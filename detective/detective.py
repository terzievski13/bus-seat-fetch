"""
One-time "detective" script.
Opens union-ivkoni.com in an invisible browser, finds the city IDs for
Габрово and София, opens the Габрово -> София results for the target date,
and records every background request the page makes (that is how we find
the hidden API). Everything is saved into the detective/output folder.
"""
import json, re, pathlib
from playwright.sync_api import sync_playwright

DATE = "06-12-2026"
BASE = "https://union-ivkoni.com"
OUT = pathlib.Path(__file__).parent / "output"
OUT.mkdir(exist_ok=True)

log = []  # every network request we see

def on_response(resp):
    req = resp.request
    entry = {
        "url": req.url,
        "method": req.method,
        "type": req.resource_type,
        "status": resp.status,
        "post_data": req.post_data,
        "content_type": resp.headers.get("content-type", ""),
    }
    # Keep the body of data responses (xhr/fetch/document), not images/css
    if req.resource_type in ("xhr", "fetch", "document"):
        try:
            entry["body"] = resp.text()[:20000]
        except Exception as e:
            entry["body"] = f"<could not read: {e}>"
    log.append(entry)

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(locale="bg-BG")
    page.on("response", on_response)

    # 1) Home page: read the city dropdowns to get IDs
    page.goto(f"{BASE}/bg", wait_until="networkidle", timeout=60000)
    (OUT / "home.html").write_text(page.content(), encoding="utf-8")
    options = page.eval_on_selector_all(
        "option", "els => els.map(e => ({value: e.value, text: e.textContent.trim(), parent: e.parentElement.name || e.parentElement.id}))"
    )
    (OUT / "city_options.json").write_text(json.dumps(options, ensure_ascii=False, indent=1), encoding="utf-8")

    def find_id(name):
        for o in options:
            if name in o["text"] and o["value"].strip().isdigit():
                return o["value"].strip()
        return None

    gabrovo, sofia = find_id("Габрово"), find_id("София")
    summary = {"gabrovo_id": gabrovo, "sofia_id": sofia}

    # 2) Results page for Габрово -> София (fall back to Sofia=161 seen on the site)
    if gabrovo:
        url = f"{BASE}/bg/routes/search/{gabrovo}/{sofia or 161}/{DATE}"
        summary["results_url"] = url
        page.goto(url, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(5000)  # give JavaScript time to fill in the list
        text = page.inner_text("body")
        (OUT / "results_text.txt").write_text(text, encoding="utf-8")
        (OUT / "results.html").write_text(page.content(), encoding="utf-8")
        summary["seat_mentions"] = re.findall(r"[^\n]*свободни места[^\n]*", text)

    browser.close()

(OUT / "network_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
(OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=1))
