from datetime import time

from django.utils.text import slugify

from .models import Certification, Specialization, TrainerAvailability

PROFILES = [
    (
        "MASTER",
        11,
        1200,
        "English, Hindi",
        ["Strength", "Powerlifting"],
        "Coaches barbell strength with clear targets for every set, so you know how hard each one should feel.",
    ),
    (
        "SENIOR",
        8,
        900,
        "English, Hindi, Malayalam",
        ["Yoga", "Mobility", "Rehab"],
        "Teaches breath-led yoga and helps members get back to training after an injury.",
    ),
    (
        "SENIOR",
        7,
        1000,
        "English, Hindi, Marathi",
        ["HIIT", "Boxing"],
        "A former boxer who runs early morning conditioning and boxing classes.",
    ),
    (
        "COACH",
        5,
        750,
        "English, Hindi",
        ["Fat loss", "Nutrition"],
        "Builds simple eating habits around home-cooked vegetarian and Jain food.",
    ),
    (
        "SENIOR",
        9,
        1100,
        "English, Telugu, Hindi",
        ["Cross-training", "Olympic lifting"],
        "Writes the workout of the day and teaches the snatch and the clean and jerk.",
    ),
    (
        "COACH",
        4,
        650,
        "English, Telugu",
        ["Dance fitness", "HIIT"],
        "Leads dance cardio for people who would rather not run.",
    ),
]


def load(ctx):
    ctx.trainers = []
    for user, profile in zip(ctx.trainer_users, PROFILES, strict=True):
        trainer = user.trainer_profile
        if not trainer.bio:
            level, years, rate, languages, skills, bio = profile
            trainer.level, trainer.years_experience, trainer.hourly_rate = (
                level,
                years,
                rate,
            )
            trainer.languages, trainer.bio = languages, bio
            trainer.branch, trainer.gender = user.home_branch, user.gender
            trainer.save()
            for skill in skills:
                trainer.specializations.add(
                    Specialization.objects.get_or_create(
                        name=skill, defaults={"slug": slugify(skill)}
                    )[0]
                )
            Certification.objects.create(
                trainer=trainer,
                title="Personal trainer certificate",
                issuer="Sample",
                year=2020,
            )
            for weekday in range(6):
                for start, end in ((time(6), time(12)), (time(16), time(21))):
                    TrainerAvailability.objects.create(
                        trainer=trainer,
                        branch=trainer.branch,
                        weekday=weekday,
                        start_time=start,
                        end_time=end,
                    )
        ctx.trainers.append(trainer)
