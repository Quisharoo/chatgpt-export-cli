# chatgpt export cli

A Python command-line tool that turns a ChatGPT export into local Markdown notes, one per conversation.

## use

Needs Python 3.9 or later. There are no runtime dependencies.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e .

chatgpt-export ~/Downloads/chatgpt-export.zip --output ChatGPT
```

The input is the export ZIP or the `conversations.json` inside it. With no input, it asks for the path. `--output` defaults to `ChatGPT`.

To run it without installing:

```sh
PYTHONPATH=src python3 -m chatgpt_export_cli_converter conversations.json --output ChatGPT
```

Each conversation becomes `[<conversation id>] <title>.md`, with YAML frontmatter for Obsidian:

```md
---
title: "My Conversation Title"
conversation_id: "abc123"
created: "2026-04-03 10:00:00"
source: "chatgpt-export-cli"
tags:
  - chatgpt
---

# My Conversation Title

## User 1

Question here.

## Assistant 2

Answer here.
```

Nothing leaves your machine. Broken inline citation markers from the export are removed.

## how it works

The output folder is the only state. Every filename starts with the conversation id, so a rerun reads the ids already in the folder and skips them. You can export again later and only new conversations are written; notes you have edited are never overwritten.

Each conversation is a tree of messages in the export: editing a prompt or regenerating a reply starts a new branch. The tool exports the branch you ended on, by walking back from the export's `current_node`. If an export has no `current_node`, it follows the first child from the root.

A conversation that can't be converted is skipped and named on stderr; the rest are still written, and the run ends with a count under `Errors`. A missing title becomes `Untitled Conversation` and a missing date leaves `created` empty.

## develop

```sh
python3 -m pip install -e . pytest && python3 -m pytest -q
```

The tests use synthetic conversations, so no real chat history is needed.

## license

MIT, see [LICENSE](LICENSE).
