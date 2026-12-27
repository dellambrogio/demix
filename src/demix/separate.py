"""Split a song into stems with Demucs."""

from collections.abc import Callable
from pathlib import Path

from demucs.api import Separator
from demucs.audio import save_audio

from demix import DEFAULT_STEMS, MODELS


def demix(
    song: Path,
    out_dir: Path,
    stems: int = DEFAULT_STEMS,
    split_guitars: bool = False,
    on_progress: Callable[[float], None] | None = None,
) -> list[Path]:
    """Write one WAV per stem of `song` into `out_dir` and return their paths.

    `stems` is 4 (vocals, drums, bass, other) or 6 (those plus guitar and piano).
    `split_guitars` replaces the guitar stem with its left and right channels, for songs with a
    different guitar on each side; it needs 6 stems.
    `on_progress` gets the fraction done, 0 to 1; without it, a progress bar goes to the terminal.
    """

    def report(info: dict) -> None:
        if on_progress and info["state"] == "end":
            part = min(info["segment_offset"] / info["audio_length"], 1)
            on_progress((info["model_idx_in_bag"] + part) / info["models"])

    if split_guitars and stems != 6:
        raise ValueError("splitting the guitars needs 6 stems")

    separator = Separator(model=MODELS[stems], progress=on_progress is None, callback=report)
    _, waves = separator.separate_audio_file(song)

    if split_guitars:
        guitar = waves.pop("guitar")
        # Still stereo, with the other side silent: the two add up to the guitar stem
        for channel, side in enumerate(("left", "right")):
            part = guitar.new_zeros(guitar.shape)
            part[channel] = guitar[channel]
            waves[f"guitar-{side}"] = part

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, wave in waves.items():
        path = out_dir / f"{name}.wav"
        # "clamp", not the default "rescale": rescaling turns down each loud stem on its own,
        # and the stems would no longer add up to the song
        save_audio(wave, str(path), samplerate=separator.samplerate, clip="clamp")
        paths.append(path)
    return paths
