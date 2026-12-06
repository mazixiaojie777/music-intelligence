from types import SimpleNamespace

from app.services.library import compare_snapshots
from app.services.metadata import TrackInput, compare, normalized


def recording(title, artist="Ｔｅｓｔ", **values):
    return SimpleNamespace(**normalized(TrackInput(title=title, artist=artist, **values), "local"))


def test_normalization_and_recording_distinction():
    example = recording("  Ｓｏｎｇ (2025 Remastered) ", isrc="US-ABC-25-00001")
    assert example.artist_key == "test"
    assert example.title_key == "song"
    assert example.version == "2025 Remastered"
    assert example.isrc == "USABC2500001"
    assert compare(example, recording("Song"))[0] == 0
    assert compare(recording("Song", "Other"), recording("Song"))[0] == 0
    assert compare(recording("Song", album="A"), recording("SONG", album="a"))[0] == 0.96
    assert compare(recording("Something", "Artist"), recording("Somethin", "Artist"))[0] < 0.9


def test_shifts_from_insertions_are_not_reorders():
    a, b, c = [{"id": item} for item in "abc"]
    result = compare_snapshots({"tracks": [a, b]}, {"tracks": [c, a, b]})
    assert result["added"] == [c] and not result["moved"]
    assert compare_snapshots({"tracks": [a, a, b]}, {"tracks": [a, b]})["removed"] == [a]
    assert len(compare_snapshots({"tracks": [a, b, c]}, {"tracks": [c, b, a]})["moved"]) == 2
