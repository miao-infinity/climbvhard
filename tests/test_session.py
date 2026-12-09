import json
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
        self.page.wait_for_function(
            "document.querySelector('.session-hero img')?.naturalWidth > 0"
        )
        self.button("slab").click()
        self.button("Log a V0").click()
        expect(self.page.get_by_text("1 try", exact=True)).to_be_visible()
        expect(self.button("Send")).to_have_attribute("aria-pressed", "false")
        self.button("+ Try").click()
        self.button("Open session notes").click()
        self.page.get_by_label("Session notes").fill("Try the high left foot.")
        self.page.reload()
        expect(self.page.get_by_label("Session notes")).to_have_text("Try the high left foot.")
        self.button("‹ Back to session").click()
        expect(self.button("Send")).to_have_attribute("aria-pressed", "false")
        expect(self.page.get_by_text("2 tries", exact=True)).to_be_visible()
        expect(self.button("Open session notes")).to_contain_text("Try the high left foot.")

        self.button("Sport").click()
        self.page.get_by_label("Route grade").select_option(label=".10c")
        self.button("Add route").click()
        self.button("Send").click()
        expect(self.page.get_by_text("1 try", exact=True)).to_be_visible()
        self.button("Finish session").click()
        expect(self.button("Finish session")).to_be_disabled()
        self.page.reload()
        self.button("Journal").click()
        expect(self.page.get_by_text("Try the high left foot.", exact=True)).to_be_visible()
        self.page.locator(".sess summary").click()
        history = self.page.locator(".sessbody")
        for text in ("V0", "project · 2 tries", "slab", ".10c", "sent · 1 try"):
            expect(history.get_by_text(text, exact=True)).to_be_visible()

    def test_session_layout_and_current_climb(self):
        self.page.set_viewport_size({"width": 320, "height": 640})
        self.page.goto(self.url)
        nav = self.page.get_by_role("navigation", name="Main navigation")
        expect(nav.get_by_role("button", name="Climb")).to_have_attribute("aria-current", "page")
        self.button("Log a V1").click()
        self.button("Log a V4").click()
        expect(self.page.locator(".climb .cg")).to_have_text(["V4", "V1"])
        self.page.locator(".climb").first.get_by_role("button", name="+ Try").click()
        expect(self.page.locator(".trycount").first).to_have_text("2 tries")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 320)
        log = self.page.locator(".log-panel")
        preview = self.button("Open session notes")
        self.assertGreaterEqual(preview.bounding_box()["y"], log.bounding_box()["y"] + log.bounding_box()["height"])
        self.page.set_viewport_size({"width": 1024, "height": 768})
        self.assertGreaterEqual(preview.bounding_box()["x"], log.bounding_box()["x"] + log.bounding_box()["width"])
        preview.click()
        notes = self.page.get_by_label("Session notes")
        self.page.get_by_text("Writing prompts", exact=True).click()
        self.button("Highlight").click()
        expect(notes).to_be_focused()
        expect(notes).to_have_text("Highlight: ")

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
        expect(self.button("Open session notes")).to_contain_text("Original notes")
        self.button("Open session notes").click()
        expect(self.page.get_by_label("Session notes")).to_have_text("Original notes")

    def test_notes_only_draft_on_small_phone(self):
        self.page.set_viewport_size({"width": 320, "height": 640})
        self.page.goto(self.url)
        date = self.page.get_by_label("Session date")
        date.fill("2025-10-03")
        preview = self.button("Open session notes")
        finish = self.button("Finish session")
        expect(finish).to_be_disabled()
        preview.click()
        notes = self.page.get_by_role("textbox", name="Session notes")
        expect(notes).to_be_focused()
        expect(finish).to_have_count(0)
        expect(self.page.get_by_role("navigation")).to_have_count(0)
        text = "Earlier: practice silent feet.\nLater: drop the heel.\n" * 15
        notes.fill(text)
        expect(notes).to_be_focused()
        self.assertGreater(notes.bounding_box()["height"], 640)
        self.assertLessEqual(notes.evaluate("el => el.scrollHeight - el.clientHeight"), 1)
        self.page.reload()
        expect(notes).to_have_text(text)
        self.button("‹ Back to session").click()
        expect(date).to_have_value("2025-10-03")
        expect(preview).to_be_focused()
        self.assertLess(preview.bounding_box()["height"], 150)
        expect(preview).to_contain_text("practice silent feet.")
        expect(finish).to_have_count(1)
        expect(finish).to_be_enabled()
        self.page.go_forward()
        expect(notes).to_have_text(text)
        self.page.go_back()
        expect(preview).to_be_visible()
        self.button("Train").click()
        finish.click()
        self.button("Journal").click()
        expect(self.page.locator(".sess .snote")).to_contain_text("Later: drop the heel.")

    def test_note_climb_mentions_offline(self):
        self.page.goto(self.url)
        self.page.wait_for_function("!!navigator.serviceWorker.controller")
        self.context.set_offline(True)
        date = self.page.get_by_label("Session date")
        for day, beta in [("2025-02-01", "Heel first"), ("2025-02-03", "Pull on the pocket")]:
            date.fill(day)
            self.button("Log a V4").click()
            self.page.get_by_text("Name & beta", exact=True).click()
            self.page.get_by_label("Climb name").fill("Roof")
            self.page.get_by_label("Beta note").fill(beta)
            if day == "2025-02-01":
                self.button("Finish session").click()

        self.button("Open session notes").click()
        note = self.page.get_by_role("textbox", name="Session notes")
        note.fill("Contact coach@example.com")
        picker = self.page.get_by_role("listbox", name="Matching climbs")
        expect(picker).to_be_hidden()
        note.fill("Compare  tomorrow.")
        note.evaluate("el => getSelection().collapse(el.firstChild, 8)")
        note.press_sequentially("@Roof")
        choices = picker.get_by_role("option")
        expect(choices).to_have_count(2)
        expect(choices.first).to_contain_text("This session")
        choices.filter(has_text="pocket").click()
        expect(note).to_have_text("Compare @Roof tomorrow.")
        expect(picker).to_be_hidden()
        # A second visit with the same name is selected with the keyboard.
        note.press("End")
        note.press_sequentially(" @heel")
        expect(choices).to_have_count(1)
        note.press("Enter")
        expect(note).to_have_text("Compare @Roof tomorrow. @Roof · 2")
        note.press_sequentially("@")
        note.press("Escape")
        expect(picker).to_be_hidden()
        note.press("Backspace")

        self.page.reload()
        expect(self.page.locator(".note-page").get_by_role("button", name="@Roof · 2", exact=True)).to_have_count(1)
        note.get_by_role("button", name="@Roof · 2", exact=True).click()
        detail = self.page.get_by_role("dialog", name="Roof", exact=True)
        expect(detail.get_by_text("Heel first")).to_be_visible()
        detail.get_by_role("button", name="Close").click()
        self.button("‹ Back to session").click()
        self.button("Finish session").click()
        self.button("Journal").click()
        prose = self.page.locator(".snote").first
        prose.get_by_role("button", name="@Roof", exact=True).click()
        expect(detail.get_by_text("Pull on the pocket")).to_be_visible()
        detail.get_by_role("button", name="Close").click()
        self.button("Data").click()
        with self.page.expect_download() as download:
            self.button("Export").click()
        self.button("Reset all data").click()
        self.button("Tap again to erase everything").click()
        expect(self.page.get_by_text("All data erased.")).to_be_visible()
        self.page.locator("input[type=file]").set_input_files(download.value.path())
        expect(self.page.get_by_text("Imported 2 sessions", exact=False)).to_be_visible()
        self.button("Journal").click()
        prose.get_by_role("button", name="@Roof · 2").click()
        expect(detail.get_by_text("Heel first")).to_be_visible()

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

    def test_climb_photo_offline_recall_and_backup(self):
        self.page.goto(self.url)
        self.page.wait_for_function("!!navigator.serviceWorker.controller")
        self.context.set_offline(True)
        self.page.reload()
        date = self.page.get_by_label("Session date")
        date.fill("2025-01-10")
        self.button("Sport").click()
        self.button("Add route").click()
        self.page.get_by_text("Name & beta", exact=True).click()
        self.page.get_by_label("Beta note").fill("Look for the pocket.")
        picker = self.page.get_by_label("Climb photo", exact=True)
        picker.set_input_files({"name": "broken.jpg", "mimeType": "image/jpeg", "buffer": b"bad"})
        expect(self.page.get_by_role("status").filter(has_text="Couldn’t save")).to_be_visible()
        photo = Path(__file__).resolve().parents[1] / "alpine-ridge.jpg"
        picker.set_input_files(photo)
        expect(self.button("Replace photo")).to_be_visible()
        route = self.page.locator(".cg").inner_text()
        self.page.reload()
        date.fill("2025-01-10")
        self.page.get_by_text("Name & beta", exact=True).click()
        expect(self.button("Replace photo")).to_be_visible()
        self.button("Finish session").click()
        self.button("Journal").click()
        thumbnail = self.button(route + " climb").locator("img")
        expect(thumbnail).to_be_visible()
        expect(thumbnail).not_to_have_js_property("naturalWidth", 0)
        thumbnail.click()
        self.button("Enlarge climb photo").click()
        expect(self.page.get_by_role("dialog").get_by_role("img")).to_be_visible()
        self.button("Close").click()
        expect(self.page.get_by_text("Look for the pocket.", exact=True)).to_be_visible()

        self.button("Climb").click()
        date.fill("2025-01-11")
        recall = self.page.locator(".project-pick").filter(has_text=route + " climb")
        expect(recall.locator("img")).to_be_visible()
        recall.click()
        expect(self.page.get_by_label("Beta note")).to_have_value("Look for the pocket.")
        expect(self.button("Replace photo")).to_be_visible()
        self.page.get_by_label("Climb name").fill("Pocket wall")
        self.button("Finish session").click()

        self.button("Data").click()
        with self.page.expect_download() as download:
            self.button("Export").click()
        backup = download.value.path()
        data = json.loads(Path(backup).read_text())
        self.assertEqual(len(data["photos"]), 1)
        self.assertTrue(next(iter(data["photos"].values())).startswith("data:image/jpeg;base64,"))
        self.button("Reset all data").click()
        self.button("Tap again to erase everything").click()
        expect(self.page.get_by_text("All data erased.")).to_be_visible()
        self.page.locator("input[type=file]").set_input_files(backup)
        expect(self.page.get_by_text("Imported 2 sessions", exact=False)).to_be_visible()
        self.button("Projects").click()
        self.page.get_by_role("button", name=route + " Pocket wall").click()
        self.page.wait_for_function("document.querySelector('.beta-image')?.naturalWidth > 0")
        self.button("Remove photo").click()
        expect(self.button("Add photo")).to_be_visible()
        self.page.reload()
        self.button("Projects").click()
        self.page.get_by_role("button", name=route + " Pocket wall").click()
        expect(self.button("Add photo")).to_be_visible()

    def test_same_grade_photos_are_independent(self):
        self.page.goto(self.url)
        self.button("Log a V3").click()
        self.button("Log a V3").click()
        rows = self.page.locator(".climb")
        for row in rows.all():
            row.get_by_text("Name & beta", exact=True).click()
            row.get_by_label("Climb name").fill("Overhang")
        photo = Path(__file__).resolve().parents[1] / "alpine-ridge.jpg"
        rows.first.get_by_label("Climb photo").set_input_files(photo)
        expect(rows.first.get_by_role("button", name="Replace photo")).to_be_visible()
        expect(rows.last.get_by_role("button", name="Add photo")).to_be_visible()
        self.button("Finish session").click()
        self.button("Projects").click()
        projects = self.page.locator(".project-pick").filter(has_text="Overhang")
        expect(projects).to_have_count(2)
        expect(projects.locator("img")).to_have_count(1)
        self.button("Journal").click()
        journal_links = self.page.locator(".journal-links").get_by_role("button", name="Overhang", exact=True)
        expect(journal_links).to_have_count(2)
        expect(journal_links.locator("img")).to_have_count(1)
        journal_links.locator("img").click()
        expect(self.button("Replace photo")).to_be_visible()

    def test_project_notebook_and_session_pin(self):
        self.page.goto(self.url)
        self.page.evaluate("""() => {
            function visit(date, boulders, routes) {
                return {id:date,date,boulders,routes,exercises:[],endurance:[],notes:''};
            }
            function climb(id, grade, name, beta, attempts, sent) {
                return {id,grade,name,beta,attempts,sent,tags:[]};
            }
            const first = climb('a',5,'Blue arete','Try the left foot',3,false);
            const second = {...first,id:'b',projectId:'a',beta:'Foot held',attempts:2,sent:true};
            const route = climb('r',0,'Corner','Bridge higher',1,false);
            localStorage.setItem('crux:sessions',JSON.stringify([
                visit('2025-01-10',[first],[route]),visit('2025-01-12',[second],[])
            ]));
        }""")
        self.page.reload()
        self.button("Projects").click()
        self.page.get_by_role("button", name="V5 Blue arete").click()
        expect(self.page.locator(".project-visit time").first).to_have_attribute("datetime", "2025-01-12")
        expect(self.page.locator(".visit-result")).to_have_text(["2 tries · Sent", "3 tries · Project"])
        expect(self.page.locator(".project-visit .project-note")).to_have_text(["Foot held", "Try the left foot"])
        self.page.get_by_label("Next time").fill("Turn the hip")
        self.button("Pin to session").click()
        self.button("Data").click()
        with self.page.expect_download() as download:
            self.button("Export").click()
        self.page.evaluate("localStorage.clear()")
        self.page.reload()
        self.button("Data").click()
        self.page.locator("input[type=file]").set_input_files(download.value.path())
        expect(self.page.get_by_text("Imported 2 sessions", exact=False)).to_be_visible()
        self.page.reload()
        pinned = self.page.locator(".pinned-project")
        expect(pinned).to_contain_text("Turn the hip")
        expect(self.button("Finish session")).to_be_disabled()
        pinned.get_by_role("button", name="V5 · Blue arete").click()
        expect(self.page.get_by_label("Next time")).to_have_value("Turn the hip")
        self.button("Projects").click()
        self.page.get_by_role("button", name=".10a Corner").click()
        self.button("Pin to session").click()
        self.button("Climb").click()
        expect(pinned).to_contain_text("Corner")
        expect(pinned).not_to_contain_text("Blue arete")
        self.button("Log a try").click()
        expect(self.page.locator(".trycount")).to_have_text("1 try")
        self.button("Log a try").click()
        expect(self.page.locator(".trycount")).to_have_text("2 tries")
        self.button("Finish session").click()
        pinned.get_by_role("button", name=".10a · Corner").click()
        expect(self.page.locator(".visit-result")).to_have_text(["2 tries · Project", "1 try · Project"])
        self.button("Unpin project").click()
        self.button("Climb").click()
        expect(pinned).to_have_count(0)

    def test_mixed_gym_board_training_week(self):
        self.page.clock.set_fixed_time("2026-12-13T19:00:00Z")
        self.page.set_viewport_size({"width": 320, "height": 640})
        self.page.goto(self.url)
        date = self.page.get_by_label("Session date")
        date.fill("2026-12-07")
        for grade in (6, 7):
            self.button(f"Log a V{grade}").click()
            self.button("Send").click()
        self.button("Finish session").click()

        date.fill("2026-12-09")
        self.button("Train").click()
        self.page.get_by_role("button", name="Wed · Weekly plan").click()
        self.page.get_by_label("Wed plan").fill("Movement — board footwork")
        self.page.get_by_role("button", name="Wed · Weekly plan").click()
        expect(self.button("Movement")).to_have_attribute("aria-pressed", "true")
        self.button("Precision").click()
        expect(self.page.locator(".exname")).to_have_value("Precision")
        self.button("Climb").click()
        self.button("Log a V8").click()
        self.button("+ Try").click()
        self.page.get_by_text("Name & beta", exact=True).click()
        self.page.get_by_label("Climb name").fill("Green seam")
        self.page.get_by_label("Board & angle").fill("Kilter · 40°")
        self.page.get_by_label("Beta note").fill("Right heel held for two moves.")
        self.button("Finish session").click()

        date.fill("2026-12-12")
        self.page.get_by_role("button", name="V8 Green seam Kilter · 40°").click()
        expect(self.page.locator(".last-climb")).to_contain_text("Right heel held")
        self.page.get_by_text("Green seam", exact=True).click()
        expect(self.page.get_by_label("Board & angle")).to_have_value("Kilter · 40°")
        self.button("Finish session").click()
        self.button("Train").click()
        self.button("V8 · Weekly review").click()
        focus = self.page.get_by_role("region", name="Target grade this week")
        expect(focus.locator(".stat .n")).to_have_text(["3", "2", "0"])
        expect(focus).to_contain_text("Kilter · 40°")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 320)
        target = self.page.get_by_label("Target boulder grade")
        target.select_option("7")
        expect(focus.locator(".stat .n")).to_have_text(["1", "1", "1"])
        self.page.reload()
        self.button("Train").click()
        self.button("V7 · Weekly review").click()
        expect(target).to_have_value("7")
        target.select_option("8")
        focus.get_by_role("button", name="Green seam").click()
        expect(self.page.locator(".project-visit .board-context")).to_have_text(["Kilter · 40°"] * 2)

    def test_journal_links_and_calendar_weeks(self):
        self.page.clock.set_fixed_time("2026-12-08T12:00:00Z")
        self.page.goto(self.url)
        self.page.evaluate("""() => {
            function session(date, notes, boulders, routes) {
                return {id:date, date, notes, boulders, routes, exercises:[], endurance:[]};
            }
            const climb = {id:'slab', name:'Corner slab', grade:5, attempts:3,
                           beta:'Press into the left foot', tags:[], sent:false};
            const route = {...climb,id:'route',grade:0,sent:true};
            localStorage.setItem('crux:sessions',JSON.stringify([
                session('2026-12-06','Sunday slab',[climb],[]),
                session('2026-12-07','Monday route',[],[route])
            ]));
        }""")
        self.page.reload()
        self.button("Journal").click()
        expect(self.page.locator(".sess .snote")).to_have_text(["Monday route", "Sunday slab"])
        expect(self.page.locator(".chart")).to_have_count(0)
        self.page.locator(".sess").first.get_by_role("button", name="Corner slab").click()
        expect(self.page.get_by_text("Sport · .10a", exact=True)).to_be_visible()
        self.button("Journal").click()
        self.page.locator(".sess").last.get_by_role("button", name="Corner slab").click()
        expect(self.page.get_by_text("Boulder · V5", exact=True)).to_be_visible()
        self.button("Journal").click()
        self.button("Weekly review").click()
        expect(self.button("Next week")).to_be_disabled()
        expect(self.page.locator(".volcol").first.locator(".voln")).to_have_text("1")
        expect(self.page.locator(".volcol").last.locator(".voln")).to_have_count(0)
        self.button("Previous week").click()
        expect(self.page.locator(".volcol").first.locator(".voln")).to_have_count(0)
        expect(self.page.locator(".volcol").last.locator(".voln")).to_have_text("1")
        expect(self.page.locator(".pyg").first).to_have_text("V5")
        self.button("Previous week").click()
        expect(self.page.get_by_text("No finished sessions this week.")).to_be_visible()
        self.button("Journal").click()
        expect(self.page.locator(".sess .snote")).to_have_text(["Monday route", "Sunday slab"])
