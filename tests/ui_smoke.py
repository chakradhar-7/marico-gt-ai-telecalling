"""Browser smoke test of the web console with a scripted (fake) model.

    python tests/ui_smoke.py [screenshot_dir]

Starts the real FastAPI app in-process with the Claude client replaced by a
scripted fake, drives a full call in headless Chromium (Playwright), fails on
any JavaScript error, and saves screenshots of every tab. No API credentials
needed. Requires: pip install playwright && python -m playwright install chromium
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

tmp = Path(tempfile.mkdtemp(prefix="gt-ui-"))
os.environ["MARICO_DB_PATH"] = str(tmp / "ops.sqlite3")
os.environ["MARICO_OUTPUTS_DIR"] = str(tmp / "out")
os.environ["AGENT_PROVIDER"] = "anthropic"  # the scripted fake below stands in for the model
os.environ["SPEECH_PROVIDER"] = "browser"   # no real speech service in this test

import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

import app.agent.session as session_mod  # noqa: E402
from test_session_harness import FakeLLM, item, msg  # noqa: E402

SCRIPT = [
    msg("नमस्ते जी! मैं आशा, Marico की AI सेल्स असिस्टेंट बोल रही हूँ। क्या मेरी बात Anand Stores से हो रही है? क्या अभी बात करने का सही समय है?"),
    msg(("confirm_identity", {"status": "confirmed", "speaker_note": "owner"})),
    msg("धन्यवाद जी। पिछली बार आपने Parachute 500 ml के 2 पीस और 200 ml के 3 पीस लिए थे। इस बार कितने भेज दूँ?"),
    msg(item("P001", 15), item("P002", 10)),
    msg("जी, Parachute 500 ml 15 पीस और 200 ml 10 पीस नोट कर लिया। एक सुझाव: Saffola Gold आपके यहाँ अभी नहीं है, पास की कई दुकानें रखती हैं। कुछ पैक भेज दूँ?"),
    msg(("set_order_item", {"sku_id": "P006", "quantity_units": 10, "unit_basis": "converted_from_litres",
                            "quantity_as_spoken": "10 litre", "source": "agent_cross_sell",
                            "large_quantity_reconfirmed": False})),
    msg(("get_order_summary", {})),
    msg("तो ऑर्डर है: Parachute 500 ml 15 पीस, Parachute 200 ml 10 पीस और Saffola Gold एक लीटर के 10 पैक, कुल ₹5,160। कन्फर्म कर दूँ?"),
    msg(("place_order", {"retailer_confirmation_words": "हाँ, कन्फर्म कर दीजिए"})),
    msg(("end_call", {"outcome": "order_placed", "summary": "Parachute 500 ml x15, 200 ml x10, Saffola Gold 1 L x10 (cross-sell)."})),
    msg("धन्यवाद जी! आपका ₹5,160 का ऑर्डर डिस्ट्रीब्यूटर को भेज दिया है। नमस्ते!"),
    # then a text chat with the same retailer
    msg("नमस्ते जी! मैं आशा, Marico की AI सेल्स असिस्टेंट। क्या यह Anand Stores है? क्या अभी चैट करने का सही समय है?"),
    msg(("confirm_identity", {"status": "confirmed", "speaker_note": "owner"})),
    msg("धन्यवाद जी। आज कुछ और चाहिए?"),
]


class _FakeClient:
    def __init__(self, *a, **k):
        self.beta = type("B", (), {"messages": FAKE})()


FAKE = FakeLLM(SCRIPT)
session_mod.anthropic.Anthropic = _FakeClient  # every CallSession now talks to the fake

from app.server import app  # noqa: E402


def serve(port: int) -> uvicorn.Server:
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            return server
        time.sleep(0.1)
    raise RuntimeError("server did not start")


def main() -> int:
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else tmp / "screens"
    shots.mkdir(parents=True, exist_ok=True)
    port = 8799
    server = serve(port)
    errors: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 950})
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        page.goto(f"http://127.0.0.1:{port}/")
        page.wait_for_selector(".retailer-item")

        # A do-not-call retailer cannot be dialled.
        page.click('.retailer-item[data-id="R001"]')
        page.wait_for_function("document.querySelector('#btn-call').textContent.includes('Blocked')")
        assert page.is_disabled("#btn-call")

        # Full call with R039.
        page.click('.retailer-item[data-id="R039"]')
        page.wait_for_function("document.querySelector('#call-title').textContent === 'Anand Stores'")
        assert page.locator("#tabs button").count() == 3  # console, call plan, back office
        page.click("#btn-settings")  # voice settings sit behind the gear button
        page.uncheck("#opt-tts")
        page.click("#btn-settings")
        assert page.is_hidden("#voice-panel")
        page.click("#btn-call")
        page.wait_for_selector(".msg.agent")
        for said in ["हाँ जी, बोलिए", "500 ml के 15 और 200 ml के 10 भेज दो", "हाँ, 10 लीटर भेज दो",
                     "हाँ, कन्फर्म कर दीजिए"]:
            n = page.locator(".msg.agent").count()
            page.fill("#say-input", said)
            page.click("#btn-send")
            page.wait_for_function(f"document.querySelectorAll('.msg.agent').length > {n}")
            if said.startswith("500 ml"):  # mid-call: cart, suggested replies, released briefing
                assert page.locator("#quick-replies .qr").count() > 0
                page.wait_for_timeout(300)
                page.screenshot(path=str(shots / "0_mid_call.png"), full_page=False)
        page.wait_for_function("document.querySelector('#call-status').textContent.includes('ended')")
        page.wait_for_selector("#ws-order .record-card.order")  # the Order tab shows the placed order
        body = page.inner_text("#ws-order")
        assert "SUBMITTED_TO_DISTRIBUTOR" in body and "5160" in body.replace(",", ""), body[:400]
        assert "Saffola Gold" in page.inner_text("#ws-cart")
        assert page.locator(".end-card").count() == 1
        assert page.locator(".actions-inline .act").count() > 0, "tool actions not shown in the transcript"
        assert page.locator("#ws-stepper .step.done").count() == 4
        page.click('#ws-tabs [data-ws="actions"]')
        assert page.locator("#ws-events .tl").count() > 0
        page.click('#ws-tabs [data-ws="briefing"]')
        assert "Saffola" in page.inner_text("#ws-briefing")  # released after the identity check
        page.click('#ws-tabs [data-ws="order"]')
        page.wait_for_timeout(400)
        page.screenshot(path=str(shots / "1_call_console.png"), full_page=False)

        for tab, name in [("plan", "2_call_plan"), ("backoffice", "3_back_office")]:
            page.click(f'#tabs button[data-tab="{tab}"]')
            page.wait_for_timeout(600)
            page.screenshot(path=str(shots / f"{name}.png"), full_page=False)
            if tab == "backoffice":  # the call log opens the call's transcript
                page.click("#bo tr.clickable")
                page.wait_for_selector("#modal:not(.hidden) .msg.agent")
                page.wait_for_timeout(300)
                page.screenshot(path=str(shots / "3b_call_transcript.png"), full_page=False)
                page.keyboard.press("Escape")
                assert page.locator("#modal.hidden").count() == 1
        assert "ORD-20261120-R039-001" in page.evaluate("fetch('/api/backoffice').then(r=>r.text())")

        # Text chat: Asha writes first, no "Hello?", no mic and no voice; the call log marks it as a chat.
        page.click('#tabs button[data-tab="console"]')
        page.click("#btn-chat")
        page.wait_for_function("document.querySelector('#call-status').textContent.includes('In chat')")
        assert page.locator("#transcript .msg.retailer").count() == 0 and page.locator("#transcript .msg.agent").count() == 1
        assert page.is_hidden("#btn-mic") and "End chat" in page.inner_text("#btn-hangup")
        assert page.locator("#transcript .msg.agent .replay").count() == 0
        page.fill("#say-input", "Haan ji, main hi owner hoon")
        page.click("#btn-send")
        page.wait_for_function("document.querySelectorAll('#transcript .msg.agent').length > 1")
        page.wait_for_timeout(300)
        page.screenshot(path=str(shots / "4_text_chat.png"), full_page=False)
        page.click("#btn-hangup")
        page.wait_for_function("document.querySelector('#call-status').textContent.includes('Chat ended')")
        assert "Chat ended early" in page.inner_text(".end-card")
        assert "Chat again" in page.inner_text("#btn-chat")
        channels = page.evaluate("fetch('/api/backoffice').then(r=>r.json()).then(d=>d.calls.map(c=>c.channel))")
        assert sorted(channels) == ["text", "voice"], channels

        # Dark mode: the header button switches the theme, every tab renders, and the choice survives a reload.
        theme = "document.documentElement.getAttribute('data-theme')"
        assert page.evaluate(theme) == "light"
        page.click('#tabs button[data-tab="console"]')
        page.click("#theme-toggle")
        assert page.evaluate(theme) == "dark"
        page.wait_for_timeout(400)
        page.screenshot(path=str(shots / "dark_1_call_console.png"), full_page=False)
        for tab in ("plan", "backoffice"):
            page.click(f'#tabs button[data-tab="{tab}"]')
            page.wait_for_timeout(600)
            page.screenshot(path=str(shots / f"dark_{tab}.png"), full_page=False)
        page.reload()
        page.wait_for_selector(".retailer-item")
        assert page.evaluate(theme) == "dark", "theme choice not kept after reload"
        page.click("#theme-toggle")
        assert page.evaluate(theme) == "light"
        browser.close()
    server.should_exit = True
    if errors:
        print("JavaScript errors:\n" + "\n".join(errors))
        return 1
    print(f"UI smoke test passed. Screenshots: {shots}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
