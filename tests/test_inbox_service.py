from pathlib import Path


def test_text_inbox_crud_archive_and_delete(services):
    inbox, _jobs, _engine = services
    item = inbox.create_text("", "一个值得继续发展的喜剧点子")
    assert item.id is not None
    assert item.title.startswith("一个值得")
    assert inbox.get(item.id).raw_text == "一个值得继续发展的喜剧点子"

    inbox.archive(item.id)
    assert inbox.get(item.id).status == "archived"
    inbox.delete(item.id)
    assert inbox.get(item.id).status == "deleted"
    assert inbox.list_items() == []


def test_inbox_batch_delete_soft_deletes_records(services):
    inbox, _jobs, _engine = services
    first = inbox.create_text("one", "first")
    second = inbox.create_text("two", "second")
    assert inbox.delete_many([first.id, second.id, first.id]) == 2
    assert inbox.list_items() == []
    assert inbox.get(first.id).status == "deleted"


def test_audio_import_copies_and_preserves_source_path(services, tmp_path: Path):
    inbox, _jobs, _engine = services
    source = tmp_path / "voice.wav"
    source.write_bytes(b"RIFF-not-a-real-wave-but-nonempty")
    item = inbox.import_audio(source)
    stored = Path(item.audio_path)
    assert stored.exists()
    assert stored.read_bytes() == source.read_bytes()
    assert stored != source
    assert inbox.get(item.id).audio_path == str(stored)

    inbox.delete(item.id)
    assert stored.exists(), "Deleting a database record must not remove original media"


def test_empty_audio_is_rejected(services, tmp_path: Path):
    inbox, _jobs, _engine = services
    source = tmp_path / "empty.wav"
    source.touch()
    try:
        inbox.import_audio(source)
    except ValueError as exc:
        assert "为空" in str(exc)
    else:
        raise AssertionError("empty audio should be rejected")


def test_folder_import_recursively_handles_audio_markdown_and_text(services, tmp_path: Path):
    inbox, _jobs, _engine = services
    folder = tmp_path / "mixed"
    nested = folder / "nested"
    nested.mkdir(parents=True)
    (folder / "voice.mp3").write_bytes(b"not-empty")
    (folder / "note.md").write_text("# Markdown note", encoding="utf-8")
    (nested / "idea.txt").write_text("text idea", encoding="utf-8")
    (nested / "photo.png").write_bytes(b"png")
    result = inbox.import_folder(folder)
    assert result.audio_count == 1
    assert result.text_count == 2
    assert len(result.imported_ids) == 3
    assert result.skipped == ["photo.png"]
    assert {item.content_type for item in inbox.list_items()} == {"audio", "text"}


def test_edited_transcript_never_overwrites_original(services):
    inbox, _jobs, _engine = services
    item = inbox.create_text("录音", "占位")
    inbox.save_transcription_result(
        item.id, text="AI 原始转录", detected_language="zh", duration_seconds=12.5
    )
    inbox.save_edited_transcript(item.id, "用户修改后的转录")
    edited = inbox.get(item.id)
    assert edited.transcript_raw == "AI 原始转录"
    assert edited.effective_transcript == "用户修改后的转录"
    inbox.restore_original_transcript(item.id)
    restored = inbox.get(item.id)
    assert restored.effective_transcript == "AI 原始转录"
