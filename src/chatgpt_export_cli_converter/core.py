"""Core conversion logic."""

from __future__ import annotations

import json
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set


def extract_messages(mapping: Optional[Dict], current_node: Optional[str] = None) -> List[Dict[str, str]]:
    """Flatten the message chain the user ended on from a ChatGPT export mapping.

    The export stores each conversation as a tree: editing a prompt or
    regenerating a reply adds a sibling branch. ``current_node`` is the last
    message the user saw, so walking parents back from it gives that branch.
    Without it, the first child is followed from the root.
    """
    if not isinstance(mapping, dict) or not mapping:
        return []

    messages: List[Dict[str, str]] = []
    for node_id in _branch_ids(mapping, current_node):
        message = mapping.get(node_id, {}).get("message") or {}
        if message.get("content"):
            text = _extract_text_content(message.get("content"))
            if text.strip():
                messages.append(
                    {
                        "author": (message.get("author") or {}).get("role", "unknown"),
                        "content": text.strip(),
                    }
                )

    return messages


def _branch_ids(mapping: Dict, current_node: Optional[str]) -> List[str]:
    if current_node in mapping:
        path: List[str] = []
        node_id: Optional[str] = current_node
        while node_id in mapping and node_id not in path:
            path.append(node_id)
            node_id = mapping[node_id].get("parent")
        return list(reversed(path))

    path = []
    node_id = _find_root_message(mapping)
    while node_id and node_id not in path:
        path.append(node_id)
        children = mapping.get(node_id, {}).get("children") or []
        node_id = children[0] if children else None
    return path


_PRIVATE_USE = "[\ue000-\uf8ff]"
_TURN_REF = r"turn\d+(?:search|news)\d+"


def clean_citation_artifacts(content: str) -> str:
    """Remove broken inline citation artifacts emitted in some ChatGPT exports.

    Citations arrive as ``\ue200cite\ue202turn0search3\ue201`` or
    ``\ue200navlist\ue202Title\ue202turn0news1\ue201``. The keyword must sit
    inside the private-use markers, or directly before a reference, so the
    word "cite" in ordinary prose is kept.
    """
    cleaned = re.sub(
        rf"(?:{_PRIVATE_USE}+(?:cite|navlist){_PRIVATE_USE}.*?|(?:cite|navlist)(?={_TURN_REF})){_TURN_REF}{_PRIVATE_USE}*\.?",
        "",
        content,
    )
    cleaned = re.sub(rf"{_TURN_REF}{_PRIVATE_USE}*\.?", "", cleaned)
    return re.sub(rf"{_PRIVATE_USE}+", "", cleaned)


def convert_conversation_to_markdown(conversation: Dict) -> str:
    """Convert a single ChatGPT conversation to Markdown."""
    created_at = _create_time(conversation)
    created = datetime.fromtimestamp(created_at).strftime("%Y-%m-%d %H:%M:%S") if created_at is not None else ""
    title = clean_citation_artifacts(_title(conversation))
    conversation_id = conversation.get("id") or "unknown"
    messages = extract_messages(conversation.get("mapping"), conversation.get("current_node"))

    lines = [
        "---",
        f'title: "{_escape_yaml_string(title)}"',
        f'conversation_id: "{_escape_yaml_string(conversation_id)}"',
        f'created: "{created}"',
        'source: "chatgpt-export-cli"',
        "tags:",
        "  - chatgpt",
        "---",
        "",
        f"# {title}",
        "",
    ]

    for index, message in enumerate(messages, start=1):
        author = "User" if message["author"] == "user" else "Assistant"
        lines.append(f"## {author} {index}")
        lines.append("")
        lines.append(clean_citation_artifacts(message["content"]))
        lines.append("")

    return "\n".join(lines)


def generate_filename(conversation: Dict, existing_filenames: Optional[Sequence[str]] = None) -> str:
    """Generate a stable, readable filename."""
    existing_filenames = existing_filenames or []
    title = _clean_filename(_title(conversation)) or "Conversation"
    conversation_id = conversation.get("id") or "unknown"
    filename = f"[{conversation_id}] {title}.md"

    counter = 2
    while filename in existing_filenames:
        filename = f"[{conversation_id}] {title} ({counter}).md"
        counter += 1

    return filename


