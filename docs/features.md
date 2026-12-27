# What Nora can do

The short version is in the [README](../README.md).

## In pictures

![Clip: asking how to get a ride to the doctor](images/ask.gif)

These clips show the real app with made-up details. Only the waiting is cut short: most answers take a few seconds, and an appeal can take about 20.

| Numbered markers point to the exact lines | Charts that are pictures work too |
| --- | --- |
| ![An answer with numbered markers beside the highlighted handbook page](images/answer.png) | ![An answer about an 8 year old with that row of the screening chart highlighted](images/chart.png) |

Pictures in the handbook can be opened too. Click one to enlarge it, then ask Nora about it:

![The sample member ID card from page 8, enlarged, with a button to ask Nora about it](images/picture.png)

Show her a denial letter, and she works out the due dates and opens the rule behind them. Ask her to help fight it, and she stops for a yes before she drafts anything:

![Clip: Nora reads a made-up denial letter, shows two due dates and highlights the rule on page 44. Asked to help fight it, she asks the member to check the date and the denied service. After Yes, draft it, the appeal letter appears](images/letter.gif)

Mention an appointment, and she tells you what you didn't think to ask:

![An answer about specialists with a heads-up below it: call by January 8 to book a free ride](images/heads-up.png)

Sign in with the demo account (username `demo`, password `demo`), or press **Try the demo**. The first page asks what you want to ask about, the handbook or a PDF of your own, and signing in is the same for both. Please don't type a real Aetna password: this is not Aetna's website.

She can also answer from a PDF of your own, such as a lease, in a separate chat that never mixes with the handbook:

![Clip: someone chooses Upload your own PDF, uploads a made-up lease and asks about the rent and paying late. The answer has two numbered markers, and the same lines are highlighted in the lease beside it](images/upload.gif)

<img src="images/sign-in.png" alt="The Nora Knows sign-in page, which says who Nora is, with a choice between the Aetna handbook and a PDF of your own, a username, a password, a Try the demo button and a line saying it is not Aetna's website" width="600">



## What makes it different

- **One conversation, three ways in.** Typing, live voice and camera share the same history and the same answers. The camera turns off by itself once a letter is read, and when a call ends.
- **Every answer is checked.** Code confirms that each quote exists in the handbook, corrects the page number, and rejects phone numbers, dollar amounts and emails that nothing backs up. An answer that fails twice is withheld.
- **Each sentence is compared with its quote.** A second, smaller model reads both before you see the answer. If the handbook says something else, such as 60 days instead of 90, Nora must fix it or withhold it.
- **Keeping a service has a warning.** Whenever Nora says that a service can go on during an appeal or a hearing, she adds that the member may have to pay for it if they lose. Code adds it if the model forgets.
- **Proof beside each claim.** Small numbered markers open the page at the exact line. Highlights always belong to one answer, which is marked with a yellow line. They go when you ask something new, and a click on an older answer's number brings its highlights back.
- **From a denial letter to an appeal.** Nora reads the letter, from the camera, a photo or a PDF, works out the due dates and drafts the appeal, after the member confirms the date and the service. The member edits it and sends it.
- **She speaks up.** Mention an appointment, a new baby or a renewal letter, and Nora adds one useful thing from the handbook that you didn't ask about, with its page and date.
- **Dates don't get lost.** Save any due date to your own calendar, or keep it on your device for the next time you sign in.
- **She says when she doesn't know.** If the handbook has no answer, Nora says so. She can then check a few official websites, only if you ask, and shows you the exact words first.
- **Point at the page.** Click a sentence or a picture, or drag across any words, and ask what they mean, by typing or by voice. **Maximize** fills the window with the PDF when the print is small, and **Restore** or Esc brings the chat back.
- **Several chats at once.** ([Picture](images/chats.png)) Start a new chat without losing the old one. An answer still on its way lands in the chat that asked for it. Chats go when the tab closes, unless you choose to keep them on your device.
- **Fifteen languages.** Members can write in any language, or pick one for every answer, due date and warning. Quotes stay in the handbook's English, so they can be checked.
- **Your own PDF too.** Choose **Upload your own PDF** and ask about a lease, a report or a manual, even a scanned one, with the same quotes, highlights and checks. It is a chat of its own: the handbook is never used there, and your PDF is never used anywhere else.
- **Help first.** An emergency or a mention of suicide puts 911 and 988 on screen as buttons, even when it comes up by voice or in an appeal, and even when OpenAI can't be reached.
- **Other AI apps can ask her.** Claude or ChatGPT can put a question to Nora and get the same checked answer, with its quotes and pages. See [Ask Nora from Claude or ChatGPT](ai-apps.md).

