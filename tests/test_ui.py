import json
import threading
import time
from collections.abc import Callable, Iterator
from http.client import HTTPConnection
from pathlib import Path

import pytest

from demix import separate, tab
from demix.ui import make_server

FOUR = ["vocals", "drums", "bass", "other"]
SIX = ["vocals", "drums", "bass", "guitar", "piano", "other"]
SPLIT = ["vocals", "drums", "bass", "guitar-left", "guitar-right", "piano", "other"]
Request = Callable[..., tuple[int, bytes]]


def fake_demix(
    song: Path, out_dir: Path, stems: int, split_guitars: bool, on_progress: Callable[[float], None]
) -> None:
    on_progress(0.5)
    out_dir.mkdir()
    for stem in SPLIT if split_guitars else SIX if stems == 6 else FOUR:
        (out_dir / f"{stem}.wav").write_bytes(song.read_bytes())


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "songs"


@pytest.fixture
def request_(folder: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Request]:
    monkeypatch.setattr(separate, "demix", fake_demix)
    server = make_server(folder, 0)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def request(
        method: str, path: str, body: bytes | None = None, headers: dict | None = None
    ) -> tuple[int, bytes]:
        connection = HTTPConnection("127.0.0.1", port, timeout=5)
        connection.request(method, path, body, headers or {})
        reply = connection.getresponse()
        return reply.status, reply.read()

    yield request
    server.shutdown()
    server.server_close()


def finished_job(request: Request) -> dict:
    for _ in range(500):
        state = json.loads(request("GET", "/api/songs")[1])
        if state["job"]["state"] != "running":
            return state
        time.sleep(0.01)
    raise AssertionError("the job never finished")


def test_upload_demix_and_fetch(request_: Request) -> None:
    assert request_("POST", "/api/songs?name=my%20song.mp3", b"abc")[0] == 202
    state = finished_job(request_)
    assert state["songs"] == [{"name": "my song", "stems": SIX}]
    assert request_("GET", "/stems/my%20song/bass.wav") == (200, b"abc")


def test_four_stems(request_: Request) -> None:
    assert request_("POST", "/api/songs?name=a.mp3&stems=4", b"abc")[0] == 202
    assert finished_job(request_)["songs"] == [{"name": "a", "stems": FOUR}]
    assert request_("GET", "/stems/a/guitar.wav")[0] == 404


def test_split_guitars(request_: Request) -> None:
    assert request_("POST", "/api/songs?name=a.mp3&split_guitars=1", b"abc")[0] == 202
    assert finished_job(request_)["songs"] == [{"name": "a", "stems": SPLIT}]
    assert request_("GET", "/stems/a/guitar-left.wav") == (200, b"abc")


def test_split_guitars_needs_six_stems(request_: Request) -> None:
    assert request_("POST", "/api/songs?name=a.mp3&stems=4&split_guitars=1", b"abc")[0] == 400


def test_tab(request_: Request, monkeypatch: pytest.MonkeyPatch) -> None:
    made = []

    def fake_tab(stem: Path, out: Path, notes: Path) -> None:
        made.append(stem.name)
        out.write_bytes(b"tab")
        notes.write_bytes(b"[]")

    monkeypatch.setattr(tab, "write_tab", fake_tab)
    request_("POST", "/api/songs?name=a.mp3", b"abc")
    finished_job(request_)
    assert request_("GET", "/stems/a/guitar.gp5")[0] == 404
    for _ in range(2):
        assert request_("POST", "/api/tab?song=a&stem=guitar")[0] == 200
    assert made == ["guitar.wav"]  # the second time it is already there
    assert request_("GET", "/stems/a/guitar.gp5") == (200, b"tab")
    assert request_("GET", "/stems/a/guitar.json") == (200, b"[]")
    assert request_("POST", "/api/tab?song=a&stem=drums")[0] == 404
    assert request_("POST", "/api/tab?song=..&stem=guitar")[0] == 404


def test_tab_without_notes(request_: Request, monkeypatch: pytest.MonkeyPatch) -> None:
    def silent(*_: object) -> None:
        raise ValueError

    monkeypatch.setattr(tab, "write_tab", silent)
    request_("POST", "/api/songs?name=a.mp3", b"abc")
    finished_job(request_)
    status, body = request_("POST", "/api/tab?song=a&stem=guitar")
    assert (status, json.loads(body)["error"]) == (422, "No guitar notes were found.")


def test_wrong_number_of_stems(request_: Request) -> None:
    assert request_("POST", "/api/songs?name=a.mp3&stems=5", b"abc")[0] == 400


def test_same_name_keeps_both(request_: Request) -> None:
    for _ in range(2):
        request_("POST", "/api/songs?name=a.mp3", b"abc")
        state = finished_job(request_)
    assert sorted(s["name"] for s in state["songs"]) == ["a", "a (2)"]


def test_name_cannot_leave_the_folder(request_: Request, folder: Path) -> None:
    request_("POST", "/api/songs?name=..%2F..%2Fevil.mp3", b"abc")
    assert [s["name"] for s in finished_job(request_)["songs"]] == ["evil"]
    assert [p.name for p in folder.iterdir()] == ["evil"]


def test_stems_only_from_the_list(request_: Request, folder: Path) -> None:
    folder.mkdir()
    (folder.parent / "bass.wav").write_bytes(b"secret")
    assert request_("GET", "/stems/..%2F/bass.wav")[0] == 404
    assert request_("GET", "/stems/%2E%2E/bass.wav")[0] == 404


@pytest.mark.parametrize("header", [{"Origin": "https://evil.test"}, {"Host": "evil.test"}])
def test_other_websites_are_refused(request_: Request, header: dict) -> None:
    assert request_("POST", "/api/songs?name=a.mp3", b"abc", header)[0] == 403


def test_failure_is_reported(request_: Request, monkeypatch: pytest.MonkeyPatch) -> None:
    from demucs.api import LoadAudioError

    def broken(*_: object) -> None:
        raise LoadAudioError

    monkeypatch.setattr(separate, "demix", broken)
    request_("POST", "/api/songs?name=a.mp3", b"abc")
    state = finished_job(request_)
    assert state["job"]["state"] == "failed"
    assert "can't be read" in state["job"]["error"]
    assert state["songs"] == []
