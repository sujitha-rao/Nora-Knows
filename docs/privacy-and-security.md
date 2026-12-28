# Privacy and security

Nora is a demo. Use made-up letters. Handling real members' health information would need a HIPAA review and agreements with OpenAI and the host. For people in the EU or UK, it would also need a GDPR legal basis, a privacy notice and a data processing agreement. This project does not claim compliance with either law.

## What happens to data

| Data | Nora's server | OpenAI |
| --- | --- | --- |
| Questions and answers | Not stored or logged | Sent with `store: false` |
| Comparing an answer with its quotes | Not stored or logged | The answer, its handbook pages, and the dates and letter facts it used are sent once more with `store: false` |
| Questions from Claude or ChatGPT, if you connect one | Not stored or logged | As above. That app also sees the question and the answer, and its own privacy terms apply |
| A letter that is a PDF | Held in memory, never written to disk. A picture of each page is drawn, read once and dropped, and so is the PDF | The pictures are sent once with `store: false`. Never the PDF itself |
| Letter photos | Held in memory, never written to disk, stripped of hidden data such as location, then dropped | Sent with `store: false` |
| An uploaded PDF | The file is dropped as soon as it is read. Only its text is kept, in memory, for the browser that sent it. It is deleted on sign-out, when its chat is deleted, after an hour without a question, or when Nora restarts. Its name is never sent, and its words are never logged or traced, even with `NORA_TRACE_CONTENT` on | The whole text is sent with each question, with `store: false`. It is reused from OpenAI's prompt cache for about 30 minutes. A very long PDF is sent once in full, to describe its meaning in numbers for the search, and after that only the pages that fit a question are sent |
| Scanned or jumbled pages of an uploaded PDF | A picture of each is drawn in memory, read once and dropped. Its words are then kept like the rest of the text | The picture is sent once with `store: false`. After that, only the words are sent |
| A chat about an uploaded PDF | Never stored, and never kept on the device | The last ten messages are sent with each question |
| Reason for an appeal | Not stored or logged | Sent with `store: false`. Name, member ID and phone are left as blanks and never asked for |
| Appeal letter after editing | Never sent back | Never sent |
| Reading aloud | Never passes through it | Not used. The browser speaks with voices stored on the device |
| Username and password | Checked on Nora's server. The file holds names, a random id and salted scrypt hashes, readable only by its owner. Neither is ever logged or traced | Never sent |
| Signing in | A random session cookie for 12 hours, held in memory. Scripts can't read it, and it names nobody | Never sent |
| A job waiting for a yes | Held in memory for 15 minutes, tied to that sign-in. The browser gets only a random id | Each step is sent with `store: false`. LangGraph's tracing to LangSmith is off, whatever the computer's settings say, and a test proves it |
| Checking official websites | The words are not stored or logged | Only the words the member approved are sent. Not the conversation, letter or highlight |
| Calendar reminders | Never passes through it | Never sent. The file is made in the browser |
| Dates saved on a device | Never sent to it | Never sent. The browser keeps only the kind of date and the day, under the person's random id |
| Voice and camera | Never passes through it | Streamed straight from the browser, with recording off |
| Traces, if switched on | Timings, token counts and outcomes, kept on this computer for about a week. No words or photos unless `NORA_TRACE_CONTENT` is on, which is only for made-up data. See [observability](observability.md) | Not used |
| Conversation | Never stored. Each chat lives in the browser tab and is gone on reload, on **Sign out**, or when it is deleted | The last ten messages, and what the latest letter says, are sent with each question |
| Chats kept on a device | Never sent to it. Off until the member turns on **Keep chats on this device**, and not offered on the demo account. The browser then keeps up to 30 chats for 30 days, under the person's random id. Photos aren't kept | Never sent, except the last ten messages of a chat when it is continued |

