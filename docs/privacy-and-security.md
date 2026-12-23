# Privacy and security

Nora is a demo. Use made-up letters. Handling real members' health information would need a HIPAA review and agreements with OpenAI and the host. For people in the EU or UK, it would also need a GDPR legal basis, a privacy notice and a data processing agreement. This project does not claim compliance with either law.

## What happens to data

| Data | Nora's server | OpenAI |
| --- | --- | --- |
| Questions and answers | Not stored or logged | Sent with `store: false` |
| Letter photos | Held in memory, never written to disk, stripped of hidden data such as location, then dropped | Sent with `store: false` |
| Reason for an appeal | Not stored or logged | Sent with `store: false`. Name, member ID and phone are left as blanks and never asked for |
| Appeal letter after editing | Never sent back | Never sent |
| Reading aloud | Never passes through it | Not used. The browser speaks with voices stored on the device |
| Signing in | A random session cookie for 12 hours, held in memory. Scripts can't read it, and it names nobody. No member ID, email or password is asked for | Never sent |
| Voice and camera | Never passes through it | Streamed straight from the browser, with recording off |
| Traces, if switched on | Timings, token counts and outcomes, kept on this computer for about a week. No words or photos unless `NORA_TRACE_CONTENT` is on, which is only for made-up data. See [observability](observability.md) | Not used |
| Conversation | Lives in the browser tab and is gone on reload or with **New conversation** or **Sign out** | The last ten messages, and what the latest letter says, are sent with each question |

OpenAI says it doesn't train on API data by default. It may keep abuse-monitoring logs for up to 30 days. See [OpenAI's data controls](https://developers.openai.com/api/docs/guides/your-data).

## Protections

- The API key stays on the server. The browser gets only a WebRTC answer.
- A live session's prompts, model and tools are fixed by the server, and the browser may send only four event types.
- Text in the handbook, letters and messages is treated as information, not instructions. Tools can only look things up.
- Model text is shown as plain text, never as HTML, under a strict content security policy.
- Uploads are limited to 8 MB and cut off as soon as they pass it. They are re-encoded, and refused unless they are JPEG, PNG or WebP.
- Questions, letters and live sessions are rate-limited, and a daily cap limits total spending ($5 unless changed).
- When someone may be in danger, the page adds buttons for 911 and 988 itself, whatever the model wrote. The model spots the danger. If it can't be reached, a list of phrases in 15 languages does, and every unanswered question shows both buttons anyway. An appeal letter never includes those words.

- With `NORA_ACCESS_CODE` set, the server refuses every request except the version check and signing in or out. The code is compared in constant time and tries are limited. Signing out ends any call and clears the conversation.
- The sign-in page has Nora's own look and says it is not Aetna's website, so nobody is led to type a real plan password.
- A letter that asks for money gets a scam warning, and phone numbers read from letters can't be tapped.

## Known gaps

- Without an access code, anyone who can reach the site can spend the key's credit up to the daily cap. The cap is held in memory, so a restart resets it.
- The quote check proves that a quote is real, not that the answer reads it correctly.
- Spoken answers can paraphrase. The checked wording and dates are on screen.
