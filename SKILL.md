---
name: ai-wrapped
description: Make a Spotify-Wrapped-style Instagram story (1080x1920 PNG) of the user's AI coding year - prompts sent, total tokens, and the API-price dollar value of those tokens - from their local Claude Code and Codex logs. Use for "/ai-wrapped", "make my AI wrapped", "claude wrapped", "codex wrapped", "how much did my subscription give me".
---

# AI Wrapped

One command builds the image. Everything is read locally and read-only; nothing is uploaded.

## Steps

1. Get the user's first name for the card. Use it if you already know it; otherwise ask once.
2. Run (it can take a few minutes on big histories; run it in the background if your tool allows):

   ```bash
   python "<this skill's folder>/scripts/wrapped.py" --name "<FirstName>" --out ai-wrapped-story.png
   ```

   It prints one JSON line: `typed_prompts`, `subagent_prompts`, `prompts_shown` (their sum), `tokens`, `usd`,
   `first`, `last`, `files_skipped`, `image`.
3. Look at the PNG yourself before showing it. Check the numbers on the card match the JSON and nothing is cut off.
4. Give the user the image path and the three numbers. Say plainly:
   - the dollar figure is what the same tokens would cost at API list prices (from `ccusage`), not what they paid;
   - prompts include the ones their agents sent to sub-agents;
   - web chats (claude.ai, chatgpt.com) are not stored locally, so they are not counted.

## Needs

- Python 3.9+.
- Node.js (`npx`) for `ccusage`, which gives tokens and dollar value. Without it the card shows "—" for both; tell the user.
- Chrome, Edge or Chromium to render the image.
- Compressed Codex logs (`.jsonl.zst`) need Python 3.14+, or `pip install zstandard`, or the `zstd` command.
  If `files_skipped` is above 0, say so and offer that fix.

## Changing the look

The card is `assets/story.html` (plain HTML/CSS with `{{PLACEHOLDERS}}`) over `assets/bg.jpg`. Edit those and rerun.
