"""Template tags that draw exercises/_body_map.html and the small muscle figures."""

from django import template

from apps.exercises.body_map import BOXES, DEEP_VIEWS, VIEWS, best_view
from apps.exercises.models import Muscle

register = template.Library()


@register.simple_tag
def body_map_views(mode="", deep=False, selected="", heat=None):
    """The front and back figure with their shapes.

    Links and heat work with single muscles. Picking works with muscle groups, because
    an injury is saved for a group: one shape then holds all muscles of that group.
    """
    muscles = {muscle.slug: muscle for muscle in Muscle.objects.select_related("group")}
    chosen = {selected} if isinstance(selected, str) else set(selected)
    grouped = mode not in ("links", "heat")
    views = []
    for view, slugs in (DEEP_VIEWS if deep else VIEWS).items():
        shapes: dict[str, dict] = {}
        for slug in slugs:
            if slug not in muscles:
                continue
            item = muscles[slug].group if grouped else muscles[slug]
            shape = shapes.setdefault(
                item.slug,
                {
                    "slug": item.slug,
                    "name": item.name,
                    "ids": [],
                    "on": item.slug in chosen,
                    "heat": (heat or {}).get(item.slug, 0),
                },
            )
            shape["ids"].append(f"{view}-{slug}")
        views.append({"name": view, "box": BOXES[view], "shapes": shapes.values()})
    return views


@register.inclusion_tag("exercises/_muscle_figure.html")
def muscle_figure(exercise):
    """Small figure of an exercise: its main muscles bright, its helpers paler."""
    targets = [muscle.slug for muscle in exercise.targets.all()]
    helpers = [muscle.slug for muscle in exercise.assists.all()]
    if not targets:
        targets = [muscle.slug for muscle in exercise.primary_muscle.muscles.all()]
    view = best_view(targets)
    drawn = {*VIEWS[view], *DEEP_VIEWS[view]}
    return {
        "view": view,
        "box": BOXES[view],
        "helpers": [f"{view}-{slug}" for slug in helpers if slug in drawn],
        "targets": [f"{view}-{slug}" for slug in targets if slug in drawn],
    }
