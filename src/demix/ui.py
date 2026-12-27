"""The `demix-ui` command: a local web page to demix songs and play their stems."""

import argparse
import json
import re
import shutil
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from demix import DEFAULT_STEMS, MODELS

# In the order the page shows them; songs split into 4 have no guitar and piano
STEMS = ("vocals", "drums", "bass", "guitar", "guitar-left", "guitar-right", "piano", "other")
REQUIRED = {"vocals", "drums", "bass", "other"}
# Read once: a running server must not serve a newer page than its own code
TYPES = {"wav": "audio/wav", "json": "application/json", "gp5": "application/octet-stream"}
PAGE = Path(__file__).with_name("ui.html").read_bytes()
MAX_UPLOAD = 1024**3


class Library:
    """The folder of demixed songs, one subfolder each, and the one song being demixed."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.job: dict | None = None
        self._lock = threading.Lock()
        self._tab_lock = threading.Lock()

    def stems(self, song: Path) -> list[str]:
        return [s for s in STEMS if (song / f"{s}.wav").is_file()]

    def songs(self) -> list[dict]:
        """Name and stems of the demixed songs, newest first."""
        if not self.folder.is_dir():
            return []
        done = [
            d
            for d in self.folder.iterdir()
            if not d.name.startswith(".") and set(self.stems(d)) >= REQUIRED
        ]
        done.sort(key=lambda d: (d / "vocals.wav").stat().st_mtime, reverse=True)
        return [{"name": d.name, "stems": self.stems(d)} for d in done]

    def has(self, song: str, stem: str) -> bool:
        return any(s["name"] == song and stem in s["stems"] for s in self.songs())

    def make_tab(self, song: str, stem: str) -> None:
        """Write the tab of a guitar stem and its notes next to it, unless already there."""
        from demix.tab import write_tab

        tab = self.folder / song / f"{stem}.gp5"
        notes = tab.with_suffix(".json")
        with self._tab_lock:  # one at a time: each takes most of the processor
            if not (tab.is_file() and notes.is_file()):
                write_tab(tab.with_suffix(".wav"), tab, notes)

    def claim(self, filename: str) -> bool:
        """Reserve the only slot for `filename`; False if another song has it."""
        with self._lock:
            if self.job and self.job["state"] == "running":
                return False
            self.job = {"name": Path(filename).stem, "state": "running", "progress": 0.0}
            return True

    def fail(self, error: str) -> None:
        self.job = {**(self.job or {}), "state": "failed", "error": error}

    def run(self, upload: Path, stems: int, split_guitars: bool) -> None:
        """Split the claimed song from `upload` into `stems` stems, then delete the upload."""
        # Imported late: PyTorch is slow to load, and the page should open at once
        from demucs.api import LoadAudioError

        from demix.separate import demix

        job = self.job
        try:
            # Into a hidden folder first, so a half-written song never shows up in the list
            with tempfile.TemporaryDirectory(dir=self.folder, prefix=".demix-") as tmp:
                out = Path(tmp) / "stems"
                demix(upload, out, stems, split_guitars, lambda done: job.update(progress=done))
                name = self._free_name(job["name"])
                out.rename(self.folder / name)
            self.job = {"name": name, "state": "done", "progress": 1.0}
        except LoadAudioError:
            self.fail("This file can't be read as audio.")
        except Exception as error:
            self.fail(f"Demixing failed: {error}")
            raise
        finally:
            upload.unlink(missing_ok=True)

    def _free_name(self, wanted: str) -> str:
        base = re.sub(r'[/\\:*?"<>|\x00-\x1f]', "_", wanted).strip(" .")[:150] or "song"
        name, n = base, 2
        while (self.folder / name).exists():
            name, n = f"{base} ({n})", n + 1
        return name


class Handler(BaseHTTPRequestHandler):
    library: Library

    def do_GET(self) -> None:
        if not self._is_local():
            return
        path = urlsplit(self.path).path
        if path == "/":
            self._send(200, "text/html; charset=utf-8", PAGE)
        elif path == "/api/songs":
            lib = self.library
            self._json(200, {"folder": str(lib.folder), "songs": lib.songs(), "job": lib.job})
        elif match := re.fullmatch(r"/stems/([^/]+)/([a-z-]+)\.(wav|gp5|json)", path):
            song, stem, kind = unquote(match[1]), match[2], match[3]
            file = self.library.folder / song / f"{stem}.{kind}"
            # Only names from the list: no path from the request reaches the disk
            if self.library.has(song, stem) and file.is_file():
                self._send_file(file, TYPES[kind])
            else:
                self._json(404, {"error": "No such stem."})
        else:
            self._json(404, {"error": "Not found."})

    def do_POST(self) -> None:
        if not self._is_local():
            return
        url = urlsplit(self.path)
        if url.path == "/api/tab":
            self._make_tab(parse_qs(url.query))
            return
        if url.path != "/api/songs":
            self._json(404, {"error": "Not found."})
            return
        query = parse_qs(url.query)
        filename = query.get("name", ["song"])[0]
        stems = query.get("stems", [str(DEFAULT_STEMS)])[0]
        if stems not in map(str, MODELS):
            self._json(400, {"error": "Choose 4 or 6 stems."})
            return
        split_guitars = query.get("split_guitars") == ["1"]
        if split_guitars and stems != "6":
            self._json(400, {"error": "Splitting the guitars needs 6 stems."})
            return
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or not 0 < int(length) <= MAX_UPLOAD:
            self._json(400, {"error": "The file is empty or over 1 GB."})
            return
        if not self.library.claim(filename):
            self._json(409, {"error": "Another song is being demixed."})
            return
        try:
            upload = self._receive(int(length), Path(filename).suffix)
        except OSError as error:
            self.library.fail("The upload didn't finish.")
            self.log_error("upload failed: %s", error)
            return
        threading.Thread(
            target=self.library.run, args=(upload, int(stems), split_guitars), daemon=True
        ).start()
        self._json(202, {})

    def _make_tab(self, query: dict[str, list[str]]) -> None:
        song, stem = query.get("song", [""])[0], query.get("stem", [""])[0]
        if not stem.startswith("guitar") or not self.library.has(song, stem):
            self._json(404, {"error": "No such guitar stem."})
            return
        try:
            self.library.make_tab(song, stem)
        except ValueError:
            self._json(422, {"error": "No guitar notes were found."})
        except Exception as error:
            self._json(500, {"error": f"The tab couldn't be made: {error}"})
            raise
        else:
            self._json(200, {})

    def _receive(self, length: int, suffix: str) -> Path:
        self.library.folder.mkdir(parents=True, exist_ok=True)
        suffix = suffix if re.fullmatch(r"\.\w{1,8}", suffix) else ""
        with tempfile.NamedTemporaryFile(prefix="demix-", suffix=suffix, delete=False) as file:
            path = Path(file.name)
            try:
                while length:
                    chunk = self.rfile.read(min(length, 1 << 20))
                    if not chunk:
                        raise ConnectionError("connection closed")
                    file.write(chunk)
                    length -= len(chunk)
            except OSError:
                path.unlink()
                raise
        return path

    def _is_local(self) -> bool:
        """Refuse requests that other websites make through the user's browser."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in hosts and (
            origin is None or origin in {f"http://{host}" for host in hosts}
        ):
            return True
        self._json(403, {"error": "Only this computer's own page can use demix."})
        return False

    def _json(self, status: int, data: dict) -> None:
        self._send(status, "application/json", json.dumps(data).encode())

    def _send(self, status: int, content_type: str, body: bytes) -> None:
        self._head(status, content_type, len(body))
        self.wfile.write(body)

    def _send_file(self, path: Path, content_type: str) -> None:
        with path.open("rb") as file:
            self._head(200, content_type, path.stat().st_size)
            shutil.copyfileobj(file, self.wfile)

    def _head(self, status: int, content_type: str, length: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def log_request(self, *_: object) -> None:
        """Keep the terminal quiet: the page asks for progress every second."""


def make_server(folder: Path, port: int) -> ThreadingHTTPServer:
    handler = type("LibraryHandler", (Handler,), {"library": Library(folder)})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="demix-ui", description="Demix songs and play their stems in the browser."
    )
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        default=Path.home() / "Music" / "demix",
        help="folder for the demixed songs (default: ~/Music/demix)",
    )
    parser.add_argument("--port", type=int, default=8737)
    parser.add_argument("--no-open", action="store_true", help="don't open the browser")
    args = parser.parse_args(argv)

    try:
        server = make_server(args.out.expanduser().resolve(), args.port)
    except OSError as error:
        parser.exit(1, f"error: can't use port {args.port} ({error.strerror}); try --port\n")
    url = f"http://localhost:{server.server_address[1]}"
    print(f"demix is at {url} (Ctrl+C to stop)", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    return 0