OpenAI says it doesn't train on API data by default. It may keep abuse-monitoring logs for up to 30 days. See [OpenAI's data controls](https://developers.openai.com/api/docs/guides/your-data).

## Protections

- The API key stays on the server. The browser gets only a WebRTC answer.
- A live session's prompts, model and tools are fixed by the server, and the browser may send only four event types.
- Text in the handbook, letters and messages is treated as information, not instructions. Tools can only look things up, calculate or draft.
- Model text is shown as plain text, never as HTML, under a strict content security policy.
- A photo of a letter is limited to 8 MB. It is re-encoded, and refused unless it is a JPEG, PNG or WebP. Any upload is cut off as soon as it passes the largest size allowed.
- A letter that is a PDF is limited to 20 MB and 12 pages. It is opened in the same separate process as other PDFs, with the same time limits, and only drawings of its pages come out. White, very pale and tiny print is wiped from them first, so it can't give hidden orders.
- An uploaded PDF is limited to 50 MB, 500 pages and 2 million characters. It is read in a separate process that isn't given the API key, two at a time. The process is stopped if one page takes 20 seconds, or all of them two minutes. On Linux it also has a memory limit. Tests feed it files made for the two known flaws below, and check that it is stopped and that the next PDF is still read.
- **Uploads of PDFs, letters too, are off on a hosted copy** unless its owner sets `NORA_UPLOADS=true`. [Operations](operations.md#deploy) has a locked-down way to run the container, for when they do.
- Text in an uploaded PDF can't give Nora orders. It sits between random marks it can't guess, print under 4 points or off the page is dropped, and the answer has no tools to misuse. Links and phone numbers from it can't be tapped.
- Scanned pages get the same care. A jumbled page is read again the same way, and that reading is used only if it has exactly the PDF's own words, so it can't add any. Very small and very pale print is wiped from the picture before the model sees it, the model that copies the words has no tools and never sees a question, and what it copies is checked, marked and treated like any other text of the PDF.
- An uploaded PDF can be reached only from the sign-in that sent it. Someone else gets the same reply as for one that doesn't exist.
- Uploads are limited to 10 an hour, may use at most half of the daily cap, and are refused by the server for the public demo account on a hosted copy.
- Questions, letters and live sessions are rate-limited, and a daily cap limits total spending ($5 unless changed).
- When someone may be in danger, the page adds buttons for 911 and 988 itself, whatever the model wrote. The model spots the danger. If it can't be reached, a list of phrases in 15 languages does, and every unanswered question shows both buttons anyway. An appeal letter never includes those words.

- With `NORA_ACCESS_CODE` set, the server refuses every request except the version check and signing in or out. The code is compared in constant time and tries are limited. Signing out ends any call and clears the conversation.
- The sign-in page has Nora's own look and says it is not Aetna's website, so nobody is led to type a real plan password.
- An unknown name and a wrong password get the same reply in about the same time. Tries are limited for each visitor and each name. Passwords are never passed on a command line.
- A copy that others can reach does not start while the public demo account is open without an access code, and it wants passwords of at least 12 characters.
- GitHub searches every commit for keys and passwords on each pull request.
- One person can't see another's saved dates in the app, or go on with their waiting job. Saving isn't offered on the shared demo account. Dates are dropped a week after they pass. Signing out offers to delete saved dates and chats, and turning off **Keep chats on this device** deletes the chats at once.
- The agent's tools can only look up, calculate and draft. The date and service to appeal come from the server's own record, not from the browser, and one yes can draft only once.
- Other AI apps get three tools that only read or calculate. The app starts Nora on the same computer, so no port is opened. They can't see conversations, letters, saved dates or accounts.
- A web search refuses numbers, email addresses, names it doesn't know from the handbook, health conditions, and anything about appeals. Only pages of the plan's Illinois site, HFS and ABE are kept, and text on them is information, not instructions.
- A reminder is called "Nora reminder" unless the member changes it, because others may see their calendar.
- A letter that asks for money gets a scam warning, and phone numbers read from letters can't be tapped.

## Known gaps

- Anyone with the access code, or an account, can spend the key's credit up to the daily cap. The cap is held in memory, so a restart resets it.
- Nora knows that she is hosted only from her settings or the Docker image. A copy put online in another way, without `NORA_HOSTED=true` or its web address, would still open the demo account to everyone.
- The quote check proves that a quote is real. Whether the sentence reads it correctly is judged by a small model, which can be wrong. If it can't answer, even on a second try, a risky answer gives way to the handbook's own words, and any other answer comes with a notice.
- An AI app that asks Nora writes its own reply from her answer, and could change it. Nora can't check that.
- The check on a web search's words can miss an unusual name or illness, which is why the member sees them first. OpenAI's model runs the search itself. If it used other words, Nora throws the result away, but they have already been searched.
- Dates and chats saved on a device aren't encrypted. Someone who can use that browser could find them without signing in.
- There is no password reset and no second step at sign-in.
- Hidden orders in an uploaded PDF are tested with made-up examples only. A new trick could still change how an answer is worded. The worst it could reach is that person's own chat about that PDF.
- White text, or text behind a picture, is still read, though a person can't see it. In a scan, tiny print packed into a solid block could still get past the wipe.
- A quote from a scan is checked against the words a model copied from the picture, not against the picture itself. If it misread a number, the quote has the same mistake. The page is shown beside the answer, so the person can compare.
- The library that reads PDFs, `pdfminer.six`, has two known flaws without a fixed release: [CVE-2026-148942](https://www.cve.org/CVERecord?id=CVE-2026-148942), where a file that points at itself is read forever, and [CVE-2026-152864](https://www.cve.org/CVERecord?id=CVE-2026-152864), where a small packed file takes very long to unpack. Checked on December 26, 2026. Both waste time and can't take data by themselves. The separate process, its limits and hosted copies without uploads are there to contain them.
- That process has no key, but it isn't cut off from the network. Scanned pages are drawn there by PDFium, the PDF engine of Chrome. It is written in C++, where a new flaw could do more harm than a slow file.
- Someone may upload private records despite the warning. Nora can't tell.
- Spoken answers can paraphrase. The checked wording and dates are on screen.
