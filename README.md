# demix

Splits a song into its stems (vocals, drums, bass, guitar, piano and other) with
[Demucs](https://pypi.org/project/demucs/), on the CPU.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/dark.png">
  <img src="docs/light.png" alt="The browser page with a demo song: a waveform, mute, solo and volume for each stem, and the draft tab under the guitar">
</picture>

```sh
uv sync
uv run demix "path/to/song.mp3"
```

The stems are WAV files in `song-stems/`, next to the song; `--out FOLDER` puts them elsewhere.
`--stems 4` leaves guitar and piano in "other". Piano is the weakest stem, and other keys such as
synths and organs mostly stay in "other".

`--split-guitars` writes `guitar-left.wav` and `guitar-right.wav` instead of `guitar.wav`. It helps
when a song has a different guitar on each side; it can't separate guitars on the same side.
The first run downloads the model. Needs [uv](https://docs.astral.sh/uv/), and ffmpeg for some formats.

## Guitar tab

```sh
uv run demix-tab "song-stems/guitar.wav"
```

Writes `guitar.gp5`, a draft tab for Guitar Pro, TuxGuitar or MuseScore, using
[Guitab](https://github.com/DanieleMorotti/guitab). Expect to correct it by ear, above all with
distorted guitars. Standard tuning only. The model is for non-commercial use (CC BY-NC-SA 4.0).

## In the browser

```sh
uv run demix-ui
```

Drop a song on the page, then play its stems together, with mute, solo and volume for each. "Tab" on a guitar
stem shows its draft tab, scrolling with the music, and can save it. The page
runs only on this computer. Songs are kept in `~/Music/demix`; `--out FOLDER` changes that.

## Install and test

To have `demix`, `demix-tab` and `demix-ui` as commands everywhere: `uv tool install --editable .`

Tests: `uv run pytest`

## License

MIT, see [LICENSE](LICENSE). The tab model that Guitab downloads has its own, non-commercial license.
