#!/bin/bash
# Make a release of the firmware or of the app: each has its own version, changelog and tag, so either ships alone
# (protocol.md, Versioning). Stamp the version, test, commit, tag and push; the pushed tag starts
# .github/workflows/release.yml, which builds that part and leaves a draft release to publish.
#   dev/release.sh firmware 0.2.0   firmware/VERSION, firmware/CHANGELOG.md, tag fw-v0.2.0
#   dev/release.sh app 0.3.0        companion/VERSION and the app's manifests, companion/CHANGELOG.md, tag app-v0.3.0
#   dev/release.sh --check TAG      only check that the part's version files say TAG's version (the workflow runs it)
# The changelog's "## Unreleased" (or an existing "## X.Y.Z") becomes the release notes.
# SKIP_TESTS=1 skips the tests (only when the same tree has just passed them).
# Firmware versions are x.y.z, each part 0-35: firmware/tools/build.py packs them into the updater's V010t.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
cd "$REPO"
die() { echo "release: $*" >&2; exit 1; }

# Every place a part's version lives, as found now.
versions() {
    if [ "$1" = firmware ]; then
        echo "firmware/VERSION $(tr -d '[:space:]' <firmware/VERSION)"
        return
    fi
    echo "companion/VERSION $(tr -d '[:space:]' <companion/VERSION)"
    echo "companion/Cargo.toml $(sed -n 's/^version = "\(.*\)"$/\1/p' companion/Cargo.toml | head -1)"
    echo "companion/app/package.json $(sed -n 's/^  "version": "\(.*\)",$/\1/p' companion/app/package.json)"
    echo "companion/app/package-lock.json $(sed -n '3s/^  "version": "\(.*\)",$/\1/p' companion/app/package-lock.json)"
    echo "companion/app/src-tauri/tauri.conf.json $(sed -n 's/^  "version": "\(.*\)",$/\1/p' companion/app/src-tauri/tauri.conf.json)"
    for crate in tether-core tether-companion fake-q2; do
        echo "companion/Cargo.lock($crate) $(awk -v n="name = \"$crate\"" '$0 == n {getline; gsub(/version = |"/, ""); print}' companion/Cargo.lock)"
    done
}

check() {  # check PART X.Y.Z: every place says it
    local bad
    bad=$(versions "$1" | awk -v v="$2" '$2 != v')
    [ -z "$bad" ] || die "not $2 in: $(echo "$bad" | tr '\n' ' ')"
}

part_of_tag() {  # fw-v1.2.3 -> firmware, app-v1.2.3 -> app
    case $1 in
    fw-v*) echo firmware ;;
    app-v*) echo app ;;
    *) die "a release tag is fw-vX.Y.Z or app-vX.Y.Z: $1" ;;
    esac
}

if [ "${1:-}" = --check ]; then
    tag=${2:?usage: dev/release.sh --check fw-vX.Y.Z or app-vX.Y.Z}
    part=$(part_of_tag "$tag")
    check "$part" "${tag#*-v}"
    echo "release: every $part version says ${tag#*-v}"
    exit 0
fi

part=${1:?usage: dev/release.sh firmware|app X.Y.Z}
new=${2:?usage: dev/release.sh firmware|app X.Y.Z}
case $part in
firmware) prefix=fw-v dir=firmware ;;
app) prefix=app-v dir=companion ;;
*) die "release firmware or app, not $part" ;;
esac
python3 -c 'import re,sys; v=sys.argv[1]; sys.exit(not (re.fullmatch(r"(0|[1-9][0-9]?)(\.(0|[1-9][0-9]?)){2}", v) and all(int(p) < 36 for p in v.split("."))))' "$new" \
    || die "$new isn't x.y.z with each part 0-35"
[ "$(git branch --show-current)" = main ] || die "release from main"
[ -z "$(git status --porcelain)" ] || die "commit or stash your changes first"
git fetch -q --force origin main --tags || die "git fetch failed"  # --force: CI moves the dev tag on every push
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "main isn't origin/main: pull or push first"
tag=$prefix$new
git rev-parse -q --verify "refs/tags/$tag" >/dev/null && die "tag $tag exists already"
last=$(git tag -l "$prefix[0-9]*" --sort=-v:refname | head -1)
if [ -n "$last" ]; then
    [ "$(printf '%s\n%s\n' "${last#"$prefix"}" "$new" | sort -V | tail -1)" = "$new" ] && [ "${last#"$prefix"}" != "$new" ] \
        || die "$new isn't above the last $part release, ${last#"$prefix"}"
fi

# The changelog: "## Unreleased" becomes "## X.Y.Z"; either way the newest section must be X.Y.Z's and say something.
log=$dir/CHANGELOG.md
first=$(grep -m1 '^## ' "$log" || true)
if [ "$first" = "## Unreleased" ]; then
    sed -i '' "s/^## Unreleased\$/## $new/" "$log"
elif [ "$first" != "## $new" ]; then
    die "$log's newest section is \"$first\": write \"## Unreleased\" (or \"## $new\") with what changed"
fi

# Stamp the version.
echo "$new" >"$dir/VERSION"
files=("$dir/VERSION" "$log")
if [ "$part" = app ]; then
    sed -i '' "s/^version = \".*\"\$/version = \"$new\"/" companion/Cargo.toml
    sed -i '' "s/^  \"version\": \".*\",\$/  \"version\": \"$new\",/" companion/app/src-tauri/tauri.conf.json
    (cd companion/app && npm version "$new" --no-git-tag-version --allow-same-version >/dev/null)
    (cd companion && cargo update --workspace --offline -q)
    files+=(companion/Cargo.toml companion/Cargo.lock companion/app/package.json companion/app/package-lock.json
        companion/app/src-tauri/tauri.conf.json)
fi
check "$part" "$new"

if [ "${SKIP_TESTS:-0}" != 1 ]; then
    if [ "$part" = firmware ]; then dev/test.sh full; else (cd companion && cargo test -q --workspace); fi
fi

git add -A "${files[@]}"
git diff --cached --quiet || git commit -q -m "Release $part $new"
git tag -a "$tag" -m "Tether $part $new"
git push -q origin main "$tag"
echo "release: pushed $tag; the Release workflow builds it into a draft: https://github.com/nullsumme/q2-tether/releases"
