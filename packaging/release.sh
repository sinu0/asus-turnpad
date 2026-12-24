#!/usr/bin/env bash

# The steps of .github/workflows/release.yml that are more than a command:
#
#   bash packaging/release.sh check <tag>   the tag of HEAD, before the packages are built
#   bash packaging/release.sh notes <ref>   prints the notes of the release; the
#                                           links in them lead to that tag or branch

set -euo pipefail

cd "$(dirname "$(realpath "$0")")/.."

fail() {
    # GitHub shows a line like this at the top of the run.
    echo "::error::$1" >&2
    exit 1
}

check() {
    local tag=$1 version heading
    version=$(bash packaging/version.sh)
    # Before the first release tag: v0.r468, without the commit.
    [[ $version == 0.r* ]] && version=${version%.*}
    # 1.2.0+5.g...: a tag of another form, or one below the last release.
    [[ $tag == "v$version" ]] || fail "this commit is v$version, not $tag; a release has a tag like v1.2.0, above the ones before it"
    heading=$(grep -m 1 '^## ' CHANGELOG.md)
    grep -qwF "$tag" <<< "$heading" || fail "the top section of CHANGELOG.md does not name $tag in its heading"
    grep -qx "pkgver=$version" packaging/arch/PKGBUILD.release || fail "packaging/arch/PKGBUILD.release does not say pkgver=$version"
    if [[ $version != 0.r* ]]; then
        grep -qF -- "--branch $tag " README.md || fail "README.md does not say git clone --branch $tag"
    fi
    echo "$tag: the tag, CHANGELOG.md, PKGBUILD.release and README.md agree"
}

notes() {
    local changes
    changes=$(awk '/^## / { if (seen++) exit; next } seen' CHANGELOG.md)
    [[ $changes == *[![:space:]]* ]] || fail "the top section of CHANGELOG.md is empty"
    sed "s|@REF@|$1|g" packaging/release-notes.md
    printf '## Changes\n%s\n' "$changes"
}

case "${1:-}:$#" in
    check:2|notes:2) "$1" "$2" ;;
    *) sed -n '3,7p' "$0" >&2; exit 2 ;;
esac
