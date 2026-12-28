# Checks by hand

Two things no test here covers: a real phone, and a screen reader. Each takes about five minutes. Use the demo account and made-up letters only. There is a [made-up letter](images/sample-denial-letter.jpg) to use.

Write down the device, the browser and anything that went wrong. When both have passed, update the **Not tested yet** line in the [limitations](limitations.md).

## VoiceOver on a Mac

1. Start Nora and open <http://localhost:8000> in **Safari**, which also gives Safari its first test.
2. Press **Command + F5** to turn VoiceOver on. The same keys turn it off. On some Macs you also need to hold **Fn**.
3. Use only the keyboard. **Tab** moves between buttons, and **Control + Option + Right arrow** reads the next thing.

| Try this | It should |
| --- | --- |
| Tab to **Try the demo** and press Space | Read the button's name, then open the conversation |
| Move to the question box | Read "Your question" |
| Ask "How do I get a ride?" | Tell you that Nora is working, then let you reach the answer without hunting for it |
| Move to the small **1** in the answer | Read "Source 1", the page and the quote |
| Press Space on it | Open the handbook at that page |
| Move past the answer | Reach **Read aloud**, **Copy** and the follow-up questions, each with a clear name |
| Ask in Spanish: "¿Cuánto tiempo tengo para apelar?" | Read the answer with a Spanish voice, if your Mac has one |

## A real phone

The phone reaches Nora over your Wi-Fi, so others on it could too. Do this at home, not on public Wi-Fi, and stop Nora afterwards.

1. Find your Mac's address on the Wi-Fi. It looks like `192.168.1.20`.

   ```bash
   ipconfig getifaddr en0
   ```

2. Start a second copy, with that address in place of `192.168.1.20` and a code of your own, of at least 12 characters. Nora won't start without one, because others can reach her. If your Mac asks whether to accept incoming connections, allow it.

   ```bash
   NORA_ACCESS_CODE="your-own-long-code" NORA_ALLOWED_ORIGINS='["http://192.168.1.20:8010"]' .venv/bin/uvicorn nora.main:app --host 0.0.0.0 --port 8010
   ```

3. Open `http://192.168.1.20:8010` on the phone. When you are done, press **Control + C** in the Mac's window.

| Try this | It should |
| --- | --- |
| Sign in with the demo account and your code | Open the conversation, with nothing cut off at the sides |
| Ask "How do I get a ride?" | Keep the question box above the keyboard, and show the answer |
| Tap the small **1** in the answer | Open page 34 with the sentence highlighted, and a clear way back |
| Pinch and scroll the handbook | Stay readable |
| Press **Upload a letter** and add a photo of the made-up letter | Read it, and show the due dates |
| Turn the phone sideways | Still fit |
| Tap a phone number in an answer | Offer to call it. Cancel, don't call |

**Voice and the live camera won't work this way.** Phones allow the microphone and camera only over HTTPS or on `localhost`. To test them, use a copy hosted with HTTPS. On Android, you can also connect the phone by USB, open `chrome://inspect` in Chrome on the Mac, and forward port 8000 to `localhost:8000`.
