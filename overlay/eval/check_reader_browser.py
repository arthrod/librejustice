"""Exercise the Plan 2 seeded reader with Chromium and Playwright (R1–R5)."""
import argparse
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright


CDC = "lei-n-8-078-de-11-09-1990"
STATE = "lei-n-6-374"


def check(base, browser):
    page = browser.new_page()
    def read(path):
        response = page.goto(base.rstrip("/") + path, wait_until="networkidle")
        assert response and response.status == 200, path
        return page.locator("body").inner_text()

    query = urlencode({"query": "arrependimento", "as_of": "2020-01-01", "code": CDC})
    response = page.request.get(base + "/internal/search-textes?" + query)
    assert response.ok
    hits = [h for h in response.json()["hits"] if h["code"] == CDC]
    assert any(h["numKey"] == "jl-original-49" and h["status"] == "unknown" for h in hits)
    assert all(h["numKey"] != "49" for h in hits)
    cdc = read(f"/norm/br/{CDC}/49")
    assert "1991-03-11" in cdc
    original = read(f"/norm/br/{CDC}/jl-original-49")
    assert "1990-09-12" in original and "não foi verificada" in original
    lgpd = read("/norm/br/lei-n-13-709/52/2021-07-31")
    assert "ainda não estava em vigor" in lgpd.lower()
    assert "NOT_YET_IN_FORCE" not in lgpd
    revoked = read("/norm/br/decreto-lei-n-12-491-a/1")
    assert "revogado" in revoked.lower() and "em vigor" not in revoked.lower().splitlines()
    ocr = read("/norm/br/decreto-n-279-de-20-de-dezembro-de-1941/1")
    assert "texto obtido por reconhecimento óptico (ocr)" in ocr.lower()
    for body in (cdc, read(f"/norm/br/{STATE}/1"), read(f"/norm/br/{CDC}")):
        assert "Não é parecer jurídico" in body
        assert "Defensoria Pública" in body
        assert "tradução não oficial" not in body.lower()
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        with playwright.chromium.launch(channel=args.channel) as browser:
            check(args.url.rstrip("/"), browser)
