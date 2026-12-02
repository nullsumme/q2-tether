"""tools/release.py with fake builds and a fake gh: nothing is packaged for real or sent anywhere."""
import hashlib
import io
import json
import pathlib
import re
import subprocess
import tarfile
import types

import pytest

import release


def sha(data):
    return hashlib.sha256(data).hexdigest()


def md5(data):
    return hashlib.md5(data).hexdigest()


MEMBERS = ['firmware_v20.info', 'recovery-update', 'recovery-update/xImage', 'recovery-update/rootfs.squashfs']
KERNEL, ROOTFS = b'kernel', b'rootfs'


def update_tar(path, info=None, members=None, payload=None):
    info = info if info is not None else (f'Shanling Q2\n{release.TAG}\n{md5(KERNEL)} recovery-update/xImage\n'
                                          f'{md5(ROOTFS)} recovery-update/rootfs.squashfs\n')
    contents = {'firmware_v20.info': info.encode(), 'recovery-update/xImage': KERNEL,
                'recovery-update/rootfs.squashfs': ROOTFS, **(payload or {})}
    with tarfile.open(path, 'w') as t:
        for name in members or MEMBERS:
            entry = tarfile.TarInfo(name)
            if name == 'recovery-update':
                entry.type = tarfile.DIRTYPE
                t.addfile(entry)
            else:
                entry.size = len(contents[name])
                t.addfile(entry, io.BytesIO(contents[name]))


def built(directory, manifest=None, **tar):
    directory.mkdir(exist_ok=True)
    (directory/'rootfs.squashfs').write_bytes(ROOTFS)
    update_tar(directory/'update.tar', **tar)
    fields = dict(version=release.TAG, input_zip_sha256=release.ZIP_SHA,
                  stock_demo_sha256=release.DEMO_SHA, rootfs_sha256=sha(ROOTFS), kernel_sha256=sha(KERNEL),
                  update_sha256=sha((directory/'update.tar').read_bytes()), **(manifest or {}))
    (directory/'manifest.json').write_text(json.dumps(fields))
    return directory


class Suites(list):
    """Every suite release.suites started, as (args, kwargs). One named in failing exits 1."""
    failing = ()

    def start(self, args, **kwargs):
        self.append((args, kwargs))
        return types.SimpleNamespace(wait=lambda: int(pathlib.Path(args[1]).stem in self.failing))


@pytest.fixture
def scripts(monkeypatch):
    calls = Suites()
    monkeypatch.setattr(subprocess, 'Popen', calls.start)
    return calls


def test_validate_runs_every_suite(tmp_path, scripts):
    d = built(tmp_path/'b')
    release.validate(d)
    names = [(pathlib.Path(a[1]).name, a[2:]) for a, _ in scripts]
    s = str(d)
    assert names == [('peq.py', []), ('build.py', ['--build', s]), ('patch.py', [s]), ('playback.py', [s]), ('m4b.py', [s]),
                     ('ldac.py', [s]), ('id3.py', [s]), ('headset_io.py', [s]), ('bluealsa.py', [s]), ('coverflow.py', []),
                     ('mp3.py', []), ('mp3_gapless.py', []), ('mp3_gapless_player.py', [s]), ('player_seam.py', [s]), ('bt_resample.py', [s]),
                     ('xfade_player.py', [s]), ('hci_natural.py', [s]), ('hci_ao.py', [s]), ('hci_wait.py', [s]), ('remote.py', [])]
    assert all(k == {} for _, k in scripts)
    assert all(a[0] == release.sys.executable and a[1] == release.ROOT/'test'/n for (a, _), (n, _) in zip(scripts, names))


def test_validate_names_the_suites_that_fail(tmp_path, scripts):
    scripts.failing = ('patch', 'remote')
    with pytest.raises(ValueError, match=r'^Failed: test/patch\.py, test/remote\.py$'):
        release.validate(built(tmp_path/'b'))
    assert len(scripts) == 20  # all were started, and waited for, before any failure was reported


@pytest.mark.parametrize('field,value,message', [
    ('version', 'V000I', '^Wrong build identity$'),
    ('input_zip_sha256', 'x', '^Wrong stock identity$'),
    ('stock_demo_sha256', 'x', '^Wrong stock identity$'),
    ('rootfs_sha256', 'x', 'rootfs.squashfs: hash mismatch$'),
    ('update_sha256', 'x', 'update.tar: hash mismatch$'),
    ('kernel_sha256', 'x', '^Update payload mismatch$'),
])
def test_validate_refuses_a_manifest(tmp_path, scripts, field, value, message):
    d = built(tmp_path/'b', {})
    fields = json.loads((d/'manifest.json').read_text())
    fields[field] = value
    (d/'manifest.json').write_text(json.dumps(fields))
    with pytest.raises(ValueError, match=message):
        release.validate(d)
    assert not scripts


