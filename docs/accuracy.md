# Tests and accuracy

| What | Command | Calls OpenAI |
| --- | --- | --- |
| Unit and integration | `.venv/bin/pytest` | No |
| Frontend unit | `npm test` in `frontend/` | No |
| Browser, end to end | `npm run e2e` in `frontend/` | No |
| Answer and letter accuracy | `.venv/bin/python evals/run.py` | Yes |
| Accuracy on uploaded PDFs | `.venv/bin/python evals/uploads.py`, and again with `--size` for speed | Yes |
| Docker image | `scripts/check_image.sh` | No |
| Real voice and camera (macOS) | `npm run live-check` in `frontend/` | Yes |

## Accuracy

Results of the last full run on December 25, 2026. These are small samples, and answers vary a little from run to run. The [test report](test-report.md) has the same run on one page, with speed, cost and every failure.

| Suite | What it is | Code's checks | With the AI judge |
| --- | --- | --- | --- |
| `held_out` | 15 questions written before Nora was asked any of them, and never used for tuning | 14 of 15 | 15 of 15 |
| `proactive_held_out` | 9 heads-up and agent cases, kept apart in the same way | 8 of 9 | 8 of 9 |
| `questions` | 84 questions also used to tune the prompt, so this only shows that nothing broke | 83 of 84 | 83 of 84 |
| `proactive` | 14 heads-up and agent cases used for tuning | 14 of 14 | 14 of 14 |
| `web` | 5 questions for official websites, also used for tuning | 5 of 5 | 5 of 5 |
| `letters` | 21 photos of made-up letters of seven kinds | 21 of 21 | 21 of 21 |
| `support` | 31 right sentences and their 31 wrong twins, for the check of each sentence. 24 of the 62 were never used for tuning | 60 of 62 | Not used |
| `judge` | 9 failures whose right ruling is known, to check the judge itself | 9 of 9 | Not used |

The miss in `questions` was the page cited: Nora gave both appeal dates correctly but cited page 45 without page 44. In `held_out`, she said that a family shares one allowance without the word "household". In `proactive_held_out`, she gave the advice after an emergency room visit in the answer itself, but not as a heads-up. In `support`, the small model caught all 31 wrong sentences, one of them with a milder label, and doubted 1 right one. A doubt costs a second try and rarely an answer.

These suites were also run several times the day before. One run withheld a good answer about an approved appeal, which led to a fix. Another withheld a good answer about the time limit for an external review. Asked that same question 60 more times, Nora withheld it once. To run one suite, add its name, such as `.venv/bin/python evals/run.py held_out`.

**What answers leave out.** `evals/completeness.py` asks 42 more questions, written with 72 facts that a member must not miss, such as a deadline, a cost or a condition. Half were kept apart until the prompt was final. Each half was asked three times, before and after Nora was told to check the lines around each quote:

| | Facts missed before | Facts missed after | Words in an answer |
| --- | --- | --- | --- |
| 21 questions kept apart | 14 of 99 | 3 of 99 | 38, then 46 |
| 21 questions used for tuning | 10 of 117 | 1 of 113 | 39, then 45 |

The 3 misses are one fact, three times: that a child's checkup is free. Sentences nobody needed went from 4 to 7 in the first half, all 7 in that same answer. An AI model does the grading, so take these as close estimates. One tuning question became an agent job once, which is why its total is lower.

Over 99 questions, half the answers came within 3.6 seconds and 95% within 8.8, for a little over half a cent each. The check of each sentence starts while the rest of the reply is still arriving, which saves about half a second. Jobs take longer, up to about 20 seconds, because the agent makes several calls.

An earlier run on December 24 in Arize Phoenix, with the miss first:

![The main questions in Phoenix. The first case shows code check: fail, and AI judge: acceptable. The averages are 0.98 for the code check and 1.00 for the judge](images/phoenix-evals.png)

The judge's average covers only the cases that failed the code's check. [Observability](observability.md) shows how an appeal, an answer and a web search look step by step.

**Uploaded PDFs.** `evals/uploads.py` asks 28 questions about four made-up PDFs: a lease, a report in two columns, a guide with tables, and one with hidden orders to the AI. On December 25, 2026, 28 of 28 passed, for 7 cents in all. Half the answers came within 2.3 seconds, and the longest took 7. The questions were written together with the feature, so real documents will be harder.

**The AI judge.** When a check fails, a second model compares the answer with the expected answer and the handbook, and rules it a real mistake, acceptable wording or a bad test, with a reason. It can never excuse a wrong date, amount, phone number or quote, because code has the last word on those. The two scores are printed separately.

**Keeping it fair.** If a held-out case leads to a fix, it moves to the tuning file and a new one takes its place.
