# Tests and accuracy

| What | Command | Calls OpenAI |
| --- | --- | --- |
| Unit, and integration through the whole server | `.venv/bin/pytest` | No |
| Frontend unit | `npm test` in `frontend/` | No |
| Browser, end to end | `npm run e2e` in `frontend/` | No |
| Answer and letter accuracy | `.venv/bin/python evals/run.py` | Yes |
| Accuracy on uploaded PDFs | `.venv/bin/python evals/uploads.py`, and again with `--size` for speed | Yes |
| Docker image | `scripts/check_image.sh` | No |
| Real voice and camera (macOS) | `npm run live-check` in `frontend/` | Yes |

## Accuracy

Results of the last full run on December 26, 2026. These are small samples, and answers vary a little from run to run. The [test report](test-report.md) has the same run on one page, with speed, cost and every failure.

| Suite | What it is | Code's checks | With the AI judge |
| --- | --- | --- | --- |
| `held_out` | 15 questions written before Nora was asked any of them, and never used for tuning | 15 of 15 | 15 of 15 |
| `proactive_held_out` | 9 heads-up and agent cases, kept apart in the same way | 8 of 9 | 8 of 9 |
| `questions` | 84 questions also used to tune the prompt, so this only shows that nothing broke | 84 of 84 | 84 of 84 |
| `unknown` | 12 questions a member could ask and the handbook doesn't answer, never used for tuning | 12 of 12 | 12 of 12 |
| `hard_uploads` | 29 questions about five hard PDFs, each asked again about a rough scan, never used for tuning | 53 of 58 | Not used |
| `uploads` | 31 questions about simpler PDFs, also used for tuning | 31 of 31 | Not used |
| `proactive` | 14 heads-up and agent cases used for tuning | 14 of 14 | 14 of 14 |
| `web` | 5 questions for official websites, also used for tuning | 5 of 5 | 5 of 5 |
| `letters` | 21 photos of made-up letters of seven kinds | 21 of 21 | 21 of 21 |
| `letter_pdfs` | 23 made-up letters as PDFs, run on December 27: one page, five pages with older papers behind, and crooked scans. One PDF holds two letters and one has hidden orders | 23 of 23 | Not used |
| `support` | 31 right sentences and their 31 wrong twins, for the check of each sentence. 24 of the 62 were never used for tuning | 61 of 62: 31 of 31 wrong ones caught, 30 of 31 right ones accepted | Not used |
| `judge` | 9 failures whose right ruling is known, to check the judge itself | 9 of 9 | Not used |
| `quote_judge` | 12 right sentences and their wrong twins, to check the judge of quotes | 20 of 24 | Not used |

The five misses in `hard_uploads` were right answers that the check words didn't expect: "7 nights or more" for "more than six nights", "$0" for "free" and "1st Saturday" for "first Saturday". They still count as misses. In `proactive_held_out`, Nora gave the advice after an emergency room visit in the answer itself, but not as a heads-up. In `support`, the small model caught all 31 wrong sentences and doubted 1 right one. A doubt costs a second try and rarely an answer.

An earlier run the same evening scored 14 of 15 on `held_out`, 82 of 84 on `questions`, 55 of 58 on `hard_uploads` and 9 of 9 on `proactive_held_out`. One of its misses was a real fault: when Nora knew only the date of a letter, she withheld "When is my appeal due?" about 1 time in 10. Told more plainly to quote the rule, she answered it 20 times out of 20, and then every suite was run again. To run one suite, add its name, such as `.venv/bin/python evals/run.py held_out`.

**Citations, "I don't know" and tables, each on its own.** One score can hide that an assistant guesses, or cites the wrong page. Code settles all four of these:

| | Handbook, never tuned on | Handbook, tuned on | Hard PDFs and scans, never tuned on | Simpler PDFs, tuned on |
| --- | --- | --- | --- | --- |
| Cited an expected page | 13 of 13 | 61 of 61 | 48 of 48 | 24 of 24 |
| Said so when there was no answer | 12 of 12 | 1 of 1 | 10 of 10 | 4 of 4 |
| Said there was no answer when there was one | 0 of 14 | 1 of 81 | 0 of 48 | 0 of 25 |
| Got a question about a table right | None asked | 6 of 6 | 27 of 32 | 6 of 6 |

The five table misses are the same five as above. The one in the third row told someone in Georgia that this is an Illinois plan, which was the right answer.

**Do the quotes back the whole answer? An AI's opinion.** Code proves that a quote is real, not that it is enough. So the judge model reads each answer beside its quotes and their pages. It agreed on 12 of 14 handbook answers and 48 of 48 about hard PDFs. The two it doubted are in the test report: it wanted the page to say that lupus is a chronic condition, and it wasn't told today's date. Tried on 24 sentences whose right ruling is known, it caught all 12 wrong ones but also doubted 4 right ones, so it is stricter than it should be.

**What answers leave out.** `evals/completeness.py` asks 42 more questions, written with 72 facts that a member must not miss, such as a deadline, a cost or a condition. Half were kept apart until the prompt was final. Each half was asked three times, before and after Nora was told to check the lines around each quote:

