from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TimeStampedModel


class Meal(models.TextChoices):
    BREAKFAST = "BREAKFAST", "Breakfast"
    LUNCH = "LUNCH", "Lunch"
    SNACK = "SNACK", "Snack"
    DINNER = "DINNER", "Dinner"


def macro_field(**kwargs):
    return models.DecimalField(max_digits=6, decimal_places=1, default=0, **kwargs)


def plain_number(value):
    """1.50 as "1.5" and 100.00 as "100"."""
    return f"{Decimal(str(value)).normalize():f}"


class Food(TimeStampedModel):
    name = models.CharField(max_length=100, unique=True)
    name_hi = models.CharField("Hindi name", max_length=100, blank=True)
    serving_size = models.DecimalField(max_digits=6, decimal_places=1, default=100)
    serving_unit = models.CharField(max_length=30, default="g")
    calories = models.PositiveSmallIntegerField(help_text="Per serving")
    protein_g = macro_field()
    carbs_g = macro_field()
    fat_g = macro_field()
    fibre_g = macro_field()
    barcode = models.CharField(max_length=20, blank=True, db_index=True)
    is_veg = models.BooleanField("vegetarian", default=True)
    is_jain = models.BooleanField("Jain", default=False)
    is_indian = models.BooleanField("Indian", default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def macros_for(self, quantity):
        """Calories and macros for a number of servings."""
        quantity = Decimal(str(quantity))
        return {
            "calories": round(self.calories * quantity),
            "protein_g": round(self.protein_g * quantity, 1),
            "carbs_g": round(self.carbs_g * quantity, 1),
            "fat_g": round(self.fat_g * quantity, 1),
            "fibre_g": round(self.fibre_g * quantity, 1),
        }

    def amount_text(self, quantity):
        """ "1 katori (150 g)" for one serving, "1.5 x 1 katori (150 g)" for more."""
        serving = f"{plain_number(self.serving_size)} {self.serving_unit}"
        number = plain_number(quantity)
        return serving if number == "1" else f"{number} x {serving}"


class FoodLog(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="food_logs"
    )
    date = models.DateField(default=timezone.localdate, db_index=True)
    meal = models.CharField(max_length=10, choices=Meal.choices)
    food = models.ForeignKey(Food, on_delete=models.PROTECT, related_name="logs")
    quantity = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=1,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Servings",
    )

    class Meta:
        ordering = ["-date", "created_at"]

    def __str__(self):
        return f"{self.food} x {self.quantity}"

    def calories(self):
        return self.food.macros_for(self.quantity)["calories"]

    def servings(self):
        return plain_number(self.quantity)

    def amount(self):
        return self.food.amount_text(self.quantity)


class NutritionTarget(TimeStampedModel):
    member = models.OneToOneField(
        "members.MemberProfile",
        on_delete=models.CASCADE,
        related_name="nutrition_target",
    )
    calories = models.PositiveSmallIntegerField(default=2000)
    protein_g = models.PositiveSmallIntegerField(default=120)
    carbs_g = models.PositiveSmallIntegerField(default=225)
    fat_g = models.PositiveSmallIntegerField(default=65)
    water_ml = models.PositiveSmallIntegerField(default=3000)

    class Meta:
        ordering = ["member"]

    def __str__(self):
        return f"{self.member}: {self.calories} kcal"

    def recalculate(self):
        """Set the targets from the member's body and goal. False if data is missing."""
        from .services import macro_targets_for_goal

        targets = macro_targets_for_goal(self.member)
        if targets is None:
            return False
        for field, value in targets.items():
            setattr(self, field, value)
        self.save()
        return True


class DietType(models.TextChoices):
    VEG = "VEG", "Vegetarian"
    NON_VEG = "NON_VEG", "Non-vegetarian"
    EGGETARIAN = "EGGETARIAN", "Eggetarian"
    VEGAN = "VEGAN", "Vegan"
    JAIN = "JAIN", "Jain"


class MealPlan(TimeStampedModel):
    class Goal(models.TextChoices):
        LOSE_FAT = "LOSE_FAT", "Lose fat"
        BUILD_MUSCLE = "BUILD_MUSCLE", "Build muscle"
        BALANCED = "BALANCED", "Stay balanced"

    title = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    diet_type = models.CharField(max_length=12, choices=DietType.choices)
    goal = models.CharField(max_length=15, choices=Goal.choices)
    calories = models.PositiveSmallIntegerField(help_text="Per day")
    description = models.TextField(blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="meal_plans",
    )
    is_published = models.BooleanField(default=False)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("nutrition:meal_plan_detail", args=[self.slug])


class Recipe(TimeStampedModel):
    title = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    ingredients = models.TextField(help_text="One per line")
    steps = models.TextField(help_text="One per line")
    calories = models.PositiveSmallIntegerField()
    protein_g = models.PositiveSmallIntegerField()
    prep_minutes = models.PositiveSmallIntegerField()
    image = models.ImageField(upload_to="recipes/", blank=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("nutrition:recipe_detail", args=[self.slug])


class MealPlanItem(TimeStampedModel):
    meal_plan = models.ForeignKey(
        MealPlan, on_delete=models.CASCADE, related_name="items"
    )
    day = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    meal = models.CharField(max_length=10, choices=Meal.choices)
    food = models.ForeignKey(
        Food, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    quantity = models.DecimalField(max_digits=5, decimal_places=2, default=1)
    recipe = models.ForeignKey(
        Recipe,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="meal_plan_items",
    )

    class Meta:
        ordering = ["day", "id"]

    def __str__(self):
        return f"Day {self.day} {self.get_meal_display()}: {self.food or self.recipe}"

    def amount(self):
        if self.food:
            return self.food.amount_text(self.quantity)
        number = plain_number(self.quantity)
        return f"{number} serving{'' if number == '1' else 's'}"


class WaterLog(TimeStampedModel):
    member = models.ForeignKey(
        "members.MemberProfile", on_delete=models.CASCADE, related_name="water_logs"
    )
    date = models.DateField(default=timezone.localdate, db_index=True)
    ml = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(
                fields=["member", "date"], name="one_water_log_per_day"
            )
        ]

    def __str__(self):
        return f"{self.member}: {self.ml} ml on {self.date}"
