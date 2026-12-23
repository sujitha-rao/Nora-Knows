# Privacy and security

Nora is a demo. Use made-up letters. Handling real members' health information would need a HIPAA review and agreements with OpenAI and the host. For people in the EU or UK, it would also need a GDPR legal basis, a privacy notice and a data processing agreement. This project does not claim compliance with either law.

## What happens to data

| Data | Nora's server | OpenAI |
| --- | --- | --- |
| Questions and answers | Not stored or logged | Sent with `store: false` |
| Letter photos | Held in memory, stripped of hidden data such as location, then dropped | Sent with `store: false` |
| Reason for an appeal | Not stored or logged | Sent with `store: false`. Name, member ID and phone are left as blanks and never asked for |
| Appeal letter after editing | Never sent back | Never sent |
| Reading aloud | Never passes through it | Not used. The browser speaks with voices stored on the device |
| Voice and camera | Never passes through it | Streamed straight from the browser, with recording off |
| Conversation | Lives in the browser tab and is gone on reload | Recent turns are sent with each question |

OpenAI says it doesn't train on API data by default. It may keep abuse-monitoring logs for up to 30 days. See [OpenAI's data controls](https://developers.openai.com/api/docs/guides/your-data).

## Protections

- The API key stays on the server. The browser gets only a WebRTC answer.
- A live session's prompts, model and tools are fixed by the server, and the browser may send only four event types.
- Text in the handbook, letters and messages is treated as information, not instructions. Tools can only look things up.
- Model text is shown as plain text, never as HTML, under a strict content security policy.
- Uploads are limited to 8 MB, re-encoded, and refused unless they are JPEG, PNG or WebP.
- Questions, letters and live sessions are rate-limited.

## Known gaps

- There is no sign-in, so anyone who can reach the site can spend the key's credit up to the rate limits.
- The quote check proves that a quote is real, not that the answer reads it correctly.
- Spoken answers can paraphrase. The checked wording and dates are on screen.