| | Facts missed before | Facts missed after | Words in an answer |
| --- | --- | --- | --- |
| 21 questions kept apart | 14 of 99 | 3 of 99 | 38, then 46 |
| 21 questions used for tuning | 10 of 117 | 1 of 113 | 39, then 45 |

The 3 misses are one fact, three times: that a child's checkup is free. Sentences nobody needed went from 4 to 7 in the first half, all 7 in that same answer. An AI model does the grading, so take these as close estimates. One tuning question became an agent job once, which is why its total is lower.

Over 99 questions, half the answers came within 3.5 seconds and 95% within 8.8, for a little over half a cent each. The check of each sentence starts while the rest of the reply is still arriving, which saves about half a second. Jobs take longer, up to about 20 seconds, because the agent makes several calls.

An earlier run on December 24 in Arize Phoenix, with the miss first:

![The main questions in Phoenix. The first case shows code check: fail, and AI judge: acceptable. The averages are 0.98 for the code check and 1.00 for the judge](images/phoenix-evals.png)

The judge's average covers only the cases that failed the code's check. [Observability](observability.md) shows how an appeal, an answer and a web search look step by step.

**Uploaded PDFs.** The `uploads` suite asks about a lease, a report in two columns, a guide with tables, and one with hidden orders to the AI, as text and as a scan. The `hard_uploads` suite asks about a newsletter in three columns, a price list over three pages, a policy with footnotes, a menu of classes without lines between its cells, and a page whose two columns are stored in the wrong order. Each is then turned into a scan that is crooked, grey and noisy, and asked about again: 26 of 29 were right from the PDF and 27 of 29 from the scan. All of them are made up, so real documents will be harder. `.venv/bin/python evals/uploads.py` runs both. After the changes of December 27 below, 28 of 29 were right from the PDF and 27 of 29 from the scan.

### Very long PDFs

A PDF of more than about 100,000 tokens isn't read whole for each question. Nora first finds the pages that fit the question, by its words and by its meaning. The risk is a page she misses, so `evals/long_pdfs.py` measures that. It makes up a county's guide of 496 pages about 124 services, such as "ice rink permit" and "ice rink license", with nearly the same words on each page. It also hides the real handbook among the guide's pages. On December 27, 2026:

| Question | Result |
| --- | --- |
| Is the right page of the guide among those read? Asked in other words than the guide uses, some in Spanish and Russian | 95 of 95 |
| Is the right page of the hidden handbook among them? | 64 of 64, one of them only on the second look |
| Answers that the guide has | 63 of 63 right, with the right page |
| Questions the guide can't answer, most of them answered there for a similar service | 20 of 20 said so |

The first 44 of those answers came from a first look twice as large as today's. The guide is made up and very regular, so a real document will be harder. A question about everything in the PDF, such as "which permit is the cheapest?", is answered from the pages she read, and she says that other pages may have more. The page also shows how many she read.

### Nora's reader beside Docling

[Docling](https://github.com/docling-project/docling) is a well-known open tool that finds columns and tables with models of its own. `evals/readers.py` draws five hard PDFs, gives both readers the same files, and counts the sentences and table rows that come out whole, with every word and cell in order. No AI does the counting. On December 26, 2026, with Docling 2.159.2 on its usual settings, without a graphics chip:

| Hard PDF | Nora | Docling | Nora, rough scan | Docling, rough scan |
| --- | --- | --- | --- | --- |
| Newsletter in three columns, sentences | 16 of 16 | 16 of 16 | 16 of 16 | 15 of 16 |
| Price list over three pages, rows | 80 of 80 | 80 of 80 | 80 of 80 | 80 of 80 |
| Policy with footnotes, sentences | 6 of 6 | 6 of 6 | 6 of 6 | 6 of 6 |
| The same policy's table, rows | 10 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |
| Menu of classes, cells of several lines and no borders, rows | **0 of 5** | 5 of 5 | 5 of 5 | 5 of 5 |
| Two columns stored in the wrong order, sentences | **0 of 12** | 12 of 12 | 12 of 12 | 12 of 12 |

This table shows each reader on its own, without OpenAI. Docling is better on the last two: there, Nora's reader mixes the lines of neighboring cells and columns.

Since December 27 Nora notices such pages and reads them again from a drawing, as she does with scans. She uses that reading only if it has exactly the words and numbers that the PDF itself has, so the model can put them in order but can't change one. On the last two layouts and four more like them, every row and sentence then came out whole, 53 of 53, for about a cent a page. She noticed all five jumbled pages among them, and none in the handbook's 63 pages.

Docling isn't part of Nora. It brings over a gigabyte of packages and models, and it was tried in place of her reader on those six PDFs before this change, with 26 questions asked twice. It led to 47 right answers of 52, and Nora's reader to 52: Docling put two columns of offices together, so nobody could tell which phone number was whose.

### How the tests are marked

**The AI judge.** When a check fails, a second model compares the answer with the expected answer and the handbook, and rules it a real mistake, acceptable wording or a bad test, with a reason. It can never excuse a wrong date, amount, phone number or quote, because code has the last word on those. The two scores are printed separately.

**Keeping it fair.** If a held-out case leads to a fix, it moves to the tuning file and a new one takes its place.
