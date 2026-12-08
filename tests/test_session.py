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

    def test_log_and_finish_offline(self):
        self.page.goto(self.url)
        self.page.wait_for_function("!!navigator.serviceWorker.controller")
        self.context.set_offline(True)
        self.page.reload()
        self.button("slab").click()
        self.button("Log a V0").click()
        expect(self.page.get_by_text("1 try", exact=True)).to_be_visible()
        expect(self.button("Send")).to_have_attribute("aria-pressed", "false")
        self.button("+ Try").click()
        self.page.get_by_label("Session notes").fill("Try the high left foot.")
        self.page.reload()
        expect(self.button("Send")).to_have_attribute("aria-pressed", "false")
        expect(self.page.get_by_text("2 tries", exact=True)).to_be_visible()
        expect(self.page.get_by_label("Session notes")).to_have_value("Try the high left foot.")

        self.button("Sport").click()
        self.page.get_by_label("Route grade").select_option(label=".10c")
        self.button("Add route").click()
        self.button("Send").click()
        expect(self.page.get_by_text("1 try", exact=True)).to_be_visible()
        self.button("Finish session").click()
        expect(self.button("Finish session")).to_be_disabled()
        self.page.reload()
        self.button("Analysis").click()
        self.page.get_by_role("button", name="1 boulder · 1 route · notes", exact=False).click()
        history = self.page.locator(".sessbody")
        for text in ("V0", "project · 2 tries", "slab", ".10c", "sent · 1 try", "Try the high left foot."):
            expect(history.get_by_text(text, exact=True)).to_be_visible()

    def test_edit_legacy_session(self):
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
        expect(self.button("Sent")).to_have_count(2)
        self.button("Remove V2").click()
        expect(self.button("Finish session")).to_be_disabled()
        self.page.reload()
        expect(self.page.locator(".climb .cg")).to_have_text(["V1", "V12"])
        expect(self.page.get_by_label("Session notes")).to_have_value("Original notes")

    def test_notes_only_draft_on_small_phone(self):
        self.page.set_viewport_size({"width": 320, "height": 640})
        self.page.goto(self.url)
        notes = self.page.get_by_label("Session notes")
        finish = self.button("Finish session")
        expect(finish).to_be_disabled()
        notes.fill("Practice silent feet.")
        expect(notes).to_be_focused()
        expect(finish).to_have_count(1)
        expect(finish).to_be_enabled()
        expect(finish).to_have_css("position", "static")
        box = notes.bounding_box()
        self.assertGreaterEqual(finish.bounding_box()["y"], box["y"] + box["height"])
        self.button("Train").click()
        self.page.reload()
        expect(notes).to_have_value("Practice silent feet.")
        self.button("Train").click()
        finish.click()
        self.button("Analysis").click()
        self.page.get_by_role("button", name="notes", exact=False).click()
        expect(self.page.get_by_text("Practice silent feet.", exact=True)).to_be_visible()

    def test_project_recall_across_sessions(self):
        self.page.goto(self.url)
        date = self.page.get_by_label("Session date")
        date.fill("2025-01-10")
        self.button("Log a V5").click()
        self.page.get_by_text("Name & beta", exact=True).click()
        self.page.get_by_label("Climb name").fill("Blue arete")
        self.page.get_by_label("Beta note").fill("High left foot")
        self.button("+ Try").click()
        self.button("Finish session").click()

        date.fill("2025-01-09")
        expect(self.page.get_by_role("heading", name="Recent projects")).to_have_count(0)
        date.fill("2025-01-12")
        self.button("Sport").click()
        expect(self.page.get_by_role("heading", name="Recent projects")).to_have_count(0)
        self.button("Boulder").click()
        self.page.get_by_role("button", name="V5 Blue arete").click()
        expect(self.page.locator(".trycount")).to_have_text("1 try")
        expect(self.page.locator(".last-climb")).to_contain_text("2 tries · project")
        expect(self.page.locator(".last-climb")).to_contain_text("High left foot")
        expect(self.button("Send")).to_have_attribute("aria-pressed", "false")
        self.page.get_by_text("Blue arete", exact=True).click()
        self.page.get_by_label("Beta note").fill("Match before reaching")
        self.button("Send").click()
        self.page.reload()
        date.fill("2025-01-12")
        expect(self.button("Sent")).to_be_visible()
        expect(self.page.get_by_role("button", name="V5 Blue arete")).to_have_count(0)
        self.button("Finish session").click()

        date.fill("2025-01-13")
        self.page.get_by_role("button", name="V5 Blue arete").click()
        expect(self.page.locator(".last-climb")).to_contain_text("1 try · sent")
        expect(self.page.locator(".last-climb")).to_contain_text("Match before reaching")
        date.fill("2025-01-10")
        self.page.get_by_text("Blue arete", exact=True).click()
        expect(self.page.get_by_label("Beta note")).to_have_value("High left foot")
        expect(self.page.locator(".trycount")).to_have_text("2 tries")
