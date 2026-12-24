# Design of the admin panel

The look comes from **Rhombus 1.0.0** by Hummingbird UI and ThemeWagon (MIT License, see
`LICENSE`), a set of plain HTML pages made with Hummingbird and Tailwind CSS. Here it is turned
into Django templates that show the data of the gym.

| File | What it is |
| --- | --- |
| `panel.css` | Colours, sizes and parts of Rhombus. Change a colour in `@theme` and it changes everywhere |
| `django.css` | The same look for the lists and forms that Django writes itself |
| `static/custom_admin/panel.css` | The finished file that the browser loads. Never edit it by hand |

The site runs without Node.js. It is only needed after a change of these files, or when a template in
`templates/admin/` or `templates/custom_admin/` uses a new Tailwind class:

```bash
cd apps/custom_admin/design
npm install --ignore-scripts
npm run build
```

Changes against the original: greys that were too light to read are darker, Chart.js (already in this
project) draws the charts instead of ECharts, and the sign-up page is left out, because nobody may
sign up for an admin panel.