def test_validate_refuses_extra_members(tmp_path, scripts):
    d = built(tmp_path/'b', members=MEMBERS[::-1])
    with pytest.raises(ValueError, match='^Unexpected update members$'):
        release.validate(d)


@pytest.mark.parametrize('info', [
    'Shanling Q3\nV\nx\ny\n',
    f'Shanling Q2\nV000I\n{md5(KERNEL)} recovery-update/xImage\n{md5(ROOTFS)} recovery-update/rootfs.squashfs\n',
    f'Shanling Q2\n{release.TAG}\n{md5(KERNEL)} recovery-update/xImage\n',
    f'Shanling Q2\n{release.TAG}\n{md5(KERNEL)} recovery-update/xImage\n{md5(ROOTFS)} recovery-update/rootfs.squashfs\nmore\n',
])
def test_validate_refuses_a_wrong_identity(tmp_path, scripts, info):
    d = built(tmp_path/'b', info=info)
    with pytest.raises(ValueError, match='^Wrong update identity$'):
        release.validate(d)


@pytest.mark.parametrize('line2,line3', [
    (f'{md5(b"x")} recovery-update/xImage', f'{md5(ROOTFS)} recovery-update/rootfs.squashfs'),
    (f'{md5(KERNEL)} other', f'{md5(ROOTFS)} recovery-update/rootfs.squashfs'),
    (f'{md5(KERNEL)} recovery-update/xImage', f'{md5(ROOTFS)} recovery-update/xImage'),
])
def test_validate_refuses_wrong_checksum_lines(tmp_path, scripts, line2, line3):
    d = built(tmp_path/'b', info=f'Shanling Q2\n{release.TAG}\n{line2}\n{line3}\n')
    with pytest.raises(ValueError, match='^Update payload mismatch$'):
        release.validate(d)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """release's module globals pointed at a temporary checkout: firmware/ in it, CHANGELOG.md beside."""
    root = tmp_path/'firmware'
    root.mkdir()
    (tmp_path/'CHANGELOG.md').write_text(f'# Changelog\n\n## {release.VERSION}\n\n- New.\n\n## 0.0.1\n\n- Old.\n')
    monkeypatch.setattr(release, 'ROOT', root)
    monkeypatch.setattr(release, 'source_sha256', lambda: 'source')
    return root


class Packaging:
    def __init__(self, monkeypatch, sources=('source',) * 2, revisions=('rev',) * 2, status='', repeat=b'tar'):
        self.calls, self.builds, self.validated = [], [], []
        sources, revisions = iter(sources), iter(revisions)
        def run(*args):
            self.calls.append(args)
            return status if 'status' in args else next(revisions)
        def builder(stock, directory, logo):
            self.builds.append((stock, directory, logo))
            directory.mkdir()
            (directory/'update.tar').write_bytes(repeat if directory.name.endswith('-repeat') else b'tar')
        monkeypatch.setattr(release, 'run', run)
        monkeypatch.setattr(release, 'build', builder)
        monkeypatch.setattr(release, 'validate', self.validated.append)
        monkeypatch.setattr(release, 'source_sha256', lambda: next(sources))


def test_package(repo, monkeypatch, tmp_path, capsys):
    p = Packaging(monkeypatch)
    out = tmp_path/'nested/release'
    release.package(pathlib.Path('stock.zip'), out)
    assert p.calls[0] == ('git', '-C', repo, 'status', '--porcelain', '--', 'src', 'stock', 'tools', 'assets', 'test', 'requirements.txt',
                          '../VERSION')
    assert p.calls[1] == p.calls[2] == ('git', '-C', repo, 'rev-parse', 'HEAD')
    logo = repo/'assets/boot-logo.jpg'
    assert p.builds == [(pathlib.Path('stock.zip'), out/'build', logo), (pathlib.Path('stock.zip'), out/'build-repeat', logo)]
    assert p.validated == [out/'build']
    assert (out/release.ASSET).read_bytes() == b'tar'
    assert (out/'release-notes.md').read_text() == '- New.\n'
    record = json.loads((out/'release.json').read_text())
    assert record == dict(tag='v'+release.VERSION, revision='rev', source_sha256='source', assets={'update.tar': sha(b'tar')})
    assert (out/'release.json').read_text().endswith('}\n') and '\n  "tag"' in (out/'release.json').read_text()
    assert capsys.readouterr().out == f'Validated and reproducible: {out}\n'


