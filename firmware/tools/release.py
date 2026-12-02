#!/usr/bin/env python3
"""Package a release: two builds that must match byte for byte, validated by every release suite, and the release notes
(this version's CHANGELOG.md section). .github/workflows/release.yml runs it for a pushed tag; dev/release.sh makes the tag."""
import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tarfile
from build import ROOT, VERSION, TAG, ZIP_SHA, DEMO_SHA, build, check, need, run, sha, source_sha256, version_ok

ASSET = 'update.tar'


def notes():
    """This version's section of the repo's CHANGELOG.md: its lines under `## <VERSION>`, which must be the newest. A dry
    run (no tag) also takes a newest `## Unreleased`, which dev/release.sh renames before it tags."""
    lines = (ROOT.parent/'CHANGELOG.md').read_text().splitlines()
    heads = [i for i, line in enumerate(lines) if line.startswith('## ')]
    names = [f'## {VERSION}'] + (['## Unreleased'] if os.environ.get('GITHUB_REF_TYPE') != 'tag' else [])
    check(heads and lines[heads[0]] in names, f"CHANGELOG.md's newest section isn't ## {VERSION}")
    text = '\n'.join(lines[heads[0]+1:heads[1] if len(heads) > 1 else len(lines)]).strip()
    check(text, f'CHANGELOG.md says nothing under {lines[heads[0]]}')
    return text + '\n'


def validate(directory):
    m = json.loads((directory/'manifest.json').read_text())
    check(m['version'] == TAG, 'Wrong build identity')
    check(m['input_zip_sha256'] == ZIP_SHA and m['stock_demo_sha256'] == DEMO_SHA, 'Wrong stock identity')
    # test/patch.py (below) checks the sources and the demo, stock-demo and patch.bin hashes.
    for name, key in [('rootfs.squashfs', 'rootfs_sha256'), ('update.tar', 'update_sha256')]:
        check(sha((directory/name).read_bytes()) == m[key], f'{directory/name}: hash mismatch')
    with tarfile.open(directory/'update.tar') as t:
        check(t.getnames() == ['firmware_v20.info', 'recovery-update', 'recovery-update/xImage',
                               'recovery-update/rootfs.squashfs'], 'Unexpected update members')
        info = need(t.extractfile('firmware_v20.info'), 'Unreadable firmware_v20.info').read().decode().splitlines()
        check(info[:2] == ['Shanling Q2', TAG] and len(info) == 4, 'Wrong update identity')
        for line, name, key in zip(info[2:], ['recovery-update/xImage', 'recovery-update/rootfs.squashfs'],
                                  ['kernel_sha256', 'rootfs_sha256']):
            data = need(t.extractfile(name), f'Unreadable {name}').read()
            check(line.split() == [hashlib.md5(data).hexdigest(), name] and sha(data) == m[key], 'Update payload mismatch')
    suites(directory)


def suites(directory):
    """Every release suite at once. Each is a process of its own that only reads the build (the player suites work
    in folders of their own under it), so together they take the longest one's time, the MIPS suite's."""
    runs = [(test, subprocess.Popen([sys.executable, ROOT/f'test/{test}.py', *map(str, args)]))
            for test, *args in (('peq',), ('build', '--build', directory), ('patch', directory),
                                ('playback', directory), ('m4b', directory), ('ldac', directory),
                                ('id3', directory), ('headset_io', directory), ('bluealsa', directory),
                                ('coverflow',), ('mp3',), ('mp3_gapless',),
                                ('mp3_gapless_player', directory), ('player_seam', directory), ('bt_resample', directory),
                                ('xfade_player', directory), ('hci_natural', directory),
                                ('hci_ao', directory), ('hci_wait', directory),
                                ('remote',))]
    failed = [f'test/{test}.py' for test, suite in runs if suite.wait()]
    check(not failed, f'Failed: {", ".join(failed)}')


def package(stock, out):
    check(version_ok(VERSION), f'VERSION must be x.y.z, each part 0-35: {VERSION}')
    check(not out.exists(), 'Release output must be a fresh directory')
    text = notes()  # before anything is built
    check(not run('git', '-C', ROOT, 'status', '--porcelain', '--', 'src', 'stock', 'tools', 'assets', 'test', 'requirements.txt',
                     '../VERSION').strip(),
          'Commit the build inputs before packaging')
    out.mkdir(parents=True)
    source = source_sha256()
    revision = run('git', '-C', ROOT, 'rev-parse', 'HEAD').strip()
    for suffix in ('', '-repeat'):
        build(stock, out/('build'+suffix), ROOT/'assets/boot-logo.jpg')
    # The byte comparison below proves the repeat build; validate the first only.
    validate(out/'build')
    data = (out/'build/update.tar').read_bytes()
    check(data == (out/'build-repeat/update.tar').read_bytes(), 'Non-reproducible update')
    (out/ASSET).write_bytes(data)
    checksums = {ASSET: sha(data)}
    check(source == source_sha256() and revision == run('git', '-C', ROOT, 'rev-parse', 'HEAD').strip(),
          'Source changed during release build')
    (out/'release-notes.md').write_text(text)
    record = dict(tag='v'+VERSION, revision=revision, source_sha256=source, assets=checksums)
    (out/'release.json').write_text(json.dumps(record, indent=2)+'\n')
    print(f'Validated and reproducible: {out}')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('zip', type=pathlib.Path)
    ap.add_argument('--out', type=pathlib.Path, required=True)
    a = ap.parse_args()
    try:
        # Validation runs the MIPS suite, so fail before two builds, not after them.
        check(importlib.util.find_spec('unicorn') is not None,
              'Release validation needs the requirements.txt environment: pip install -r requirements.txt')
        package(a.zip, a.out.resolve())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        ap.error(str(exc))
