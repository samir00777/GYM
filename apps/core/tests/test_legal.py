"""B7: legal pages, and the record of who agreed to what."""

from datetime import timedelta

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core import legal
from apps.core.legal import Purpose
from apps.core.models import ConsentRecord, LegalDocument, SiteSetting
from apps.core.testing import PASSWORD, make_member, make_user

KINDS = LegalDocument.Kind.values


def page(kind):
    return reverse("core:legal", args=[kind])


def publish(kind, **fields):
    """A second version, as an admin makes it."""
    document = LegalDocument.current(kind).new_version()
    for name, value in fields.items():
        setattr(document, name, value)
    document.publish()
    return document


class LegalPageTests(TestCase):
    def test_b7_every_install_has_all_drafts_and_says_so(self):
        self.assertEqual(
            set(LegalDocument.objects.values_list("kind", flat=True)), set(KINDS)
        )
        for kind in KINDS:
            answer = self.client.get(page(kind))
            self.assertContains(answer, "A lawyer must check this before launch.")
            self.assertNotContains(answer, "{{", msg_prefix=kind)
            self.assertContains(answer, "<h1", count=1)
        self.assertEqual(self.client.get(page("nothing")).status_code, 404)
        LegalDocument.objects.update(is_checked=True)
        self.assertNotContains(self.client.get(page("terms")), "Draft.")

    def test_b7_loading_twice_changes_nothing(self):
        publish("terms", body="New text")
        self.assertEqual(legal.load_drafts(), 0)
        self.assertEqual(LegalDocument.current("terms").body, "New text")

    def test_b7_the_footer_links_to_the_pages(self):
        answer = self.client.get("/")
        for kind in ("terms", "privacy", "refunds", "shipping", "cookies"):
            self.assertContains(answer, f'href="{page(kind)}"')

    def test_b7_facts_come_from_the_settings_and_the_code(self):
        self.assertContains(self.client.get(page("terms")), "[to be added: legal name]")
        site = SiteSetting.load()
        site.legal_name, site.complaints_name = "Iron House LLP", "Meera Joshi"
        site.save()
        with self.settings(CLASS_FREE_CANCEL_HOURS=5):
            answer = self.client.get(page("terms"))
        self.assertContains(answer, "Iron House LLP")
        self.assertContains(answer, "Meera Joshi")
        self.assertContains(answer, "until 5 hours before it starts")

    def test_b7_a_text_cannot_carry_a_script(self):
        site = SiteSetting.load()
        site.legal_name = "<script>alert(1)</script>"
        site.save()
        publish(
            "terms",
            body="## Hi\n\n<script>alert(2)</script><img src=x onerror=alert(3)>\n\n"
            "[bad](javascript:alert(4)) {{ legal_name }}",
        )
        html = str(legal.document_html(LegalDocument.current("terms")))
        self.assertIn("<h2>Hi</h2>", html)
        for bad in ("<script", "<img src=x onerror", 'href="javascript'):
            self.assertNotIn(bad, html)

    def test_b7_versions_stay_readable_and_drafts_stay_hidden(self):
        LegalDocument.objects.filter(kind="terms").update(body="The first text")
        publish("terms", body="The second text")
        waiting = LegalDocument.current("terms").new_version()
        self.assertContains(self.client.get(page("terms")), "The second text")
        old = self.client.get(page("terms"), {"version": "1"})
        self.assertContains(old, "The first text")
        self.assertContains(old, "This is an older version")
        for version in (waiting.version, 99):
            answer = self.client.get(page("terms"), {"version": version})
            self.assertEqual(answer.status_code, 404)
        self.assertEqual(
            self.client.get(page("terms"), {"version": "x"}).status_code, 200
        )

    def test_b7_a_translation_is_used_when_there_is_one(self):
        LegalDocument.objects.create(
            kind="terms", language="hi", title="नियम", body="हिन्दी"
        ).publish()
        self.client.cookies["django_language"] = "hi"
        self.assertContains(self.client.get(page("terms")), "हिन्दी</p>")
        self.assertContains(self.client.get(page("privacy")), "Privacy notice")

    def test_b7_a_published_text_is_locked_in_the_admin(self):
        self.client.force_login(make_user("ADMIN", is_staff=True, is_superuser=True))
        first = LegalDocument.current("terms")
        change = reverse("admin:core_legaldocument_change", args=[first.pk])
        self.assertNotContains(self.client.get(change), "<textarea")
        changelist = reverse("admin:core_legaldocument_changelist")
        for action, chosen in (("make_new_version", first), ("publish", None)):
            chosen = chosen or LegalDocument.objects.get(kind="terms", version=2)
            data = {"action": action, "_selected_action": [chosen.pk]}
            self.assertRedirects(self.client.post(changelist, data), changelist)
        self.assertEqual(LegalDocument.current("terms").version, 2)
        record = legal.record_consent(Purpose.OFFERS_EMAIL, source="x", email="a@b.in")
        url = reverse("admin:core_consentrecord_change", args=[record.pk])
        self.assertNotContains(self.client.get(url), 'name="_save"')


