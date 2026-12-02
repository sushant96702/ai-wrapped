# AI Wrapped

A Claude Code skill that turns your local Claude Code + Codex history into a Spotify-Wrapped-style
Instagram story (1080×1920 PNG): prompts sent, total tokens, and what those tokens would cost at API prices.

Everything is read locally. Nothing is uploaded.

## Install

```bash
git clone https://github.com/sushant96702/ai-wrapped ~/.claude/skills/ai-wrapped
```

Then open Claude Code and type `/ai-wrapped` (or "make my AI wrapped").

## Needs

Python 3.9+, Node.js (for `ccusage`), and Chrome/Edge/Chromium. See `SKILL.md` for details.

## Run it without Claude

```bash
python ~/.claude/skills/ai-wrapped/scripts/wrapped.py --name YourName
```