def get_existing_conversation_ids(output_dir: Path) -> Set[str]:
    """Read IDs already present in the output directory."""
    existing_ids = set()
    if not output_dir.exists():
        return existing_ids

    for file_path in output_dir.glob("*.md"):
        stem = file_path.stem
        if stem.startswith("[") and "] " in stem:
            existing_ids.add(stem[1:].split("]", 1)[0])

    return existing_ids


def load_conversations(input_path: Path) -> List[Dict]:
    """Load ChatGPT conversations from JSON or ZIP."""
    if not input_path.exists():
        raise FileNotFoundError(f"{input_path} not found")

    if input_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(input_path, "r") as archive:
            member = next((name for name in archive.namelist() if Path(name).name == "conversations.json"), None)
            if not member:
                raise FileNotFoundError(f"No conversations.json found inside {input_path.name}")
            with archive.open(member, "r") as handle:
                data = json.loads(handle.read().decode("utf-8"))
    else:
        data = json.loads(input_path.read_text(encoding="utf-8"))

    if not isinstance(data, list):
        raise ValueError("Expected a list of conversations")
    return [item for item in data if isinstance(item, dict)]


def process_conversations(conversations: Iterable[Dict], processed_ids: Optional[Set[str]] = None) -> Dict:
    """Convert conversations into in-memory file records.

    A conversation that cannot be converted is counted in ``errors``, listed
    in ``failures`` and skipped; the rest are still converted.
    """
    processed_ids = set(processed_ids or set())
    results = {"processed": 0, "skipped": 0, "errors": 0, "files": [], "failures": []}
    used_filenames: List[str] = []

    valid = [conversation for conversation in conversations if isinstance(conversation, dict)]
    for conversation in sorted(valid, key=lambda item: _create_time(item) or 0):
        conversation_id = conversation.get("id")
        if not conversation_id:
            results["errors"] += 1
            results["failures"].append({"conversation_id": None, "error": "missing conversation id"})
            continue

        if conversation_id in processed_ids:
            results["skipped"] += 1
            continue

        try:
            record = {
                "filename": generate_filename(conversation, used_filenames),
                "content": convert_conversation_to_markdown(conversation),
                "title": _title(conversation),
                "conversation_id": conversation_id,
            }
        except Exception as exc:  # one malformed conversation must not stop the export
            results["errors"] += 1
            results["failures"].append({"conversation_id": conversation_id, "error": f"{type(exc).__name__}: {exc}"})
            continue

        results["files"].append(record)
        used_filenames.append(record["filename"])
        processed_ids.add(conversation_id)
        results["processed"] += 1

    return results


def write_markdown_files(results: Dict, output_dir: Path) -> List[Path]:
    """Write converted markdown files to disk."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for file_data in results["files"]:
        path = output_dir / file_data["filename"]
        path.write_text(file_data["content"], encoding="utf-8")
        written.append(path)
    return written


def _title(conversation: Dict) -> str:
    title = conversation.get("title")
    return str(title) if title else "Untitled Conversation"


def _create_time(conversation: Dict) -> Optional[float]:
    value = conversation.get("create_time")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _find_root_message(mapping: Dict) -> Optional[str]:
    for message_id, node in mapping.items():
        if node.get("parent") is None and (node.get("message") or node.get("children")):
            return message_id
    for message_id, node in mapping.items():
        if (node.get("message") or {}).get("content"):
            return message_id
    return None


def _extract_text_content(content: object) -> str:
    if isinstance(content, dict):
        parts = content.get("parts", [])
        if isinstance(parts, list):
            return "".join(part for part in parts if isinstance(part, str))
        return ""
    if isinstance(content, str):
        return content
    return ""


def _clean_filename(text: str) -> str:
    text = re.sub(r'[<>:"/\\|?*]', "", text)
    text = re.sub(r"[^\w\s.-]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:100]


def _escape_yaml_string(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace('"', '\\"')