class ConsentTests(TestCase):
    def test_b7_a_record_says_who_when_where_and_to_what(self):
        request = RequestFactory().post("/", REMOTE_ADDR="203.0.113.7")
        request.user = AnonymousUser()
        record = legal.record_consent(
            Purpose.PRIVACY, source="enquiry", request=request, email="Asha@Example.com"
        )
        self.assertEqual(record.email, "asha@example.com")
        self.assertEqual(record.ip_address, "203.0.113.7")
        self.assertEqual(record.document, LegalDocument.current("privacy"))
        self.assertLess(timezone.now() - record.given_at, timedelta(minutes=1))

    def test_b7_withdrawing_keeps_the_proof(self):
        user = make_user()
        legal.record_consent(Purpose.OFFERS_EMAIL, source="sign-up", user=user)
        self.assertTrue(legal.has_consent(user, Purpose.OFFERS_EMAIL))
        self.assertEqual(legal.withdraw_consent(Purpose.OFFERS_EMAIL, user=user), 1)
        self.assertFalse(legal.has_consent(user, Purpose.OFFERS_EMAIL))
        self.assertIsNotNone(ConsentRecord.objects.get().withdrawn_at)

    def test_b7_staff_withdraw_for_a_visitor_who_asks(self):
        record = legal.record_consent(
            Purpose.OFFERS_EMAIL, source="tour", email="asha@example.com"
        )
        self.client.force_login(make_user("ADMIN", is_staff=True, is_superuser=True))
        changelist = reverse("admin:core_consentrecord_changelist")
        data = {"action": "withdraw", "_selected_action": [record.pk]}
        for _ in range(2):  # The second time keeps the first date.
            self.client.post(changelist, data)
            before, record.withdrawn_at = record.withdrawn_at, None
            record.refresh_from_db()
            self.assertIn(before, (None, record.withdrawn_at))
        found = legal.open_consents(Purpose.OFFERS_EMAIL, email="ASHA@example.com")
        self.assertFalse(found.exists())

    def test_b7_a_missing_text_does_not_stop_the_login(self):
        LegalDocument.objects.all().delete()
        self.assertEqual(legal.changed_documents(make_user()), [])

    def test_b7_sign_up_needs_the_terms_and_leaves_offers_open(self):
        url = reverse("accounts:signup")
        form = self.client.get(url).content.decode()
        self.assertNotIn("checked", form.split("<main")[1].split("</main>")[0])
        data = {
            "name": "Asha Rao",
            "email": "asha@example.com",
            "phone": "9876543210",
            "date_of_birth": "1995-04-02",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        self.assertContains(self.client.post(url, data), "Please agree to the terms")
        self.assertFalse(ConsentRecord.objects.exists())
        self.client.post(url, {**data, "terms": "on"})
        given = ConsentRecord.objects.values_list("purpose", "user__email", "source")
        self.assertCountEqual(
            given,
            [
                ("TERMS", "asha@example.com", "sign-up"),
                ("PRIVACY", "asha@example.com", "sign-up"),
            ],
        )
        self.client.post(
            url, {**data, "email": "b@example.com", "terms": "on", "offers": "on"}
        )
        self.assertTrue(
            ConsentRecord.objects.filter(
                user__email="b@example.com", purpose="OFFERS_EMAIL"
            ).exists()
        )

    def test_b7_an_important_change_is_shown_at_the_next_login(self):
        user = make_member().user
        for purpose in legal.NEEDED:
            legal.record_consent(purpose, source="sign-up", user=user)

        def log_in():
            self.client.logout()
            data = {"username": user.email, "password": PASSWORD, "next": "/faq/"}
            return self.client.post(reverse("accounts:login"), data).url

        publish("terms", body="A small correction")
        self.assertEqual(log_in(), "/faq/")
        publish("terms", body="Something big", is_important=True)
        publish("terms", body="Something big, spelled right")
        update = reverse("core:legal_update")
        self.assertEqual(log_in(), f"{update}?next=%2Ffaq%2F")
        self.assertContains(self.client.get(update), "Terms of use, version 4")
        later = self.client.post(update, {"action": "later", "next": "/faq/"})
        self.assertRedirects(later, "/faq/")
        self.assertEqual(log_in(), f"{update}?next=%2Ffaq%2F")
        self.client.post(update, {"action": "agree"})
        self.assertEqual(log_in(), "/faq/")
        self.assertContains(self.client.get(update), "Nothing new")
        self.assertEqual(legal.changed_documents(make_user("TRAINER")), [])
