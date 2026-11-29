# Agent skills

Skills that give an AI agent (Claude Code, or any agent that reads `SKILL.md`) a live view of what's
trending in tech and AI. Both are free to use from this repository.

| Skill | Where the news comes from | Best for |
| --- | --- | --- |
| [`surfaced-tech-pool`](surfaced-tech-pool/) | The Surfaced pool: ~300 sources, collected every hour, already merged and ranked | The deepest coverage, with history going back 30 days |
| [`tech-trend-radar`](tech-trend-radar/) | ~40 public feeds, Google News and Hacker News, read live each time you ask | Working fully on its own, with no service in between |

Both answer the same kinds of questions:

- "What's trending in AI today?"
- "What did NVIDIA do this week?"
- "How big is this story, and who reported it first?"
- "What's taking off right now?" and "Anything new since this morning?"
- "Give me a CSV of this week's AI news."

Both handle English and Turkish news, need no API key or account, and only make read-only requests.

## surfaced-tech-pool

Reads the public Surfaced JSON API at `surfaced.com.tr`. Stories from ~300 sources are already merged and
ranked, so answers are fast and outlet counts are high. The script is
[`scripts/surfaced.py`](surfaced-tech-pool/scripts/surfaced.py) (Python 3, standard library only), and the
API is described in [`reference/api.md`](surfaced-tech-pool/reference/api.md).

## tech-trend-radar

Reads company newsrooms (OpenAI, Google, DeepMind, NVIDIA, Microsoft, Apple, Meta, AWS…), tech media,
Techmeme, Product Hunt, Google News and Hacker News directly, then merges and ranks the stories itself. It
takes about 5 seconds a run. The script is [`scripts/radar.py`](tech-trend-radar/scripts/radar.py)
(Python 3.9+, standard library only). The sources are in
[`reference/sources.json`](tech-trend-radar/reference/sources.json), so you can add your own feeds.
Agents that can't run scripts can follow [`reference/sources.md`](tech-trend-radar/reference/sources.md).

This skill is also listed on the Agensi skills marketplace.

## Install

Copy a skill's folder into your skills directory:

```bash
# macOS / Linux
cp -r skills/tech-trend-radar ~/.claude/skills/
cp -r skills/surfaced-tech-pool ~/.claude/skills/
```

```powershell
# Windows
Copy-Item -Recurse skills\tech-trend-radar "$HOME\.claude\skills\"
Copy-Item -Recurse skills\surfaced-tech-pool "$HOME\.claude\skills\"
```

Then ask your agent "what's trending in AI today?". You can also run a script yourself:

```bash
python skills/tech-trend-radar/scripts/radar.py trending --category AI
```

## Content

Headlines and excerpts belong to their publishers. The skills report what outlets say, credited and linked,
and never fill gaps from memory.
