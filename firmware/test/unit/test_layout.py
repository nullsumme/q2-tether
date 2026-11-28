"""tools/layout.py: where the firmware's files are."""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]/'tools'))
import layout  # noqa: E402


def test_includes():
    root = pathlib.Path('/x')
    assert layout.includes(root) == ['-I', '/x/src', '-I', '/x']
    assert layout.includes() == ['-I', str(layout.SRC), '-I', str(layout.ROOT)]


def test_sources_by_file_name_at_any_depth(tmp_path):
    for rel in ('src/ui/b/zeta.c', 'src/ui/a/alpha.c', 'src/common/mid.c', 'src/common/mid.h', 'stock/x.c'):
        (tmp_path/rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path/rel).write_text('')
    assert [p.name for p in layout.sources('*.c', tmp_path)] == ['alpha.c', 'mid.c', 'zeta.c']
    assert layout.source('mid.h', tmp_path) == tmp_path/'src/common/mid.h'


def test_source_is_unique(tmp_path):
    for rel in ('src/a/same.c', 'src/b/same.c'):
        (tmp_path/rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path/rel).write_text('')
    with pytest.raises(FileNotFoundError, match='2 files called same.c'):
        layout.source('same.c', tmp_path)
    with pytest.raises(FileNotFoundError, match='0 files called none.c'):
        layout.source('none.c', tmp_path)


def test_names_are_unique_in_this_tree():
    names = [p.name for p in layout.SRC.rglob('*') if p.is_file()]
    assert len(names) == len(set(names))
