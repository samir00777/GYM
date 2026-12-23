"""Shared checks: private files, dates, phones, uploads, error pages, record names."""

import tempfile
from datetime import date

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import EmailVerificationToken
from apps.administration.models import ReportExport
from apps.attendance.models import AccessPIN
from apps.billing.models import MembershipTransfer
from apps.blog.models import NewsletterSubscriber, Tag
from apps.core.forms import ListField
from apps.core.models import ContactMessage
from apps.core.testing import (
    give_membership,
    make_branch,
    make_member,
    make_trainer,
    make_user,
)
from apps.core.utils import (
    clean_indian_phone,
    day_from_param,
    validate_document,
    validate_image,
)
from apps.core.views import custom_500
from apps.members.models import MemberNote
from apps.store.models import Cart, CartItem, Product
from apps.trainers.models import TrainerReview
from apps.training.models import Message


class CheckTests(SimpleTestCase):
    def test_days_in_web_addresses(self):
        self.assertEqual(day_from_param("2026-12-31"), date(2026, 12, 31))
        for wrong in (None, "", "soon", "2026-13-45", "0001-01-01", "9999-12-31"):
            self.assertIsNone(day_from_param(wrong), wrong)

    def test_phone_numbers(self):
        for text in ("9876543210", "+91 98765 43210", "098765 43210"):
            self.assertEqual(clean_indian_phone(text), "9876543210")
        for text in ("", "12345", "1234567890"):
            self.assertRaises(ValidationError, clean_indian_phone, text)

    @override_settings(MAX_IMAGE_MB=0, MAX_DOCUMENT_MB=0)
    def test_big_uploads(self):
        upload = SimpleUploadedFile("a.pdf", b"%PDF-1.7")
        for check in (validate_image, validate_document):
            with self.assertRaisesMessage(ValidationError, "or smaller"):
                check(upload)

    def test_error_page_needs_no_database(self):
        answer = custom_500(RequestFactory().get("/"))
        self.assertEqual(answer.status_code, 500)
        self.assertIn(b"<html", answer.content)


class PageTests(TestCase):
    def test_franchise_question_is_started_for_the_visitor(self):
        page = self.client.get(reverse("core:contact"), {"topic": "franchise"})
        self.assertContains(page, "opening a franchise in")

    def test_dates_no_calendar_has(self):
        for name in ("classes:schedule", "tours:list", "programs:wod"):
            for day in ("0001-01-01", "9999-12-31", "x"):
                data = {"week": day, "date": day}
                answer = self.client.get(reverse(name), data)
                self.assertEqual(answer.status_code, 200, (name, day))
        self.client.force_login(make_member().user)
        for name in ("nutrition:diary", "progress:recap", "workouts:history"):
            for day in ("0001-01", "9999-12", "x"):
                data = {"date": f"{day}-01", "month": day}
                answer = self.client.get(reverse(name), data)
                self.assertEqual(answer.status_code, 200, (name, day))

    def test_list_field_refuses_an_id_no_table_can_hold(self):
        field = ListField(Tag.objects.all())
        with self.assertRaisesMessage(ValidationError, "is not a valid value"):
            field.clean(["9" * 40])
        tag = Tag.objects.create(name="Food", slug="food")
        self.assertEqual(list(field.clean([str(tag.pk)])), [tag])

    def test_records_name_themselves(self):
        """The demo gym has none of these, so the big test there misses them."""
        member, trainer = make_member(), make_trainer()
        product = Product(name="Shaker")
        cart = Cart(user=member.user)
        transfer = MembershipTransfer(
            subscription=give_membership(member), to_email="a@example.com"
        )
        for record in (
            ContactMessage(name="Asha", email="a@example.com"),
            EmailVerificationToken(user=member.user),
            MemberNote(member=member, author=trainer.user, note="Bad knee"),
            TrainerReview(trainer=trainer, member=member, rating=4),
            transfer,
            AccessPIN(member=member),
            cart,
            CartItem(cart=cart, product=product, quantity=2),
            NewsletterSubscriber(email="a@example.com"),
        ):
            record.created_at = timezone.now()
            name = str(record)
            with self.subTest(record=type(record).__name__):
                self.assertTrue(name)
                self.assertNotIn("object (", name)


class PrivateFileTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        settings = override_settings(PRIVATE_MEDIA_ROOT=folder.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def check(self, file, allowed, refused):
        url = reverse("core:private_media", args=[file.name])
        for users, code in ((allowed, 200), (refused, 404)):
            for user in users:
                self.client.force_login(user)
                answer = self.client.get(url)
                self.assertEqual(answer.status_code, code, user.role)
                if code == 200:
                    self.assertEqual(b"".join(answer.streaming_content), b"%PDF")
                    self.assertIn("no-store", answer["Cache-Control"])

    def test_certificates(self):
        branch = make_branch()
        trainer = make_trainer(branch)
        paper = trainer.certifications.create(
            title="CPR", issuer="Red Cross", year=2024
        )
        paper.document.save("cpr.pdf", ContentFile(b"%PDF"))
        near = make_user("BRANCH_MANAGER", home_branch=branch)
        far = make_user("BRANCH_MANAGER", home_branch=make_branch())
        self.check(
            paper.document,
            [make_user("ADMIN"), near, trainer.user],
            [far, make_user("BRANCH_MANAGER"), make_trainer().user, make_member().user],
        )

    def test_message_attachments(self):
        sender, reader = make_member().user, make_trainer().user
        message = Message(sender=sender, recipient=reader, text="My plan")
        message.attachment.save("plan.pdf", ContentFile(b"%PDF"))
        self.check(
            message.attachment,
            [sender, reader],
            [make_member().user, make_user("ADMIN")],
        )

    def test_reports_and_a_file_that_is_gone(self):
        manager = make_user("BRANCH_MANAGER")
        report = ReportExport(requested_by=manager, report_type="revenue")
        report.file.save("revenue.pdf", ContentFile(b"%PDF"))
        self.check(report.file, [manager], [make_user("ADMIN"), make_member().user])
        report.file.storage.delete(report.file.name)
        self.client.force_login(manager)
        url = reverse("core:private_media", args=[report.file.name])
        self.assertEqual(self.client.get(url).status_code, 404)
