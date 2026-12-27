"""The `demix` command."""

import argparse
import sys
from pathlib import Path

from demix import DEFAULT_STEMS, MODELS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="demix",
        description="Split a song into its stems: vocals, drums, bass, guitar, piano and other.",
    )
    parser.add_argument("song", type=Path, help="path to the song (MP3, WAV, FLAC, ...)")
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        help="folder for the stems (default: '<song>-stems' next to the song)",
    )
    parser.add_argument(
        "-s",
        "--stems",
        type=int,
        choices=MODELS,
        default=DEFAULT_STEMS,
        help="how many stems; 4 leaves guitar and piano in 'other' (default: %(default)s)",
    )
    parser.add_argument(
        "-g",
        "--split-guitars",
        action="store_true",
        help="split the guitar stem into left and right, for songs with a guitar on each side",
    )
    args = parser.parse_args(argv)
    if args.split_guitars and args.stems != 6:
        parser.error("--split-guitars needs --stems 6")

    if not args.song.is_file():
        print(f"error: no such file: {args.song}", file=sys.stderr)
        return 1
    out_dir = args.out or args.song.with_name(f"{args.song.stem}-stems")

    # Imported late: PyTorch is slow to load, and --help or a wrong path doesn't need it
    from demucs.api import LoadAudioError

    from demix.separate import demix

    try:
        paths = demix(args.song, out_dir, args.stems, args.split_guitars)
    except LoadAudioError as error:
        print(f"error: can't read {args.song} as audio\n{error}", file=sys.stderr)
        return 1
    for path in paths:
        print(path)
    return 0
