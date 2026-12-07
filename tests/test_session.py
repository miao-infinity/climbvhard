from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from playwright.sync_api import expect, sync_playwright


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class SessionLogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Serve the same project subpath used on GitHub Pages.
        root = TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        (Path(root.name) / "climbvhard").symlink_to(Path(__file__).resolve().parents[1])
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(QuietHandler, directory=root.name)
        )
        cls.addClassCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/climbvhard/"

        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.context = self.browser.new_context(viewport={"width": 375, "height": 812})
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def button(self, label):
        return self.page.get_by_role("button", name=label, exact=True)

    def test_log_and_save_offline(self):
        self.page.goto(self.url)
        self.page.wait_for_function("!!navigator.serviceWorker.controller")
        self.context.set_offline(True)
        self.page.reload()
        self.button("slab").click()
        self.button("Log a V0").click()
        self.button("One more attempt").click()
        self.button("Sent").click()
        self.page.get_by_label("Session notes").fill("Try the high left foot.")
        self.page.reload()
        expect(self.button("Project")).to_be_visible()
        expect(self.page.get_by_label("Session notes")).to_have_value("Try the high left foot.")

        self.button("Sport").click()
        self.page.get_by_label("Route grade").select_option(label=".10c")
        self.button("Add route").click()
        self.button("Save session").click()
        self.page.reload()
        self.button("Analysis").click()
        self.page.get_by_role("button", name="1 boulder · 1 route · notes", exact=False).click()
        history = self.page.locator(".sessbody")
        for text in ("V0", "project · 2 tries", "slab", ".10c", "sent · 1 try", "Try the high left foot."):
            expect(history.get_by_text(text, exact=True)).to_be_visible()

    def test_legacy_warmup_and_discard(self):
        self.page.goto(self.url)
        date = self.page.get_by_label("Session date").input_value()
        self.page.evaluate("""date => {
            localStorage.removeItem('crux:schema');
            localStorage.setItem('crux:sessions', JSON.stringify([
                {date, sends: {1: 1, 12: 1}, notes: 'Original notes'}
            ]));
        }""", date)
        self.page.reload()
        expect(self.page.locator(".climb .cg")).to_have_text(["V1", "V12"])
        self.button("Log a V2").click()
        self.button("Discard").click()
        self.page.reload()
        expect(self.page.locator(".climb .cg")).to_have_text(["V1", "V12"])
        expect(self.page.get_by_label("Session notes")).to_have_value("Original notes")
