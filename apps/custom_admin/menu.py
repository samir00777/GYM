"""The menu on the left. A table that nobody placed here appears under "More"."""

from dataclasses import dataclass

from django.urls import reverse


@dataclass(frozen=True)
class Page:
    """An address with a name. Staff pages of the website open in their own frame."""

    label: str
    view: str

    @property
    def on_website(self) -> bool:
        return not self.view.startswith("admin:")


# (name, icon, entries). "app.Model" is one table, "app.*" all other tables of that app.
MENU = (
    (
        "Sales",
        "account_balance_wallet",
        (
            Page("Sales report", "admin:sales"),
            "billing.Payment",
            "billing.Invoice",
            "store.Order",
            "training.PTPurchase",
            "store.GiftCard",
            "billing.Coupon",
            "billing.Refund",
            "billing.CreditNote",
            Page("Sell a membership", "billing:plans"),
            Page("Sell at the counter", "store:pos"),
            Page("Hand out orders", "store:orders"),
            Page("Decide on refunds", "billing:refunds"),
            Page("Payments to check", "billing:payment_checks"),
        ),
    ),
    (
        "Memberships",
        "card_membership",
        (
            "billing.MembershipPlan",
            "billing.Subscription",
            "billing.ClassPack",
            "billing.CreditWallet",
            "billing.MembershipTransfer",
            "billing.Referral",
            "billing.TaxChange",
        ),
    ),
    (
        "Members",
        "group",
        (
            "members.MemberProfile",
            "attendance.CheckIn",
            "members.*",
            "tools.*",
            Page("Members at the desk", "members:list"),
            Page("Check in by hand", "attendance:manual"),
        ),
    ),
    (
        "Leads and tours",
        "directions_run",
        (
            "enquiries.*",
            "tours.*",
            Page("Lead board", "enquiries:pipeline"),
            Page("Plan tours", "tours:manage"),
        ),
    ),
    (
        "Trainers",
        "sports",
        ("trainers.TrainerProfile", "trainers.*", "training.*"),
    ),
    ("Classes", "event", ("classes.*", Page("Timetable", "classes:schedule"))),
    ("Workouts", "fitness_center", ("exercises.*", "programs.*", "workouts.*")),
    ("Health", "monitor_heart", ("assessments.*", "progress.*")),
    ("Nutrition", "restaurant", ("nutrition.*",)),
    ("Shop", "storefront", ("store.Product", "store.ProductCategory", "store.*")),
    ("Community", "groups", ("community.*",)),
    (
        "Website",
        "article",
        (
            "core.Branch",
            "blog.Article",
            "core.FAQ",
            "core.Testimonial",
            "core.Amenity",
            "core.CareerOpening",
            "core.LegalDocument",
            "blog.*",
        ),
    ),
    (
        "Messages",
        "mail",
        (
            "core.ContactMessage",
            "administration.Announcement",
            "notifications.*",
            Page("Answer messages", "core:contact_inbox"),
            Page("Send an announcement", "administration:announcement_create"),
            Page("Emails and texts sent", "notifications:deliveries"),
        ),
    ),
    (
        "Team",
        "badge",
        (
            "accounts.User",
            "administration.StaffShift",
            "administration.EquipmentAsset",
            "administration.MaintenanceTicket",
            "attendance.*",
            Page("Invite a colleague", "accounts:staff"),
            Page("Roster", "administration:roster"),
            Page("Equipment and repairs", "administration:equipment"),
            Page("Check-in tablets", "attendance:kiosk_devices"),
        ),
    ),
    (
        "Reports",
        "assignment",
        (
            Page("Attendance report", "admin:report_attendance"),
            Page("Retention report", "admin:report_retention"),
            Page("Payroll report", "admin:report_payroll"),
            "administration.AuditLog",
            "accounts.LoginActivity",
            "google_login.GoogleAccount",
            "administration.*",
        ),
    ),
    (
        "Settings",
        "settings",
        (
            "core.SiteSetting",
            "core.TaxRegistration",
            "core.*",
            "accounts.*",
            "auth.*",
            "billing.*",
            "razorpay_demo.*",
            "custom_admin.*",
        ),
    ),
)


def build_menu(app_list: list[dict], path: str, badges: dict[str, int]) -> list[dict]:
    """Groups for the template. app_list only holds what this person may see."""
    tables = {}
    for app in app_list:
        for model in app["models"]:
            if model["admin_url"]:
                tables[model["model"]._meta.label] = model
    named = {
        entry for _, _, entries in MENU for entry in entries if entry in tables
    }  # A table with a place of its own is not repeated by "app.*".
    groups = []
    for name, icon, entries in MENU:
        items = []
        for entry in entries:
            if isinstance(entry, Page):
                items.append(_page(entry, path))
            elif entry.endswith(".*"):
                labels = [
                    label
                    for label in tables
                    if label.startswith(entry[:-1]) and label not in named
                ]
                items += [_table(tables.pop(label), path) for label in labels]
            elif entry in tables:
                items.append(_table(tables.pop(entry), path))
        groups.append(_group(name, icon, items, badges))
    if tables:
        items = [_table(model, path) for model in tables.values()]
        groups.append(_group("More", "more_vert", items, badges))
    return [group for group in groups if group["items"]]


def _page(page: Page, path: str) -> dict:
    url = reverse(page.view)
    return {
        "name": page.label,
        "url": url,
        "active": path.startswith(url) and not page.on_website,
        "on_website": page.on_website,
    }


def _table(model: dict, path: str) -> dict:
    name = str(model["name"])
    return {
        "name": name[:1].upper() + name[1:],
        "url": model["admin_url"],
        "active": path.startswith(model["admin_url"]),
        "on_website": False,
        "label": model["model"]._meta.label,
        "add_url": model["add_url"],
    }


def _group(name: str, icon: str, items: list[dict], badges: dict[str, int]) -> dict:
    return {
        "name": name,
        "icon": icon,
        "items": items,
        "active": any(item["active"] for item in items),
        "badge": badges.get(name, 0),
    }
