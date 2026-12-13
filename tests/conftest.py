"""Build the synthetic dataset once per test session and point Smokescreen at it."""
import os
import pathlib
import sys
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
_TMP = pathlib.Path(tempfile.mkdtemp(prefix="smokescreen-test-"))
os.environ["SMOKESCREEN_CACHE"] = str(_TMP / "cache")
os.environ["STL_DATA_DIR"] = str(_TMP / "data")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))


@pytest.fixture(scope="session")
def data_dir():
    import synth
    return synth.build(_TMP / "data")


@pytest.fixture(scope="session")
def store(data_dir):
    from scout import ingest
    from scout.store import Store
    ingest.main(["--data", str(data_dir), "--jobs", "1"])
    st = Store.build(str(data_dir))
    st.save()
    return Store.load()


@pytest.fixture(scope="session")
def scout(store):
    from scout.analysis import Scout
    return Scout(store)


@pytest.fixture(scope="session")
def engine(store):
    from scout.server import Engine
    return Engine(store)


@pytest.fixture(scope="session")
def ids(scout):
    s = scout.s
    team = {name: tid for tid, name in s.teams.items()}
    return {"alpha": team["Alpha"], "bravo": team["Bravo"], "map": s.maps.index("ascent")}
