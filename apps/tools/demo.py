"""Demo data: two saved calculator results for the demo member."""

from .models import SavedCalculation
from .services import CALCULATORS, save_calculation


def load(ctx):
    member = ctx.members[0]
    user = member.user
    if SavedCalculation.objects.filter(user=user).exists():
        return
    if member.height_cm and member.weight_kg:
        save_calculation(
            user,
            CALCULATORS["bmi"],
            {"height_cm": member.height_cm, "weight_kg": member.weight_kg},
        )
    save_calculation(user, CALCULATORS["one-rep-max"], {"weight_kg": 60, "reps": 8})