def test_package_wants_a_fresh_directory(repo, monkeypatch, tmp_path):
    p = Packaging(monkeypatch)
    with pytest.raises(ValueError, match='^Release output must be a fresh directory$'):
        release.package(pathlib.Path('stock.zip'), tmp_path)
    assert not p.calls


@pytest.mark.parametrize('version', ['1.76', '0.36.0', '0.01.0', '1.2', '1.2.3.4'])
def test_package_wants_x_y_z(repo, monkeypatch, tmp_path, version):
    # refused before the output folder is made, so a rerun with a fixed VERSION finds it fresh
    p = Packaging(monkeypatch)
    monkeypatch.setattr(release, 'VERSION', version)
    with pytest.raises(ValueError, match='^VERSION must be x.y.z, each part 0-35'):
        release.package(pathlib.Path('stock.zip'), tmp_path/'out')
    assert not (tmp_path/'out').exists() and not p.calls


@pytest.mark.parametrize('changelog,message', [
    ('# Changelog\n\n## 0.0.1\n\n- Old.\n', "newest section isn't"),
    ('# Changelog\n', "newest section isn't"),
    ('# Changelog\n\n## {v}\n\n## 0.0.1\n\n- Old.\n', 'says nothing under'),
])
def test_package_wants_a_changelog_section(repo, monkeypatch, tmp_path, changelog, message):
    p = Packaging(monkeypatch)
    (repo.parent/'CHANGELOG.md').write_text(changelog.format(v=release.VERSION))
    with pytest.raises(ValueError, match=message):
        release.package(pathlib.Path('stock.zip'), tmp_path/'out')
    assert not (tmp_path/'out').exists() and not p.calls


def test_dry_run_notes_take_unreleased(repo, monkeypatch):
    monkeypatch.delenv('GITHUB_REF_TYPE', raising=False)
    (repo.parent/'CHANGELOG.md').write_text(f'## Unreleased\n\n- Next.\n\n## {release.VERSION}\n\n- Old.\n')
    assert release.notes() == '- Next.\n'


def test_a_tag_refuses_unreleased(repo, monkeypatch):
    monkeypatch.setenv('GITHUB_REF_TYPE', 'tag')
    (repo.parent/'CHANGELOG.md').write_text(f'## Unreleased\n\n- Next.\n\n## {release.VERSION}\n\n- Old.\n')
    with pytest.raises(ValueError, match="newest section isn't"):
        release.notes()


def test_notes_take_the_last_section_to_the_end(repo):
    (repo.parent/'CHANGELOG.md').write_text(f'## {release.VERSION}\n\n- Only.\n- Two.\n')
    assert release.notes() == '- Only.\n- Two.\n'


def test_package_wants_committed_inputs(repo, monkeypatch, tmp_path):
    p = Packaging(monkeypatch, status=' M tools/build.py\n')
    with pytest.raises(ValueError, match='^Commit the build inputs before packaging$'):
        release.package(pathlib.Path('stock.zip'), tmp_path/'out')
    assert not (tmp_path/'out').exists() and not p.builds


def test_package_ignores_blank_status(repo, monkeypatch, tmp_path):
    p = Packaging(monkeypatch, status=' \n')
    release.package(pathlib.Path('stock.zip'), tmp_path/'out')
    assert p.builds


def test_package_wants_identical_builds(repo, monkeypatch, tmp_path):
    p = Packaging(monkeypatch, repeat=b'other')
    with pytest.raises(ValueError, match='^Non-reproducible update$'):
        release.package(pathlib.Path('stock.zip'), tmp_path/'out')
    assert not (tmp_path/'out/update.tar').exists()


@pytest.mark.parametrize('kwargs', [dict(sources=('a', 'b')), dict(revisions=('a', 'b'))])
def test_package_wants_a_steady_source(repo, monkeypatch, tmp_path, kwargs):
    Packaging(monkeypatch, **kwargs)
    with pytest.raises(ValueError, match='^Source changed during release build$'):
        release.package(pathlib.Path('stock.zip'), tmp_path/'out')
    assert not (tmp_path/'out/release.json').exists()
