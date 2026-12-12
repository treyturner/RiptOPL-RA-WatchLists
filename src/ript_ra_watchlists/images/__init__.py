from contextlib import contextmanager
from pathlib import Path

from .chd import Chd
from .iso import Iso
from .zso import Zso


@contextmanager
def open_image(path: Path):
    with path.open("rb", buffering=65536) as stream:
        raw = Iso(stream)
        match path.suffix.lower():
            case ".iso":
                yield raw
            case ".zso":
                yield Zso(raw)
            case ".chd":
                with Chd(raw) as image:
                    yield image
            case _:
                raise ValueError("unsupported extension")
