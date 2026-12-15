# chatgpt export cli

A Python command-line tool that turns a ChatGPT export into local Markdown notes, one per conversation.

## Run

Use Python 3.9 or later. Run these commands from the repository root with your own ZIP path.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e .
chatgpt-export ~/Downloads/chatgpt-export.zip --output ChatGPT
```

Reruns skip conversation IDs already present in filenames like `[abc123] Notes.md`.
Use a fresh output directory to include updates to those conversations.

Run `chatgpt-export --help` for input formats and options.

## Test

Use the same virtual environment.

```sh
python3 -m pip install pytest
python3 -m pytest -q
```

## license

MIT, see [LICENSE](LICENSE).
