from __future__ import annotations

from pathlib import Path


DATA_SUBDIRECTORIES = (
    "database",
    "inbox/audio",
    "inbox/images",
    "inbox/videos",
    "inbox/attachments",
    "transcripts",
    "thumbnails",
    "cache",
    "exports",
    "backups",
    "logs",
)



def ensure_data_directories(data_dir: Path) -> None:
    for relative in DATA_SUBDIRECTORIES:
        (data_dir / relative).mkdir(parents=True, exist_ok=True)
