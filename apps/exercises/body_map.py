"""Which muscles static/img/muscles/map.svg draws on each side of the body.

A shape there has the id "<view>-<muscle slug>". A muscle seen from both sides has two.
"""

VIEWS = {
    "front": """
        neck-front upper-traps front-delts side-delts upper-chest middle-chest lower-chest
        serratus biceps-long biceps-short triceps-long triceps-medial brachioradialis
        wrist-flexors upper-abs lower-abs outer-obliques tfl sartorius adductor-longus
        gracilis rectus-femoris vastus-lateralis vastus-medialis shin peroneals calf-inner
    """.split(),
    "back": """
        neck-back upper-traps middle-traps lower-traps side-delts rear-delts infraspinatus
        teres-major latissimus triceps-long triceps-lateral triceps-medial brachioradialis
        wrist-extensors wrist-flexors erectors outer-obliques glute-med glute-max
        adductor-magnus vastus-lateralis biceps-femoris semitendinosus semimembranosus
        calf-outer calf-inner soleus
    """.split(),
}
DEEP_VIEWS = {
    "front": "pec-minor brachialis deep-abs inner-obliques iliopsoas vastus-intermedius".split(),
    "back": """
        supraspinatus subscapularis rhomboids multifidus quadratus-lumborum glute-min
    """.split(),
}
# The part of the drawing that holds each figure.
BOXES = {"front": "44 92 640 1258", "back": "764 92 640 1258"}


def best_view(slugs) -> str:
    """The side of the body that shows most of these muscles."""

    def seen(view):
        drawn = {*VIEWS[view], *DEEP_VIEWS[view]}
        return sum(slug in drawn for slug in slugs)

    return max(VIEWS, key=seen)
