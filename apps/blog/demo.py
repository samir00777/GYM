"""Demo data: six published articles with categories, topics and two comments."""

from datetime import timedelta

from django.utils import timezone

from apps.core.utils import generate_unique_slug

from .models import Article, ArticleComment, BlogCategory, Tag

# title, category, topics, trainer number, days ago, summary, text
ARTICLES = [
    (
        "Reps in reserve: how hard should a set be",
        "Training",
        ["Strength", "Beginners"],
        0,
        3,
        "Counting the reps you still had left is a simple way to pick the right weight.",
        """Reps in reserve, or RIR, is the number of good reps you could still have done when you put the weight down. If you stop a set of squats at 8 and feel you had 2 more in you, that is 2 RIR. If you could not have moved the bar once more, that is 0.

Why it helps

A plan can tell you to do 3 sets of 8, but it cannot know how you slept or how your day went. RIR fills that gap. The number of reps stays the same, and the weight follows how strong you are today.

It also stops two common mistakes. Many beginners finish every set with five or six reps left, which is fine for learning a movement but too easy to build much strength. Others grind every set to the last rep, get slow and sore, and carry that into the next session.

How to use it

For big lifts such as squats, deadlifts and presses, finish most sets with 1 to 3 reps left. Your technique stays clean and you recover in time for the next session. On smaller moves such as curls or leg extensions, going closer to your limit costs less, so 0 to 1 is fine on the last set.

Write the number down after each set. Do it straight away, because a minute later every set feels easier than it was.

What to do next time

If you had 3 or more left, add a little weight, about 2.5 percent. If you had 1 or 2 left, keep the weight and try to do the set a bit better. If you had nothing left, or missed a rep, take off about 5 percent and build up again. Small steps add up over months, and big jumps usually end in a missed lift.

Learning to judge it

Your first guesses will be off, and that is normal. Once in a while, take the last set of a safe exercise, such as a machine press, as far as you can with good form. Compare the real number with your guess. After a few weeks you will be within one rep most of the time.

RIR works less well when you are new to an exercise, because the movement itself is the hard part. Spend the first weeks on technique with a light weight, and start counting once every rep looks the same.

One rule comes before all of this: pain is not effort. Muscles that burn are fine. A sharp pain in a joint means the set is over, whatever number you had planned.""",
    ),
    (
        "How to get enough protein as a vegetarian",
        "Nutrition",
        ["Protein", "Vegetarian"],
        1,
        10,
        "Dal alone will not get you there. A few changes to a normal Indian plate will.",
        """A plate with two rotis, a small katori of dal and a sabzi is good food, but it is mostly carbohydrate. If you lift weights, you probably want more protein than that plate gives. You do not need to change your whole diet for it. You need to change the amounts.

Know your main sources

Per serving, the strongest vegetarian sources are soya chunks, paneer, tofu, Greek yogurt and whey. Dal, rajma, chole and chana come next. They bring useful protein with a good amount of carbohydrate and fibre. Milk and curd add a little each time you have them. Vegetables, rice and roti add small amounts that still count over a day.

Nuts and peanut butter are often sold as protein foods. They do have some, but most of their calories come from fat. Use them as a topping, not as the main source.

Fix one meal at a time

Start with breakfast, because it is often the weakest. Moong dal chilla with curd, or oats cooked in milk, beats toast with butter or plain poha. At lunch, take a bigger katori of dal and add curd or a piece of paneer. In the evening, swap biscuits for roasted chana or a bowl of sprouts. At dinner, make the protein food first and build the plate around it.

Mix grains and pulses

Grains are low in one building block of protein and pulses are low in another. Eaten on the same day, they fill each other's gaps. Dal with rice, rajma with rice and idli with sambar all do this. They do not have to be in the same meal.

Watch the fat

Full-fat paneer cooked in butter gravy brings a lot of calories with its protein. When you want to lose fat, use low-fat paneer, grill it or cook it with one teaspoon of oil, and eat soya more often.

Do you need a supplement

Whey is milk protein in a convenient form. It helps on busy days, but it does nothing that food cannot do. If your meals already cover your target, you can save the money. People who eat no dairy or eggs need a source of vitamin B12, and a blood test with your doctor will show whether you are low.

If you have kidney disease, talk to your doctor before you raise your protein. For everyone else, work out your target, log three normal days in the food diary, and see how far you are. Most people find the gap is one or two servings, not a whole new diet.""",
    ),
    (
        "A short routine for desk shoulders and a stiff neck",
        "Posture",
        ["Mobility", "Office"],
        2,
        18,
        "Five simple moves and two changes to your desk, for people who sit all day.",
        """Hours at a laptop pull your head forward and round your upper back. No single posture is bad for you. Staying in one position for hours is the problem. The best fix is to move often, and to get stronger in the muscles that hold you up.

Set up your desk first

Raise the screen until its top edge is at about eye level. With a laptop that means a stand, or a pile of books, and a separate keyboard. Sit back so that the chair supports your lower back, and keep both feet on the floor. Put the mouse close enough that your elbow stays near your side.

Then set a timer for every 30 to 45 minutes. When it rings, stand up, fetch water or walk through the room. Two minutes is enough.

The routine

Do these once a day. They take about ten minutes and need no equipment except a band.

1. Chin tucks. Sit tall and slide your head straight back, as if you make a double chin. Hold for 3 seconds. Do 10.

2. Wall angels. Stand with your back against a wall and your arms bent like a goalpost. Slide them up and down without losing contact. Do 10 slowly.

3. Doorway chest stretch. Put your forearms on a door frame and step through until you feel a stretch across the chest. Hold for 30 seconds, twice.

4. Band pull-aparts. Hold a light band at shoulder height and pull it apart until it touches your chest. Do 2 sets of 15.

5. Upper back rotations. On your hands and knees, put one hand behind your head and turn that elbow to the ceiling. Do 8 on each side.

In the gym

Rows and face pulls do more for your upper back than any stretch. For every pushing exercise in your week, do at least one pull. Carrying heavy dumbbells for a walk also teaches you to stand tall under load.

What to expect

Stiffness often eases within a couple of weeks of daily practice. The way you stand changes much more slowly, and that is fine. How you feel is a better measure than how you look in the mirror.

See a doctor or physiotherapist if the pain wakes you at night, runs down an arm, or comes with numbness, tingling or weakness in a hand. Exercises from an article are not the right answer to that.""",
    ),
    (
        "Sleep is part of your training plan",
        "Recovery",
        ["Sleep", "Habits"],
        3,
        27,
        "You get stronger between sessions. These habits make those hours count.",
        """Training tells your body what to change. The change itself happens afterwards, while you rest and eat. If you sleep too little for weeks, you lift less, feel hungrier and make worse choices about food. No supplement makes up for that.

How much

Most adults do well with 7 to 9 hours. A simple check is how you feel an hour after waking on a normal day. If you need an alarm, two cups of coffee and still feel foggy, you are probably short. People who train hard often need a bit more than before they started.

Start with the clock

Going to bed and getting up at the same time matters more than any trick. Choose a wake-up time you can keep on weekends too, within about an hour. Then count back 8 hours and treat that as an appointment.

Make the evening easier

Dim the lights in the last hour and put your phone somewhere you cannot reach from the bed. Coffee and strong tea can keep you awake for many hours, so have the last cup in the early afternoon. A heavy dinner right before bed makes sleep restless. Try to eat 2 to 3 hours earlier, and keep a late snack small.

A cool, dark and quiet room helps. In summer, a fan and a light cotton sheet are often enough. If the street is loud, soft earplugs are cheap and work well.

Late training

Some people sleep badly after a hard evening session, others are fine. If you lie awake, move your heavy days to the morning or the weekend, and keep evenings for easier work. Leave some time to cool down, shower and eat before you go to bed.

After a bad night

One short night does not ruin anything. Train if you feel all right, but keep it simple: use a little less weight, do fewer sets, and leave more reps in reserve. Skip personal records on those days. After several bad nights in a row, an easy walk or a rest day will do more for you than another hard session.

Naps

A nap of 20 to 30 minutes early in the afternoon can lift your energy. A long nap late in the day makes the next night harder.

When to ask for help

Loud snoring with pauses in breathing, or trouble sleeping on most nights for more than a few weeks, is a reason to see a doctor. Both can be treated, and training will feel different once they are.""",
    ),
    (
        "From zero to your first pull-up",
        "Training",
        ["Strength", "Bodyweight"],
        4,
        38,
        "A step-by-step plan with hangs, rows and slow negatives. No kipping needed.",
        """A pull-up means lifting your whole body with your back and arms. That is why it takes time, and why it feels so good when it works. Almost everybody can train towards it with the same few steps. How long it takes depends on your weight, your strength today and how regularly you practise. For some it is a few weeks, for others most of a year.

Step 1: hang

Grip the bar a little wider than your shoulders and simply hang. Then pull your shoulder blades down without bending your arms, and let go again. This small move is the start of every pull-up. Work up to three hangs of 30 seconds.

Step 2: row

Set a bar at hip height, lie under it and pull your chest to it with a straight body. The more upright you stand, the easier it gets. When you can do 3 sets of 10 with your body almost level, you have a strong base. Dumbbell rows and lat pulldowns are good additions.

Step 3: lower yourself

Use a box to get your chin above the bar. Then lower yourself as slowly as you can until your arms are straight. Aim for 5 seconds. Do 3 to 5 of these, with plenty of rest. They are tough on the elbows, so twice a week is enough.

Step 4: use some help

Loop a band over the bar and put a foot or knee in it, or use the assisted machine. Pick the help that lets you do 5 clean reps, and use a thinner band as you get stronger. Keep the full range: arms straight at the bottom, chin over the bar at the top.

A simple week

Practise on two or three days with at least one day between them. Begin with the hang. Do 3 sets of your current step while you are fresh, then 3 sets of rows. That is all you need. Every second week, test one pull-up at the start of a session, and do not keep trying after a miss.

Common mistakes

Swinging the legs hides a lack of strength and loads the shoulders. Half reps teach you half a pull-up. Training to failure every day makes the elbows sore long before the back is strong. If a joint hurts, take a step back for two weeks.

Body weight plays a part too. Losing some fat makes the movement easier, but do not crash diet for it, because you would lose muscle with it. Eat enough protein, practise calmly, and one day your chin will simply clear the bar.""",
    ),
    (
        "Losing fat without giving up chai",
        "Nutrition",
        ["Fat loss", "Habits"],
        1,
        50,
        "You do not need to ban food you love. You need to know where the calories hide.",
        """Most diets fail because they ask you to live like somebody else. If chai with your colleagues is the best part of your afternoon, a plan without it will last two weeks. A better plan keeps the things you enjoy and finds the calories somewhere you will not miss them.

What makes you lose fat

You lose fat when you eat less energy than you use, over weeks. Around 500 kcal a day less than you burn is plenty for most people. It is enough to see progress, and small enough that you can still train well and sleep. The calorie calculator on this site gives you a starting point. Your scale and a tape measure over the next two to three weeks tell you if it is right.

Count the chai honestly

A small cup with milk and a spoon of sugar is about 70 kcal. That is no problem at all. Six cups a day with two biscuits each is a different story. Try these in order: use less sugar, half a spoon at a time; pour a smaller cup; have the biscuits only once a day. You will get used to less sugar faster than you think.

Where the calories hide

Oil is the big one. A tablespoon has about 120 kcal and nobody sees it on the plate. Measure it with a spoon when you cook instead of pouring from the bottle. Fried snacks, sweet drinks, creamy gravies and handfuls of namkeen come next. Cutting two of these often does more than giving up rice.

Build the plate

Fill half of it with vegetables or salad, a quarter with dal, paneer, soya, eggs, fish or chicken, and a quarter with rice or roti. Eat the protein first. It keeps you full, and with weight training it helps you hold on to muscle while you lose fat.

Plan for real life

There will be weddings, festivals and Sunday lunches. Eat what you came for, enjoy it, and go back to normal at the next meal. One big dinner does not matter. Giving up for the rest of the week does. Do not starve the day after to make up for it either.

When the scale stops

Weight jumps up and down with salt, water and, for many women, the monthly cycle. Look at the weekly average. If it has not moved for three weeks, check your portions first, then take out about 100 to 150 kcal a day or walk a little more.

If you are pregnant, under 18, take medicine for diabetes, or have ever had an eating disorder, talk to a doctor before you start a diet.""",
    ),
]


