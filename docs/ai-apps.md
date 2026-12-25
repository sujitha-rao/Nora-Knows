# Ask Nora from Claude or ChatGPT

Nora can answer other AI apps through the Model Context Protocol (MCP). The app starts her on your computer and gets three tools:

| Tool | What it does | Calls OpenAI |
| --- | --- | --- |
| `ask_handbook` | Answers one question, with the same checks as on the page. Returns the answer, its quotes and their pages, or says that the handbook has no answer | Yes |
| `read_handbook_page` | Returns one page as text | No |
| `appeal_due_dates` | Works out the due dates that follow from a letter's date | No |

They only read and calculate. Set Nora up first, as in the [README](../README.md#set-up). She doesn't need to be running.

In the examples, replace `/path/to/Nora-Knows` with your own folder.

## Claude Code

```bash
claude mcp add nora -- /path/to/Nora-Knows/.venv/bin/python -m nora.mcp_server
```

## Claude Desktop

Open **Settings**, **Developer**, **Edit Config**, and add this. Then restart Claude.

```json
{
  "mcpServers": {
    "nora": {
      "command": "/path/to/Nora-Knows/.venv/bin/python",
      "args": ["-m", "nora.mcp_server"]
    }
  }
}
```

## ChatGPT

ChatGPT on the web can't start a program on your computer. OpenAI's `tunnel-client` connects the two without opening a port. Follow [OpenAI's guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) to install it and create a tunnel, then run:

```bash
tunnel-client init --sample sample_mcp_stdio_local --profile nora --tunnel-id YOUR_TUNNEL_ID --mcp-command "/path/to/Nora-Knows/.venv/bin/python -m nora.mcp_server"
```

```bash
tunnel-client run --profile nora
```

In ChatGPT, add a custom MCP server under Plugins and choose **Tunnel** as the connection. This way has not been tried with Nora yet.

## Try it

Ask the app: "Use Nora to find out how many days I have to appeal a denial letter." It should answer 60 calendar days from the date on the letter, with page 44.

## Good to know

- Each question costs what a typed one does. The daily cap applies, but each app that starts Nora counts its own spending.
- The app sees your question and Nora's answer. Leave out names, member numbers and birth dates.
- The app writes its own reply from Nora's answer, so check the page number if something matters.
- If a tool says that Nora needs a key, add `OPENAI_API_KEY` to `.env` and restart the app.
