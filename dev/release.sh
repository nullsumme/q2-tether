#!/bin/bash
# Make a release: stamp the version everywhere, test, commit, tag and push. The pushed tag starts
# .github/workflows/release.yml, which builds update.tar and the app and leaves a draft release to publish by hand.
#   dev/release.sh 0.2.0          release 0.2.0: CHANGELOG.md's "## Unreleased" (or an existing "## 0.2.0") becomes its notes
#   dev/release.sh --check v0.2.0 only check that VERSION, the app's manifests and the tag all say 0.2.0 (the workflow runs it)
# SKIP_TESTS=1 skips dev/test.sh full (only when the same tree has just passed it).
# Versions are x.y.z, each part 0-35: firmware/tools/build.py packs them into the updater's V010t.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
cd "$REPO"
die() { echo "release: $*" >&2; exit 1; }

# Every place the version lives, as found now.
versions() {
    echo "VERSION $(tr -d '[:space:]' <VERSION)"
    echo "companion/Cargo.toml $(sed -n 's/^version = "\(.*\)"$/\1/p' companion/Cargo.toml | head -1)"
    echo "companion/app/package.json $(sed -n 's/^  "version": "\(.*\)",$/\1/p' companion/app/package.json)"
    echo "companion/app/package-lock.json $(sed -n '3s/^  "version": "\(.*\)",$/\1/p' companion/app/package-lock.json)"
    echo "companion/app/src-tauri/tauri.conf.json $(sed -n 's/^  "version": "\(.*\)",$/\1/p' companion/app/src-tauri/tauri.conf.json)"
    for crate in tether-core tether-companion fake-q2; do
        echo "companion/Cargo.lock($crate) $(awk -v n="name = \"$crate\"" '$0 == n {getline; gsub(/version = |"/, ""); print}' companion/Cargo.lock)"
    done
}

check() {  # check X.Y.Z: every place says it
    local bad
    bad=$(versions | awk -v v="$1" '$2 != v')
    [ -z "$bad" ] || die "not $1 in: $(echo "$bad" | tr '\n' ' ')"
}

if [ "${1:-}" = --check ]; then
    tag=${2:?usage: dev/release.sh --check vX.Y.Z}
    [[ $tag == v* ]] || die "a release tag starts with v: $tag"
    check "${tag#v}"
    echo "release: every version says ${tag#v}"
    exit 0
fi

new=${1:?usage: dev/release.sh X.Y.Z}
python3 -c 'import re,sys; v=sys.argv[1]; sys.exit(not (re.fullmatch(r"(0|[1-9][0-9]?)(\.(0|[1-9][0-9]?)){2}", v) and all(int(p) < 36 for p in v.split("."))))' "$new" \
    || die "$new isn't x.y.z with each part 0-35"
[ "$(git branch --show-current)" = main ] || die "release from main"
[ -z "$(git status --porcelain)" ] || die "commit or stash your changes first"
git fetch -q origin main --tags
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "main isn't origin/main: pull or push first"
git rev-parse -q --verify "refs/tags/v$new" >/dev/null && die "tag v$new exists already"
last=$(git tag -l 'v[0-9]*' --sort=-v:refname | head -1)
if [ -n "$last" ]; then
    [ "$(printf '%s\n%s\n' "${last#v}" "$new" | sort -V | tail -1)" = "$new" ] && [ "${last#v}" != "$new" ] \
        || die "$new isn't above the last release, ${last#v}"
fi

# CHANGELOG.md: "## Unreleased" becomes "## X.Y.Z"; either way the newest section must be X.Y.Z's and say something.
first=$(grep -m1 '^## ' CHANGELOG.md || true)
if [ "$first" = "## Unreleased" ]; then
    sed -i '' "s/^## Unreleased\$/## $new/" CHANGELOG.md
elif [ "$first" != "## $new" ]; then
    die "CHANGELOG.md's newest section is \"$first\": write \"## Unreleased\" (or \"## $new\") with what changed"
fi

# Stamp the version.
echo "$new" >VERSION
sed -i '' "s/^version = \".*\"\$/version = \"$new\"/" companion/Cargo.toml
sed -i '' "s/^  \"version\": \".*\",\$/  \"version\": \"$new\",/" companion/app/src-tauri/tauri.conf.json
(cd companion/app && npm version "$new" --no-git-tag-version --allow-same-version >/dev/null)
(cd companion && cargo update --workspace --offline -q)
check "$new"

[ "${SKIP_TESTS:-0}" = 1 ] || dev/test.sh full

git add -A VERSION CHANGELOG.md companion/Cargo.toml companion/Cargo.lock companion/app/package.json \
    companion/app/package-lock.json companion/app/src-tauri/tauri.conf.json
git diff --cached --quiet || git commit -q -m "Release $new"
git tag -a "v$new" -m "Tether $new"
git push -q origin main "v$new"
echo "release: pushed v$new; the Release workflow builds it into a draft: https://github.com/nullsumme/q2-tether/releases"
