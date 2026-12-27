# Demo script

About 115 seconds. Every detail is made up.

## Before you record

1. Make a letter dated five days ago, so its due dates are still open:

   ```bash
   .venv/bin/python evals/letters.py letter.jpg
   ```

2. Make a scanned lease for the upload step:

   ```bash
   .venv/bin/python evals/uploads.py --lease lease.pdf
   ```

3. Start Nora, open <http://localhost:8000> and make the window wide enough to show the handbook beside the conversation.
4. Pick an appointment date about two weeks away. The script calls it **[DATE]**.
5. Close other tabs and notifications. Use made-up details only.

## Script

| Time | Do | Say |
| --- | --- | --- |
| 0:00 | Show the sign-in page. Press **Try the demo** | "Member handbooks are long, and the one line you need is hard to find. This is Nora. Ask her anything about it." |
| 0:08 | Press **See the proof on the page**, then point at the yellow line | "She answers in plain words, and shows me the exact line in the handbook." |
| 0:17 | Press **New chat**, then **Fight a denial letter** and choose `letter.jpg` | "A new chat, for a new problem. Here is a denial letter. Nora reads it and works out when I must act." |
| 0:28 | Point at the due dates, then press **60-day rule, page 44** | "The dates come from code, not from AI. And here is the line in the handbook that proves it." |
| 0:38 | Type **Help me fight this** | "Now I ask for help. This is an agent, built with LangGraph: it decides its own steps, and I can see them." |
| 0:48 | Wait for the card, then press **Yes, draft it** | "It stops before writing anything. Is this the right date, and the right service? Yes." |
| 1:00 | Scroll to the draft | "My appeal letter. I check it and send it myself. Nora never does." |
| 1:06 | Press **New chat**. Type **I have a doctor's appointment on [DATE]. Do I need a referral to see a specialist?** | "Next, a simple question." |
| 1:14 | Point at the **Heads-up** | "I didn't ask about rides. Nora noticed the appointment and told me when to book one." |
| 1:22 | Type **Does my plan cover acupuncture?** | "And when the handbook doesn't say, she tells me, and doesn't guess. She can check official sites, but only if I ask." |
| 1:32 | Press **New chat**, then **Upload your own PDF** and choose `lease.pdf` | "She can read my own documents too. Here is a lease, and it is only a scan." |
| 1:40 | Type **What happens if I pay on the 8th?** | "Now she answers from my lease, never from the handbook." |
| 1:47 | Point at the yellow line in the lease | "Same rule as before: no claim without proof." |

## If something goes wrong

- Answers can take a few seconds and an appeal up to about 20. Cut the waiting in the edit.
- Wording changes a little each time. The dates and pages don't.
- The picture view is a good extra: open page 8, click the sample ID card and press **Ask Nora about this picture**.
- Voice is a good extra: press **Show a letter** and **Talk**, then say "Can you read this letter and help me write an appeal?" The Yes is still pressed on the screen.
- Reading the scan takes a few seconds for each page. Cut that wait too.
- A reminder is a good extra: press **Remind me** beside **File an appeal**, then **Save reminder**. Say: "The date goes in my own calendar, with nothing about my health in the title."
- Save the video outside this folder, or anywhere but Git, and put its link at the top of the README.
