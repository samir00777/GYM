# What only Samir can answer

From Part 14 of `UPGRADE_PROMPT.md`. The work goes on without these answers where that is
possible. "Until then" says what the site does in the meantime.

| No. | Question | My suggestion | Until then | Needed in phase |
| --- | --- | --- | --- | --- |
| 1 | Is GainzFit a real gym chain or a study project? Which branches are real? | If it is a study project, say so and we show one line in the footer: "Demo project. No real gym, no real payments." | Sample branches stay, marked as sample data in the log | 1 |
| 2 | Legal name, address and GSTIN for each state | Start with the state of your first real branch | Invoices keep the sample name | 1 |
| 3 | From an accountant: GST rate for memberships, training, supplements, clothing, food and gift cards, and the refund rules | Ask whether 5% (since September 2025) applies to your memberships | The rate stays at 18% and the admin dashboard shows "GST rate not confirmed" | 1 |
| 4 | From a lawyer: terms, privacy, refunds, health form, rules for people under 18 | The drafts are ready under `/legal/`. The lawyer only corrects them | Each page says "Draft" | 1 and 10 |
| 4b | Who answers complaints (name and email), and how long does a delivery take? | Fill in "contact for complaints" and "delivery time" in the site settings | The pages say "[to be added]" | 1 |
| 5 | Razorpay account: test keys and webhook secret, later live keys | Open a test account, it is free. Put the keys in `.env`, never in a chat | The built-in test payment is used | 1 |
| 6 | Photos and videos of the branches, with signed permissions | One day per branch with a good phone, list in section 9.1 | Drawings without people | 4 |
| 7 | True trainer profiles: photo, certificates, languages, own words | Start with three trainers | Sample trainers with pictures marked "Example photo" | 4 |
| 8 | At least 6 true member stories with permission | Ask members who reached a goal | The section is hidden | 4 |
| 9 | True prices, plan rules, holidays, parking, women-only hours | One table per branch | Sample prices | 4 and 5 |
| 10 | WhatsApp Business account, approved texts, SMS sender registration | WhatsApp first, SMS later | Messages by email and in the app | 6 |
| 11 | Domain, email address, email service | One service for all emails, with SPF, DKIM and DMARC | Emails are printed in the console | 1 and 10 |
| 12 | Exercise videos, or a filming day with one trainer | One day, 84 short clips | Text steps and muscle map | 7 |
| 13 | A person who reads all Hindi texts | A friend who speaks Hindi every day is enough | Texts are marked as not checked | 9 |
| 14 | A certified trainer, and a dietitian or physiotherapist, who check programs and health texts | One paid review day | New programs and articles stay drafts | 7 and 9 |
| 15 | Hosting account | A small Linux server with a permanent disk | The site runs on your computer | 10 |
