# Background video

The home page and the member, trainer and staff dashboards share one moving background:
`templates/components/backdrop.html`.

## What is there now

A real gym video from Mixkit, [training with battle ropes](https://mixkit.co/free-stock-video/a-young-man-training-his-muscular-physique-shaking-the-battle-52317/).
The page marks it "Mixkit Stock Video Free License". It is a stock video: the person is not a member
or trainer. It was cut to a loop of 6 seconds, has no sound and was made smaller.

| File in `static/video/` | Size | For |
| --- | --- | --- |
| `training.webm`, `training.mp4` | 1280 × 720 | Computers and tablets |
| `training-phone.webm`, `training-phone.mp4` | 600 × 900 | Phones |
| `training.webp`, `training-phone.webp` | 1600 × 900, 600 × 900 | Still picture, always loaded first |

The video starts after the page has loaded. It stays off for visitors who ask for less motion, save
data or have a slow connection. Everybody can stop it with the button on the picture, and the
browser remembers that.

## Use a Higgsfield video instead

The Higgsfield account had 0 credits on 23 December 2026, so no video was made with it. With credits:

```bash
higgsfield generate cost seedance_2_0_mini --resolution 720p --duration 5 --generate_audio false --prompt "..."
higgsfield generate create seedance_2_0_mini --aspect_ratio 16:9 --resolution 720p --duration 5 \
  --generate_audio false --start-image start.png --end-image start.png --wait --prompt "..."
```

`cost` is free and shows the price first. On that day it was 5 credits for this model and 10 for
`kling3_0_turbo` in 1080p. The same picture as start and end makes the loop smooth.

Prompt that fits the site:

> Slow camera move through a dark empty modern gym at night, barbell with black plates on the floor,
> chalk dust in the air, thin lime green light strips on the wall, dark empty space on the left,
> realistic, cinematic, no people, no text, no logos

Then save the six files under the same names. Nothing else has to change, except the credit line in
`templates/core/photo_credits.html`. Keep each video under 500 KB, dark, and calm on the left,
because the white text stands there.
