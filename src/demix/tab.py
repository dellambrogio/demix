"""Write a draft guitar tab from a guitar stem with Guitab. Also the `demix-tab` command."""

import argparse
import json
import sys
import tempfile
from pathlib import Path


def write_tab(stem: Path, tab: Path, notes_file: Path | None = None) -> None:
    """Transcribe the guitar in `stem` to the Guitar Pro file `tab`.

    `notes_file` also gets the notes as JSON, [start, end, string, fret] each, with the times in
    seconds as played: `tab` has them rounded to its beats. String 1 is the high E.
    Raises ValueError if no notes are found. The first call downloads the model.
    """
    from guitab.gp5 import write_gp5
    from guitab.inference import transcribe_file
    from guitab.paths import DEFAULT_CHECKPOINT
    from guitab.tab import BeatGrid, detect_beats, notes_to_tokens

    # The steps of guitab.pipeline.transcribe_to_tab, which doesn't return the notes
    notes, onset = transcribe_file(str(DEFAULT_CHECKPOINT), stem, "cpu", with_onset=True)
    if not notes:
        raise ValueError("no notes were found")
    played = [[round(n["onset"], 3), round(n["offset"], 3), n["string"], n["fret"]] for n in notes]
    beats, downbeats = detect_beats(stem, "cpu", onset)
    tokens = notes_to_tokens(notes, BeatGrid(beats, downbeats), stem.stem, 240, None)
    if tokens is None:
        raise ValueError("no notes were found")

    tab.parent.mkdir(parents=True, exist_ok=True)
    # Into a hidden folder first, so the files never exist half-written
    with tempfile.TemporaryDirectory(dir=tab.parent, prefix=".tab-") as tmp:
        made = Path(tmp) / "tab.gp5"
        write_gp5(tokens, made, 0)
        if notes_file:
            made_notes = Path(tmp) / "notes.json"
            made_notes.write_text(json.dumps(played))
            made_notes.replace(notes_file)
        made.replace(tab)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="demix-tab",
        description="Write a draft tab (Guitar Pro, .gp5) of a guitar stem, to correct by ear. "
        "Standard tuning only.",
    )
    parser.add_argument("stem", type=Path, help="audio of the guitar alone, such as guitar.wav")
    parser.add_argument(
        "-o", "--out", type=Path, help="the file to write (default: '<stem>.gp5' next to the stem)"
    )
    args = parser.parse_args(argv)

    if not args.stem.is_file():
        print(f"error: no such file: {args.stem}", file=sys.stderr)
        return 1
    tab = args.out or args.stem.with_suffix(".gp5")
    try:
        write_tab(args.stem, tab)
    except (ValueError, RuntimeError) as error:
        print(f"error: can't make a tab of {args.stem}\n{error}", file=sys.stderr)
        return 1
    print(tab)
    return 0
