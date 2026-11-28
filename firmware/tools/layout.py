"""Where the firmware's files are (README.md, Layout): src/ by the binary each file ends up in, then by
feature, and stock/ for what is known about Shanling's V1.36. File names are unique under src/, so the
build and the tests find a file by its name."""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT/'src'
STOCK = ROOT/'stock'


def includes(root: pathlib.Path = ROOT) -> list[str]:
    """The C include roots: "ui/core/navigation.h" from src/, "stock/demo/offsets.inc" from the root."""
    return ['-I', str(root/'src'), '-I', str(root)]


def sources(pattern: str = '*.c', root: pathlib.Path = ROOT) -> list[pathlib.Path]:
    """src/'s files matching pattern at any depth, in file-name order, the order q2-pod's flat patch/ listed them in."""
    return sorted((root/'src').rglob(pattern), key=lambda p: (p.name, str(p)))


def source(name: str, root: pathlib.Path = ROOT) -> pathlib.Path:
    """The one file under src/ called name."""
    found = sources(name, root)
    if len(found) != 1:
        raise FileNotFoundError(f'{len(found)} files called {name} under {root/"src"}')
    return found[0]
