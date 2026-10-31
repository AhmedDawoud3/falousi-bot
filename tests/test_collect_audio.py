import collect_audio


def test_redo_records_only_the_missing_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(collect_audio, "AUDIO_DIR", tmp_path)
    for number in (1, 2, 4, 5):
        collect_audio.audio_path(number).write_bytes(b"ogg")

    assert collect_audio.first_missing(5) == 3
    collect_audio.audio_path(3).write_bytes(b"ogg")
    assert collect_audio.first_missing(5) == 6
