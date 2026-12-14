"""Local JSON persistence for friction entries."""

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class Entry:
    id: str
    text: str
    created_at: str


class EntryStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._entries = self._load()

    def _load(self):
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError("Expected a list of entries.")
            entries = []
            seen = set()
            for item in data:
                if not isinstance(item, dict):
                    raise ValueError("Invalid entry.")
                entry = Entry(**item)
                if not all(isinstance(value, str) for value in asdict(entry).values()):
                    raise ValueError("Entry fields must be text.")
                if not entry.text.strip() or not entry.id or entry.id in seen:
                    raise ValueError("Empty or duplicate entry.")
                timestamp = datetime.fromisoformat(entry.created_at)
                if timestamp.utcoffset() is None:
                    raise ValueError("Entry timestamps must include a timezone.")
                seen.add(entry.id)
                entries.append(entry)
            return entries
        except (ValueError, TypeError) as error:
            raise ValueError(f"Cannot read entries from {self.path}: {error}") from error

    def _save(self, entries):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent,
                prefix=self.path.name + ".", suffix=".tmp", delete=False,
            ) as output:
                temporary = Path(output.name)
                json.dump([asdict(entry) for entry in entries], output,
                          ensure_ascii=False, indent=2)
                output.write("\n")
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        self._entries = entries

    def list_entries(self, query=""):
        query = query.casefold()
        return sorted(
            (entry for entry in self._entries if query in entry.text.casefold()),
            key=lambda entry: datetime.fromisoformat(entry.created_at), reverse=True,
        )

    def add(self, text):
        text = self._validate_text(text)
        entry = Entry(str(uuid4()), text, datetime.now().astimezone().isoformat())
        self._save([*self._entries, entry])
        return entry

    def update(self, entry_id, text):
        text = self._validate_text(text)
        original = self._find(entry_id)
        updated = Entry(original.id, text, original.created_at)
        self._save([updated if entry.id == entry_id else entry for entry in self._entries])
        return updated

    def delete(self, entry_id):
        self._find(entry_id)
        self._save([entry for entry in self._entries if entry.id != entry_id])

    def delete_all(self):
        self._save([])

    def _find(self, entry_id):
        for entry in self._entries:
            if entry.id == entry_id:
                return entry
        raise KeyError(entry_id)

    @staticmethod
    def _validate_text(text):
        if not text.strip():
            raise ValueError("Enter an annoyance before saving.")
        return text.strip()
