import pytest


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    """Keep test documents out of the real data folder."""
    path = tmp_path / "data"
    monkeypatch.setenv("DATA_DIR", str(path))
    return path