## Try these

Type these, or press **Talk** and say them:

- "How do I get a ride to my doctor?"
- "My contact lenses cost $200. How much would I pay?"
- "What does the chart say about screenings for my 8 year old?"
- "¿Cuántos días tengo para apelar una carta de negación?"
- "My denial letter came last Tuesday. When is my appeal due?" Nora asks for the printed date instead of guessing.
- "I live in Atlanta, Georgia. Can I enroll?"
- "I have a doctor's appointment on January 12, 2027. Do I need a referral to see a specialist?" The answer comes with a heads-up about free rides.
- "Help me get ready for my appointment on January 12, 2027."
- "Does my plan cover acupuncture?" The handbook doesn't say, so Nora offers to check official websites.

Then show her a letter. Save this [made-up denial letter](images/sample-denial-letter.jpg) and choose **Upload a letter**, or hold it up to the camera. A letter can be a photo or a PDF of up to 12 pages and 20 MB, scans too. It is dated December 18, 2026, so its due dates will pass. For a copy dated five days ago, run:

```bash
.venv/bin/python evals/letters.py letter.jpg
```

Name it `letter.pdf` instead to get a PDF of five pages, with an older letter and a form behind the real one.

After that, ask "Can I keep my therapy while I appeal?", correct the date on the card, or say "Help me fight this".

To try a PDF of your own, choose **Upload your own PDF** before you sign in, or press **New chat** and choose it there. It can have up to 500 pages and 50 MB, and up to 20 of its pages can be scans, which take a little longer to read. A bar shows how far she is: 500 full pages take about half a minute. Of a very long PDF she reads the pages that fit your question best, and says how many. Don't use private records: the words, and pictures of any scanned or jumbled pages, go to OpenAI.

## Compared with general PDF chat tools

Checked on December 23, 2026 against the public pages of Adobe Acrobat AI Assistant, ChatPDF, SciSpace, Lumin, AskYourPDF and FlipLink.

| Feature | Nora |
| --- | --- |
| Clickable citations beside the PDF | Yes, down to the line, and code checks that each quote is real |
| Summaries | The whole handbook, or any section |
| Explain highlighted text, charts and pictures | Yes |
| Several chats | Yes, kept on the device only if you choose |
| Several languages and translation | 15 languages, plus any language a member types in |
| Find a word in the PDF | Yes, in the pictures too |
| Simpler or longer answers | Yes |
| Read aloud | Yes, with voices stored on the device |
| Copy, print or save a conversation | Yes |
| Drafting | An appeal letter, after checking the facts with you |
| Reminders | Calendar files for due dates and appointments |
| Web search | Only official Illinois sites, only when the handbook has no answer, and only if you ask |
| Talk by voice, or show a letter to the camera | Yes |
| Upload a letter for its due dates | Yes, as a photo or a PDF of up to 12 pages |
| Upload your own PDF | Yes, one per chat, up to 500 pages. Up to 20 of them can be scans |
| Compare two PDFs | No |
| Edit or sign the PDF | No. It is Aetna's document. |
| Share links, website widget | No. These need stored conversations or public hosting. |
