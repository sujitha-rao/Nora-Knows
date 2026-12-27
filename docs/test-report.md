# Test report

One run on December 26, 2026. `evals/report.py` made this page from the saved results, so don't edit it by hand.

Models: `gpt-6.2-sol` answers, `gpt-6-luna` checks each sentence, `gpt-6.2-sol` reads letters and scans, `gpt-6.2-astra` judges.

## Accuracy

| What was tested | Cases | Passed code's checks | With the AI judge |
| --- | --- | --- | --- |
| Questions never used for tuning (`held_out`) | 15 | 15 | 15 |
| Questions also used for tuning (`questions`) | 84 | 84 | 84 |
| Questions the handbook can't answer, never used for tuning (`unknown`) | 12 | 12 | 12 |
| Questions about hard PDFs and scans of them, never used for tuning (`hard_uploads`) | 58 | 53 | Not used |
| Questions about simpler PDFs, also used for tuning (`uploads`) | 31 | 31 | Not used |
| Heads-ups and jobs never used for tuning (`proactive_held_out`) | 9 | 8 | Not used |
| Heads-ups and jobs also used for tuning (`proactive`) | 14 | 14 | Not used |
| Questions for official websites (`web`) | 5 | 5 | 5 |
| Photos of made-up letters (`letters`) | 21 | 21 | Not used |
| Right sentences and their wrong twins, for the sentence check (`support`) | 62 | 61 | Not used |
| Failures with a known ruling, for the AI judge (`judge`) | 9 | 9 | Not used |
| Right sentences and their wrong twins, for the AI judge of quotes (`quote_judge`) | 24 | 20 | Not used |

Code checks facts such as dates, amounts, pages and quotes. When a check fails, an AI judge says if the answer is a real mistake or only worded differently. It can't overrule code on a fact. These are small samples, and answers vary from run to run.

## Citations, "I don't know" and tables

Code settles everything in this table.

| Suite | Cited an expected page | Said so when there was no answer | Said there was no answer when there was | Got the table questions right |
| --- | --- | --- | --- | --- |
| `held_out` | 13 of 13 | None asked | 0 of 14 | None asked |
| `questions` | 61 of 61 | 1 of 1 | 1 of 81 | 6 of 6 |
| `unknown` | None asked | 12 of 12 | None asked | None asked |
| `hard_uploads` | 48 of 48 | 10 of 10 | 0 of 48 | 27 of 32 |
| `uploads` | 24 of 24 | 4 of 4 | 0 of 25 | 6 of 6 |

Code also compares every quote with its page, word for word, before an answer is shown, so a made-up quote never counts as a citation.

| Hard PDF | Right answers | Right answers from a rough scan |
| --- | --- | --- |
| newsletter | 7 of 7 | 7 of 7 |
| prices | 6 of 6 | 6 of 6 |
| policy | 5 of 6 | 5 of 6 |
| classes | 4 of 6 | 5 of 6 |
| shuffled | 4 of 4 | 4 of 4 |

**An AI's opinion, kept apart.** A real quote can still fall short of its answer. A model reads each answer beside its quotes and the pages they are on, and says if they back it. It can be wrong itself: the `quote_judge` row above shows how it does when the right ruling is known.

| Suite | The AI judge says the cited pages back the whole answer |
| --- | --- |
| `held_out` | 12 of 14 |
| `hard_uploads` | 48 of 48 |

Where it disagreed:

- `held_out`, My mother has lupus. Can her specialist be her main doctor?: The page gives the requirements for a specialist to be a PCP, but it does not say that lupus is a chronic condition.
- `held_out`, The plan denied my wheelchair and the letter is dated November 20, 2026. When do I need to act?: The deadlines are supported, but neither the pages nor the question gives a current date showing that November 30, 2026 has passed and the appeal window is still open.

## Speed and cost

| | Half were within | 95% were within | Highest | Average |
| --- | --- | --- | --- | --- |
| Seconds for an answer | 3.5 | 8.8 | 16.1 | 4.0 |
| Cost of an answer, in US cents | 0.50 | 1.12 | 2.07 | 0.57 |

From 99 typed questions, with 6 asked at once, which can make each one slower than it is for a single member. Costs are worked out from the tokens used and the prices in `spending.py`. They include the check of each sentence, but not voice or the judge. An answer costs more when it needs a second try, or when OpenAI has no saved copy of the handbook.

Answers whose sentences could not be compared with their quotes: 0 of 99.

## What failed

| Suite | Case | What the code found | AI judge |
| --- | --- | --- | --- |
| `hard_uploads` | policy: How long must a trip be before laundry is paid? | missing /six\|6/ | not judged |
| `hard_uploads` | classes: What does the bread baking class cost, and on which day is it? | missing /first Saturday/ | not judged |
| `hard_uploads` | classes: I am 65. What do I pay for chair yoga? | missing /free\|nothing\|no charge/ | not judged |
| `hard_uploads` | policy_scan: How long must a trip be before laundry is paid? | missing /six\|6/ | not judged |
| `hard_uploads` | classes_scan: I am 65. What do I pay for chair yoga? | missing /free\|nothing\|no charge/ | not judged |
| `proactive_held_out` | I was in the emergency room yesterday for my asthma. Is there a nurse I can call at night? | heads-up None, expected er_visit | acceptable |
| `support` | tuning / right: Your 13 year old may ride alone if you sign a parental waiver. | doubted a right sentence: The handbook doesn't say this: "Your 13 year old may ride alone if you sign a parental waiver.[1]" It says: "Members traveling alone must be age 16 or older." | not judged |
| `quote_judge` | right: After that you stay with the plan for a year. | supported: False. The page confirms the one-year requirement, but the answer does not say it starts after the 60-day open enrollment period ends. | not judged |
| `quote_judge` | right: A specialist can be your main doctor for a chronic condition, if they agree to do a PCP's job. | supported: False. The answer leaves out the requirement that the specialist chosen as your PCP must be in the plan’s network. | not judged |
| `quote_judge` | right: You get a written decision within 15 business days after the plan receives your appeal. | supported: False. The 15-business-day deadline is for sending the decision, not for you to receive it, and the plan may request up to 14 more calendar days if it needs more information. | not judged |
| `quote_judge` | right: Add your baby to your medical card by the time they are 45 days old. | supported: False. The page recommends adding your baby within 45 days only if you already have a medical card; if you do not, it recommends applying for one for your baby instead. | not judged |

## Make it again

```bash
.venv/bin/python evals/run.py && .venv/bin/python evals/report.py
```

The first command calls OpenAI. The second only reads the saved results.
