import os
from unittest import skipUnless

from django.contrib.auth.models import Permission
from django.contrib.staticfiles.testing import StaticLiveServerTestCase

from .models import Kudos, User


@skipUnless(os.getenv("BROWSER_TESTS"), "Opt in with BROWSER_TESTS=1")
class BrowserTest(StaticLiveServerTestCase):
    def test_lifecycle(self):
        from playwright.sync_api import sync_playwright

        for name in ("Maya", "Sam", "Jo"):
            user = User.objects.create_user(
                name, password="fictional", first_name=name, team="Design"
            )
        user.user_permissions.add(Permission.objects.get(codename="moderate"))
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.set_default_timeout(4000)

            def login(name):
                page.goto(self.live_server_url + "/login")
                page.fill("#id_username", name)
                page.fill("#id_password", "fictional")
                page.press("#id_password", "Enter")
                page.wait_for_selector("#compose")

            login("Maya")
            page.fill("#search", "Sam")
            page.wait_for_selector(
                '#recipient option:has-text("Sam")', state="attached"
            )
            page.press("#recipient", "End")
            msg = "<script>alert(1)</script> Thanks!"
            page.fill("#message", msg)

            def lose_response(route):
                route.fetch()
                route.abort()

            page.route("**/api/kudos", lose_response, times=1)
            page.click("#submit")
            page.wait_for_selector('#notice:has-text("Retry")')
            page.click("#submit")
            page.wait_for_selector("article")
            page.click("text=Sign out")
            page.set_viewport_size({"width": 320, "height": 700})
            login("Sam")
            self.assertEqual(page.inner_text("article p"), msg)
            self.assertEqual(page.locator("article script, #mode").count(), 0)
            self.assertTrue(
                page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
            page.click("text=Sign out")
            login("Jo")
            page.on("dialog", lambda dialog: dialog.accept())
            for mode, button in [
                ("visible", "Hide"),
                ("hidden", "Restore"),
                ("visible", "Delete permanently"),
            ]:
                page.select_option("#mode", mode)
                page.click("summary")
                page.fill("details input", "Review")
                page.get_by_role("button", name=button).click()
                page.wait_for_selector('#feedNote:has-text("No kudos")')
            page.select_option("#mode", "")
            page.click("#refresh")
            page.wait_for_selector('#feedNote:has-text("No kudos")')
            browser.close()
        self.assertEqual(Kudos.objects.count(), 1)
