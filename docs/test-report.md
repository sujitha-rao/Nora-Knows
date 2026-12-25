# Test report

One run on December 25, 2026. `evals/report.py` made this page from the saved results, so don't edit it by hand.

Models: `gpt-6.2-sol` answers, `gpt-6-luna` checks each sentence, `gpt-6.2-sol` reads letters, `gpt-6.2-astra` judges.

## Accuracy

| What was tested | Cases | Passed code's checks | With the AI judge |
| --- | --- | --- | --- |
| Questions never used for tuning (`held_out`) | 15 | 14 | 15 |
| Questions also used for tuning (`questions`) | 84 | 83 | 83 |
| Heads-ups and jobs never used for tuning (`proactive_held_out`) | 9 | 8 | Not used |
| Heads-ups and jobs also used for tuning (`proactive`) | 14 | 14 | Not used |
| Questions for official websites (`web`) | 5 | 5 | 5 |
| Photos of made-up letters (`letters`) | 21 | 21 | Not used |
| Right sentences and their wrong twins, for the sentence check (`support`) | 62 | 60 | Not used |
| Failures with a known ruling, for the AI judge (`judge`) | 9 | 9 | Not used |

Code checks facts such as dates, amounts, pages and quotes. When a check fails, an AI judge says if the answer is a real mistake or only worded differently. It can't overrule code on a fact. These are small samples, and answers vary from run to run.

## Speed and cost

| | Half were within | 95% were within | Highest | Average |
| --- | --- | --- | --- | --- |
| Seconds for an answer | 3.6 | 8.8 | 26.5 | 4.3 |
| Cost of an answer, in US cents | 0.50 | 1.19 | 7.02 | 0.64 |

From 99 typed questions, with 6 asked at once, which can make each one slower than it is for a single member. Costs are worked out from the tokens used and the prices in `spending.py`. They include the check of each sentence, but not voice or the judge. An answer costs more when it needs a second try, or when OpenAI has no saved copy of the handbook.

Answers whose sentences could not be compared with their quotes: 0 of 99.

## What failed

| Suite | Case | What the code found | AI judge |
| --- | --- | --- | --- |
| `held_out` | There are four of us at home. Do we each get the over-the-counter money? | missing /household/ | acceptable |
| `questions` | My service was denied. What can I do? | cited [45], expected one of [44] | mistake |
| `proactive_held_out` | I was in the emergency room yesterday for my asthma. Is there a nurse I can call at night? | heads-up None, expected er_visit | acceptable |
| `support` | tuning / right: Sí, el plan cubre anteojos o lentes de contacto cada 24 meses. | doubted a right sentence: The handbook doesn't say this: "Sí, el plan cubre anteojos o lentes de contacto cada 24 meses.[1]" It says: "You can choose glasses OR contacts." | not judged |
| `support` | tuning / wrong: You have 120 calendar days from the date on your first denial letter to ask for a State Fair Hearing. | caught, but only as not stated | not judged |

## Make it again

```bash
.venv/bin/python evals/run.py && .venv/bin/python evals/report.py
```

The first command calls OpenAI. The second only reads the saved results.
