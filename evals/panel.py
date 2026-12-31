"""Use the review panel in a headless browser, as the user whose tokens are given.

Run by e2e.py with a Python that has Playwright.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time

from playwright.sync_api import Page, expect, sync_playwright

# Markup that must show up as text, never as elements
HOSTILE = '<img src=x onerror="window.pwned=1"> the hose is in the shed'


def main() -> int:
    """Add, edit and delete through the panel, then take screenshots."""
    url = os.environ["HA_URL"]
    shots = Path(sys.argv[1])
    shots.mkdir(parents=True, exist_ok=True)
    tokens = {
        "access_token": os.environ["HA_ACCESS_TOKEN"],
        "refresh_token": os.environ["HA_REFRESH_TOKEN"],
        "token_type": "Bearer",
        "expires_in": 1800,
        "expires": int((time.time() + 1800) * 1000),
        "hassUrl": url,
        "clientId": f"{url}/",
    }
    errors: list[str] = []
    with sync_playwright() as play:
        browser = play.chromium.launch()
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            storage_state={
                "origins": [
                    {
                        "origin": url,
                        "localStorage": [
                            {"name": "hassTokens", "value": json.dumps(tokens)}
                        ],
                    }
                ]
            },
        )
        page = context.new_page()
        page.set_default_timeout(60_000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda message: (
                errors.append(message.text)
                if message.type == "error" and "memory" in message.text
                else None
            ),
        )
        page.goto(f"{url}/memory-tree")
        try:
            drive(page, shots)
        except Exception:
            page.screenshot(path=str(shots / "panel-failure.png"))
            for error in errors:
                print(f"  page error: {error}")
            raise
        browser.close()
    for error in errors:
        print(f"  page error: {error}")
    return 1 if errors else 0


def drive(page: Page, shots: Path) -> None:
    """Go through every action of the panel."""
    panel = page.locator("memory-tree-panel")
    nav = panel.locator("nav")

    nav.get_by_role("button", name="Home", exact=True).click()
    panel.get_by_role("button", name="New topic").click()
    panel.get_by_label("Name").fill("garden")
    panel.get_by_label("Description").fill("Plants and tools")
    panel.get_by_role("button", name="Save").click()
    nav.get_by_role("button", name="garden").click()

    panel.get_by_role("button", name="Add a memory").click()
    panel.get_by_label("Text").fill(HOSTILE)
    panel.get_by_role("button", name="Save").click()
    expect(panel.get_by_text(HOSTILE)).to_be_visible()
    assert page.evaluate("window.pwned") is None, "memory text ran as HTML"

    panel.get_by_role("button", name="Add a memory").click()
    panel.get_by_label("Text").fill("PIN 123456")
    panel.get_by_role("button", name="Save").click()
    expect(panel.get_by_role("alert")).to_contain_text("not stored")
    panel.get_by_role("button", name="Cancel").click()

    row = panel.locator(".memory", has_text="hose")
    row.get_by_role("button", name="Edit").click()
    panel.get_by_label("Text").fill("The hose is in the garage")
    panel.get_by_label("Who else can hear it").select_option("everyone")
    panel.get_by_role("button", name="Save").click()
    expect(panel.get_by_text("The hose is in the garage")).to_be_visible()
    expect(panel.get_by_text("Anyone can hear it")).to_be_visible()
    page.screenshot(path=str(shots / "panel.png"))

    page.set_viewport_size({"width": 390, "height": 844})
    page.screenshot(path=str(shots / "panel-narrow.png"))
    page.set_viewport_size({"width": 1280, "height": 800})

    with page.expect_download() as download:
        panel.get_by_role("button", name="Export").click()
    exported = json.loads(Path(download.value.path()).read_text())
    assert "The hose is in the garage" in json.dumps(exported)

    row = panel.locator(".memory", has_text="hose")
    row.get_by_role("button", name="Delete").click()
    row.get_by_role("button", name="Confirm delete").click()
    expect(panel.get_by_text("No memories here.")).to_be_visible()


if __name__ == "__main__":
    sys.exit(main())
