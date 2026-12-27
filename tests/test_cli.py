from pathlib import Path

import pytest
import torch

from demix import separate
from demix.cli import main

STEMS = {
    "htdemucs": ("drums", "bass", "other", "vocals"),
    "htdemucs_6s": ("drums", "bass", "other", "vocals", "guitar", "piano"),
}


class FakeSeparator:
    """Stands in for Demucs, so the tests need no model download."""

    samplerate = 44100

    def __init__(self, model: str, **_: object) -> None:
        self.model = model

    def separate_audio_file(self, _: Path) -> tuple[torch.Tensor, dict[str, torch.Tensor]]:
        wave = torch.tensor([[0.25], [-0.5]]).repeat(1, 4410)
        return wave, dict.fromkeys(STEMS[self.model], wave)


@pytest.fixture
def song(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(separate, "Separator", FakeSeparator)
    path = tmp_path / "my song.mp3"
    path.touch()
    return path


def test_stems_go_next_to_the_song(song: Path) -> None:
    assert main([str(song)]) == 0
    written = {p.name for p in (song.parent / "my song-stems").iterdir()}
    assert written == {f"{stem}.wav" for stem in STEMS["htdemucs_6s"]}


def test_four_stems(song: Path) -> None:
    assert main([str(song), "--stems", "4"]) == 0
    written = {p.name for p in (song.parent / "my song-stems").iterdir()}
    assert written == {f"{stem}.wav" for stem in STEMS["htdemucs"]}


def test_split_guitars(song: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    saved = {}
    monkeypatch.setattr(
        separate, "save_audio", lambda wave, path, **_: saved.update({Path(path).stem: wave})
    )
    assert main([str(song), "--split-guitars"]) == 0
    assert set(saved) == {*STEMS["htdemucs_6s"], "guitar-left", "guitar-right"} - {"guitar"}
    left, right = saved["guitar-left"], saved["guitar-right"]
    assert left[0].all() and not left[1].any()
    assert right[1].all() and not right[0].any()
    assert torch.equal(left + right, saved["piano"])  # the fake stems are all the same


def test_split_guitars_needs_six_stems(song: Path) -> None:
    with pytest.raises(SystemExit):
        main([str(song), "--stems", "4", "--split-guitars"])


def test_out_folder(song: Path, tmp_path: Path) -> None:
    out = tmp_path / "a" / "b"
    assert main([str(song), "--out", str(out)]) == 0
    assert len(list(out.iterdir())) == 6


def test_missing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(tmp_path / "nope.mp3")]) == 1
    assert "no such file" in capsys.readouterr().err
