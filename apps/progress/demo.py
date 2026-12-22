"""Demo data: measurements, habits, photos and the strength guides."""

from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from random import Random

from django.core.files.base import ContentFile
from django.utils import timezone

from .models import BodyMeasurement, HabitLog, ProgressPhoto
from .services import add_default_habits, load_strength_standards, save_measurement


def _drawing(width: int) -> ContentFile:
    """A plain drawn figure, clearly a sample and not a photo of a person."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (640, 800), "#1C2430")
    draw = ImageDraw.Draw(image)
    draw.ellipse((270, 90, 370, 210), fill="#9AA7B4")
    draw.rounded_rectangle((320 - width, 225, 320 + width, 480), 60, fill="#9AA7B4")
    draw.rounded_rectangle((320 - width + 15, 440, 312, 740), 35, fill="#9AA7B4")
    draw.rounded_rectangle((328, 440, 320 + width - 15, 740), 35, fill="#9AA7B4")
    draw.text((24, 24), "Sample drawing", fill="#F2F5F7", font_size=32)
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return ContentFile(buffer.getvalue(), "sample.png")


def _add_measurements(member, rng, days, start, change):
    today = timezone.localdate()
    steps = days // 4
    for number in range(steps + 1):
        day = today - timedelta(days=(steps - number) * 4)
        share = number / steps
        noise = rng.uniform(-0.4, 0.4)
        values = {"weight_kg": Decimal(f"{start + change * share + noise:.1f}")}
        if number % 4 == 0:
            waist = float(start) * 1.12 + change * share * 0.9
            values["waist_cm"] = Decimal(f"{waist:.1f}")
            values["body_fat_percent"] = Decimal(f"{22 + change * share * 0.5:.1f}")
            values["chest_cm"] = Decimal(f"{float(start) * 1.27:.1f}")
            values["hips_cm"] = Decimal(f"{float(start) * 1.24:.1f}")
            values["arm_cm"] = Decimal(f"{33 + share:.1f}")
            values["thigh_cm"] = Decimal(f"{56 + share:.1f}")
        save_measurement(member, day, values)


def _add_habits(member, rng):
    today = timezone.localdate()
    add_default_habits(member)
    for habit in member.habits.all():
        HabitLog.objects.bulk_create(
            HabitLog(
                habit=habit,
                date=today - timedelta(days=offset),
                value=(habit.target * Decimal(rng.randint(60, 125)) / 100).quantize(
                    Decimal("1") if habit.target > 10 else Decimal("0.1")
                ),
            )
            for offset in range(1, 29)
        )


def load(ctx):
    rng = Random(7)
    load_strength_standards()
    for number, member in enumerate(ctx.members[:4]):
        if not BodyMeasurement.objects.filter(member=member).exists():
            # The story ends at the weight in the member's profile.
            change = -3.6 if number == 0 else rng.uniform(-2.5, 1.5)
            start = float(member.weight_kg or 74) - change
            _add_measurements(member, rng, 96 if number == 0 else 40, start, change)
        if not member.habits.exists():
            _add_habits(member, rng)
    member, today = ctx.members[0], timezone.localdate()
    if not member.progress_photos.exists():
        for days, width in ((90, 118), (45, 108), (2, 98)):
            ProgressPhoto.objects.create(
                member=member,
                date=today - timedelta(days=days),
                image=_drawing(width),
            )
