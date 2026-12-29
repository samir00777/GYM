from .legal import load_drafts
from .models import FAQ, Amenity, Branch, CareerOpening, SiteSetting, Testimonial

DAILY = {str(day): ["05:00", "23:00"] for day in range(7)}
BRANCHES = [
    (
        "indiranagar",
        "Indiranagar",
        "Bengaluru",
        "Indiranagar",
        "100 Feet Road, Indiranagar, Bengaluru 560038",
        True,
        180,
        "12.971900",
        "77.641200",
        [
            "Strength floor",
            "Cardio deck",
            "Boxing rig",
            "Yoga studio",
            "Sauna",
            "Steam room",
            "Massage chair",
            "Café",
            "Lockers and showers",
        ],
    ),
    (
        "andheri-west",
        "Andheri West",
        "Mumbai",
        "Andheri West",
        "Veera Desai Road, Andheri West, Mumbai 400053",
        True,
        220,
        "19.136400",
        "72.829600",
        [
            "Strength floor",
            "Cycling studio",
            "Ice bath",
            "Sauna",
            "Café",
            "Lockers and showers",
        ],
    ),
    (
        "connaught-place",
        "Connaught Place",
        "Delhi",
        "Connaught Place",
        "G Block, Connaught Place, New Delhi 110001",
        False,
        150,
        "28.631500",
        "77.216700",
        ["Strength floor", "Cardio deck", "Yoga studio", "Steam room", "Physio room"],
    ),
    (
        "hitech-city",
        "HiTech City",
        "Hyderabad",
        "Madhapur",
        "Hitech City Road, Madhapur, Hyderabad 500081",
        True,
        200,
        "17.447400",
        "78.376200",
        [
            "Strength floor",
            "Cross-training rig",
            "Dance studio",
            "Sauna",
            "Massage chair",
        ],
    ),
    (
        "koramangala",
        "Koramangala",
        "Bengaluru",
        "Koramangala",
        "80 Feet Road, Koramangala, Bengaluru 560095",
        False,
        140,
        "12.935200",
        "77.624500",
        ["Strength floor", "Yoga studio", "Cycling studio", "Steam room", "Café"],
    ),
    (
        "powai",
        "Powai",
        "Mumbai",
        "Powai",
        "Hiranandani Gardens, Powai, Mumbai 400076",
        False,
        130,
        "19.117600",
        "72.906000",
        ["Strength floor", "Cardio deck", "Yoga studio", "Physio room"],
    ),
]
# What the example gym says about its rooms. The real gym writes its own in the admin.
FACILITIES = {
    "Strength floor": "Free weights, racks and machines for lifting, from your first session to heavy days.",
    "Cardio deck": "Treadmills and other cardio machines for warm-ups, walks and longer runs.",
    "Cross-training rig": "Open floor with a rig for pull-ups, carries and circuit training.",
    "Boxing rig": "Punching bags and space to move, for boxing classes and bag work.",
    "Cycling studio": "A room of indoor bikes for group rides.",
    "Dance studio": "An open studio floor for dance fitness classes.",
    "Yoga studio": "A quiet room for yoga, mobility and stretching.",
    "Sauna": "Dry heat after training. Members book a time online.",
    "Steam room": "Warm, moist heat to relax in after a session.",
    "Ice bath": "Cold water after hard training. Members book a time online.",
    "Massage chair": "Sit down and let tired muscles rest.",
    "Physio room": "A private room for physio appointments.",
    "Lockers and showers": "Lock your things away while you train and shower before you leave.",
    "Café": "Shakes, coffee and snacks before or after training.",
}
FAQS = [
    (
        "Membership",
        "Can I freeze my membership?",
        "Yes. Open Membership in your account and choose the start date and number of days. Your plan shows how many freeze days you have, and the end date moves back by the same number.",
    ),
    (
        "Membership",
        "How do I cancel?",
        "Open Membership in your account and choose Cancel. It takes one form and no phone call.",
    ),
    (
        "Membership",
        "Can I use more than one branch?",
        "That depends on the plan: home branch only, every branch in your city, or all branches. The plans page shows this for each one.",
    ),
    (
        "Payments",
        "Which payment methods do you take?",
        "UPI, cards, net banking and EMI online, and cash at the front desk. You get a GST invoice for every payment.",
    ),
    (
        "Classes",
        "What happens if I cancel a class late?",
        "Cancelling is free until 2 hours before the class. After that you lose the credit you used, or it counts as a strike.",
    ),
    (
        "Classes",
        "Do you have women-only classes?",
        "Yes. They are marked in the timetable, and you can filter for them.",
    ),
    (
        "Health",
        "I have an injury. Can I still train?",
        "Record it on the body map in Health checks. Generated programs then avoid the exercises that load that area. Ask your doctor before you start if the pain is strong or new.",
    ),
    (
        "Health",
        "Who can see my progress photos?",
        "Only you and the trainer assigned to you. Front desk staff, managers and admins cannot open them.",
    ),
]


def load(ctx):
    site = SiteSetting.load()
    if not site.email:
        site.phone, site.whatsapp, site.email = (
            "+91 98765 43210",
            "919876543210",
            "hello@example.com",
        )
        site.save()
    load_drafts()
    ctx.branches = []
    for (
        slug,
        name,
        city,
        area,
        address,
        always,
        capacity,
        lat,
        lng,
        amenities,
    ) in BRANCHES:
        branch, created = Branch.objects.get_or_create(
            slug=slug,
            defaults={
                "name": name,
                "city": city,
                "area": area,
                "address": address,
                "phone": "+91 98765 43210",
                "is_24x7": always,
                "opening_hours": {} if always else DAILY,
                "capacity": capacity,
                "latitude": lat,
                "longitude": lng,
            },
        )
        if created:
            branch.amenities.set(
                [
                    Amenity.objects.get_or_create(
                        name=item,
                        defaults={
                            "description": FACILITIES[item],
                            "is_published": True,
                        },
                    )[0]
                    for item in amenities
                ]
            )
        ctx.branches.append(branch)
    for order, (category, question, answer) in enumerate(FAQS):
        FAQ.objects.get_or_create(
            question=question,
            defaults={"category": category, "answer": answer, "order": order},
        )
    CareerOpening.objects.get_or_create(
        title="Strength coach",
        defaults={
            "branch": ctx.branches[0],
            "description": "Coach members on the strength floor and run two group classes a day. You need a recognised coaching certificate and two years of experience.",
        },
    )
    Testimonial.objects.get_or_create(
        name="Sample story",
        defaults={
            "story": "This is sample text. Replace it in the admin with a real member's story, their two photos and their permission.",
            "is_published": True,
        },
    )
