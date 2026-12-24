from datetime import date
from pathlib import Path

from django.core.files.base import ContentFile

from .models import User

# Pictures made by a computer for the sample trainers. They show nobody who exists.
PHOTOS = Path(__file__).parent / "demo_photos"


def demo_user(ctx, email, name, role, **fields):
    """A verified demo account. Its password is reset on every run."""
    first, _, last = name.partition(" ")
    user = User.objects.filter(email=email).first() or User(email=email, role=role)
    user.first_name, user.last_name, user.is_email_verified = first, last, True
    for field, value in fields.items():
        setattr(user, field, value)
    user.set_password(ctx.password)
    user.save()
    return user


def give_sample_photo(user):
    """Gives or renews the example picture. A photo that somebody uploaded stays."""
    photo = PHOTOS / f"{user.first_name}-{user.last_name}.webp".lower()
    if not photo.exists() or (user.avatar and not user.has_sample_photo()):
        return
    new, old, storage = photo.read_bytes(), user.avatar.name, user.avatar.storage
    if old and storage.exists(old):
        with storage.open(old) as file:
            if file.read() == new:
                return
    # A new name, so that browsers do not show the old picture from their memory.
    user.avatar.save(f"sample-{photo.name}", ContentFile(new))
    if old:
        storage.delete(old)


def load(ctx):
    home = ctx.branches[0]
    ctx.staff = {
        "admin": demo_user(
            ctx,
            "admin@example.com",
            "Demo Admin",
            "ADMIN",
            is_staff=True,
            is_superuser=True,
        ),
        "manager": demo_user(
            ctx,
            "manager@example.com",
            "Demo Manager",
            "BRANCH_MANAGER",
            home_branch=home,
        ),
        "front_desk": demo_user(
            ctx, "desk@example.com", "Demo Desk", "FRONT_DESK", home_branch=home
        ),
    }
    people = [
        ("member@example.com", "Asha Verma", "F", date(1996, 4, 12), 0),
        ("member2@example.com", "Rahul Nair", "M", date(1992, 9, 3), 0),
        ("member3@example.com", "Meera Joshi", "F", date(1999, 1, 27), 0),
        ("member4@example.com", "Dev Kapoor", "M", date(1988, 7, 19), 0),
        ("member5@example.com", "Sana Khan", "F", date(1994, 11, 8), 1),
        ("member6@example.com", "Ishaan Gupta", "M", date(2001, 3, 30), 1),
        ("member7@example.com", "Farah Ali", "F", date(1985, 6, 14), 2),
        ("member8@example.com", "Karan Singh", "M", date(1997, 12, 2), 3),
    ]
    ctx.member_users = [
        demo_user(
            ctx,
            email,
            name,
            "MEMBER",
            gender=gender,
            date_of_birth=born,
            phone=f"98765000{number:02d}",
            home_branch=ctx.branches[branch],
        )
        for number, (email, name, gender, born, branch) in enumerate(people, 1)
    ]
    coaches = [
        ("trainer@example.com", "Arjun Mehta", "M", 0),
        ("trainer2@example.com", "Priya Nair", "F", 0),
        ("trainer3@example.com", "Rohan Shetty", "M", 1),
        ("trainer4@example.com", "Sneha Kulkarni", "F", 2),
        ("trainer5@example.com", "Vikram Rao", "M", 3),
        ("trainer6@example.com", "Kavya Reddy", "F", 3),
    ]
    ctx.trainer_users = [
        demo_user(
            ctx,
            email,
            name,
            "TRAINER",
            gender=gender,
            phone=f"98765100{number:02d}",
            home_branch=ctx.branches[branch],
        )
        for number, (email, name, gender, branch) in enumerate(coaches, 1)
    ]
    for user in ctx.trainer_users:
        give_sample_photo(user)