def load(ctx):
    now = timezone.now()
    for title, category, topics, writer, days_ago, excerpt, body in ARTICLES:
        if Article.objects.filter(title=title).exists():
            continue
        section = BlogCategory.objects.filter(name=category).first()
        if section is None:
            section = BlogCategory.objects.create(
                name=category, slug=generate_unique_slug(BlogCategory, category)
            )
        article = Article.objects.create(
            title=title,
            slug=generate_unique_slug(Article, title),
            author=ctx.trainers[writer % len(ctx.trainers)].user,
            category=section,
            excerpt=excerpt,
            body=body,
            status=Article.Status.PUBLISHED,
            published_at=now - timedelta(days=days_ago),
        )
        for name in topics:
            tag = Tag.objects.filter(name=name).first() or Tag.objects.create(
                name=name, slug=generate_unique_slug(Tag, name)
            )
            article.tags.add(tag)

    newest = Article.objects.filter(title=ARTICLES[0][0]).first()
    if newest and not newest.comments.exists():
        ArticleComment.objects.create(
            article=newest,
            user=ctx.members[1].user,
            text="Writing it down right after the set was the tip I needed.",
            is_approved=True,
        )
        ArticleComment.objects.create(
            article=newest,
            user=ctx.members[2].user,
            text="Does this also work for pull-ups with a band?",
        )
