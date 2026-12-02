#!/usr/bin/env python3
"""An update channel's manifest: firmware-<channel>.json or app-<channel>.json, which the workflows put on the
`updates` release (.github/workflows/channels.yml). The Q2's Software Update (firmware/src/ui/system/update.c) reads
the firmware's; every value is a JSON string, as the Q2's cJSON reads strings alone.
  dev/channel-manifest.py firmware BUILD_DIR URL   BUILD_DIR: tools/build.py's --out (update.tar, manifest.json)
  dev/channel-manifest.py app CHANNEL VERSION BUILD BASE FILE...  the app's files, downloadable at BASE/<name>;
      each one's computer (platforms: macos, windows-x64) comes from its name, for Q2-Tether's own updater
      (companion/core/src/update.rs)
  dev/channel-manifest.py notes CHANGELOG VERSION      that version's section of a changelog, as release notes
Prints the JSON (or the notes)."""
import hashlib
import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PROTOCOL = '1'  # protocol.md's version, hello's "tether": what this repo's firmware speaks and its app understands


def firmware(build_dir, url):
    build = pathlib.Path(build_dir)
    m = json.loads((build/'manifest.json').read_text())
    data = (build/'update.tar').read_bytes()
    version = (REPO/'firmware/VERSION').read_text().strip()
    channel = m['channel']
    assert channel in ('stable', 'dev') and hashlib.sha256(data).hexdigest() == m['update_sha256'], 'not a channel build'
    return dict(channel=channel, version=version if channel == 'stable' else f"{version} dev {m['build_number']}",
                code=m['version'], build=str(m['build_number']), url=url, size=str(len(data)),
                sha256=m['update_sha256'], tether=PROTOCOL)


PLATFORMS = {'-macos.zip': 'macos', '-windows-x64.exe': 'windows-x64'}


def app(channel, version, build, base, *files):
    assert channel in ('stable', 'dev'), channel
    platforms = {}
    for f in map(pathlib.Path, files):
        key = next(v for k, v in PLATFORMS.items() if f.name.endswith(k))
        data = f.read_bytes()
        platforms[key] = dict(url=f'{base}/{f.name}', size=str(len(data)), sha256=hashlib.sha256(data).hexdigest())
    return dict(channel=channel, version=version, build=str(build), files=[p['url'] for p in platforms.values()],
                platforms=platforms, tether=PROTOCOL)


def notes(changelog, version):
    lines = pathlib.Path(changelog).read_text().splitlines()
    heads = [i for i, line in enumerate(lines) if line.startswith('## ')] + [len(lines)]
    at = next(i for i in heads[:-1] if lines[i] == f'## {version}')
    text = '\n'.join(lines[at+1:heads[heads.index(at)+1]]).strip()
    assert text, f'{changelog} says nothing under ## {version}'
    return text


if __name__ == '__main__':
    kind, *args = sys.argv[1:]
    if kind == 'notes':
        print(notes(*args))
    else:
        print(json.dumps({'firmware': firmware, 'app': app}[kind](*args), indent=2))
