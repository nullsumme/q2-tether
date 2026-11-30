#!/bin/bash
# Runs the tests on the x86-64 test box (dev/testbox/provision.sh), which runs all of them: test/fw's
# x86-64 stand-ins and the -m32 host suites can't run on the Mac's Lima VM. The working tree is copied
# over as it is, nothing needs committing.
#   dev/test.sh          quick: only the tests for what changed since origin/main, uncommitted work included
#   dev/test.sh push     before a push: all of test/fw and test/unit, mypy, formatting, tidy on changed C
#   dev/test.sh full     before flashing: everything firmware.yml and tests.yml run, sanitizers and coverage floors
#   dev/test.sh run CMD  any command in the box's firmware/ with its venv, e.g. run pytest test/fw/test_peq.py -q
# TESTBOX names the box's ssh host (default q2-test, user dev).
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
BOX=${TESTBOX:-dev@q2-test}
TIER=${1:-quick}
[ $# -gt 0 ] && shift

cd "$REPO"
base=$(git merge-base HEAD origin/main 2>/dev/null || git rev-parse HEAD)
changed=$( { git diff --name-only "$base"; git ls-files --others --exclude-standard; } | sort -u)

# Exactly git's files (tracked, and new ones not ignored) and .git, so the box drops what was deleted here
list=$(mktemp)
trap 'rm -f "$list"' EXIT
{ echo '/.git/***'; git ls-files -co --exclude-standard | sed 's|^|/|'; } >"$list"
rsync -az --delete --delete-excluded --include='*/' --include-from="$list" --exclude='*' --prune-empty-dirs \
    "$REPO/" "$BOX:tether/"

fw=() unit=0 host=() tidy=() comp=0 all_fw=0
while read -r f; do
    [ -n "$f" ] || continue
    case $f in
    firmware/src/*.c)
        stem=$(basename "$f" .c)
        tidy+=("${f#firmware/}")
        hits=$(cd firmware && grep -l -E "\b${stem}(\.c|__)" test/fw/*.py 2>/dev/null || true)
        if [ -n "$hits" ]; then fw+=($hits); else all_fw=1; fi
        for s in test/"$stem".py; do [ -f "firmware/$s" ] && host+=("$s"); done ;;
    firmware/src/* | firmware/stock/* | firmware/test/fw/conftest.py | firmware/test/fw/host.py) all_fw=1 ;;
    firmware/test/fw/test_*.py) fw+=("${f#firmware/}") ;;
    firmware/tools/* | firmware/test/unit/* | firmware/pyproject.toml | firmware/requirements.txt) unit=1 ;;
    firmware/test/*.py) host+=("${f#firmware/}") ;;
    companion/*) comp=1 ;;
    esac
done <<<"$changed"

FW='python3 -m pytest test/fw -q -n auto --dist loadfile'
steps=()
case $TIER in
quick)
    if [ $all_fw = 1 ]; then steps+=("$FW"); elif [ ${#fw[@]} -gt 0 ]; then
        steps+=("python3 -m pytest -q -n auto --dist loadfile $(printf '%s\n' "${fw[@]}" | sort -u | tr '\n' ' ')"); fi
    [ $unit = 1 ] && steps+=("python3 -m pytest test/unit -q -n auto")
    for s in $(printf '%s\n' ${host[@]+"${host[@]}"} | sort -u); do steps+=("python3 $s"); done
    [ ${#tidy[@]} -gt 0 ] && steps+=("tools/tidy.sh ${tidy[*]}")
    [ $comp = 1 ] && steps+=("cd ../companion && ~/.cargo/bin/cargo test -q --workspace --exclude tether-companion") ;;
push)
    steps+=("$FW" "python3 -m pytest test/unit -q -n auto" "mypy tools test/unit" "mypy test/fw" "tools/format.sh --check")
    [ ${#tidy[@]} -gt 0 ] && steps+=("tools/tidy.sh ${tidy[*]}")
    for s in $(printf '%s\n' ${host[@]+"${host[@]}"} | sort -u); do steps+=("python3 $s"); done
    [ $comp = 1 ] && steps+=("cd ../companion && ~/.cargo/bin/cargo test -q --workspace --exclude tether-companion") ;;
full)
    steps+=('rm -rf ~/cov && mkdir -p ~/cov'
        "Q2_COV=~/cov PATH=\$PWD/test/coverage:\$PATH $FW"
        "Q2_FW_SANITIZE=1 ASAN_OPTIONS=detect_leaks=0:allocator_may_return_null=1 LD_PRELOAD=\$(cc -print-file-name=libasan.so) $FW"
        'for t in library_scope mp3 peq coverflow coverflow_position chapters mp3_gapless remote link hotspot build; do Q2_COV=~/cov PATH=$PWD/test/coverage:$PATH python3 test/$t.py || exit 1; done'
        'sudo mount -t tmpfs -o uid=1000,gid=1000 tmpfs /mnt/mmc && trap "sudo umount /mnt/mmc" EXIT && bash test/wifi_transfer_cgi.sh'
        'gcovr --root . --filter src/ --gcov-ignore-errors=source_not_found --txt-summary --fail-under-line 95 --fail-under-branch 82 ~/cov'
        'coverage run -m pytest test/unit -q && coverage report | tail -1'
        'mypy tools test/unit' 'mypy test/fw' 'tools/format.sh --check' 'tools/tidy.sh'
        'cd ../companion && ~/.cargo/bin/cargo test -q --workspace --exclude tether-companion') ;;
run) steps+=("$*") ;;
*) echo "usage: dev/test.sh [quick|push|full|run CMD]" >&2; exit 2 ;;
esac

if [ ${#steps[@]} -eq 0 ]; then echo "nothing to test for: ${changed:-no changes}"; exit 0; fi
script='set -e; . ~/venv/bin/activate; cd ~/tether/firmware; pip install -q -r requirements.txt -r test/unit/requirements.txt'
for s in "${steps[@]}"; do script+="; echo $(printf '%q' ">> $s"); ( $s )"; done
ssh "$BOX" "$script"
