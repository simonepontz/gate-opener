import hashlib

import pytest

from scripts import fetch_models


@pytest.fixture
def models(tmp_path):
    source = tmp_path / "source.onnx"
    source.write_bytes(b"model")
    listed = tmp_path / "models.toml"

    def write(data=b"model"):
        sha = hashlib.sha256(data).hexdigest()
        listed.write_text(f'[[file]]\nname = "a.onnx"\nurl = "{source.as_uri()}"\nsha256 = "{sha}"\n')
        return listed

    return write


def test_downloads_once(models, tmp_path, monkeypatch):
    fetch_models.fetch(models(), tmp_path / "new" / "folder")
    assert [p.name for p in (tmp_path / "new" / "folder").iterdir()] == ["a.onnx"]
    monkeypatch.setattr(fetch_models, "download", None)
    fetch_models.fetch(models(), tmp_path / "new" / "folder")


def test_wrong_file_is_refused_and_the_old_one_stays(models, tmp_path):
    (tmp_path / "a.onnx").write_bytes(b"old")
    with pytest.raises(SystemExit, match="not the expected file"):
        fetch_models.fetch(models(b"other"), tmp_path)
    assert (tmp_path / "a.onnx").read_bytes() == b"old"


def test_no_connection_is_a_clear_message(models, tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    listed = models()
    (tmp_path / "source.onnx").unlink()
    with pytest.raises(SystemExit, match="cannot download"):
        fetch_models.fetch(listed, tmp_path)
