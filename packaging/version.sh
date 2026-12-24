#!/usr/bin/env bash

# Prints the version of the packages built from a commit of this clone
# (default: HEAD), for deb/build.sh, rpm/build.sh, arch/PKGBUILD and release.sh:
#
#   1.2.0              the release with the tag v1.2.0
#   1.2.0+5.gabcdef1   five commits after it
#   0.r468.f691e70     no release tag yet: the number of commits
#
# Each sorts above the ones before it, for apt, dnf and pacman.

set -euo pipefail

# Turnpad's history begins with that of asus-dialpad-driver, whose tags
# (v1.0.0 to v2.7.0) a clone can have too. Only a tag that contains this
# commit, "Rename to asus-turnpad", is one of ours.
OWN_COMMIT=5ac5aae0d5645384dea2bd0b06e0968734ad980f

cd "$(dirname "$(realpath "$0")")"
COMMIT=$(git rev-parse --verify "${1:-HEAD}^{commit}")
if [[ $(git rev-parse --is-shallow-repository) == true ]]; then
    echo "This clone is shallow: the version counts all commits and would be too low. Run: git fetch --unshallow" >&2
    exit 1
fi

HASH=$(git rev-parse --short=7 "$COMMIT")
TAG=$(git tag --list --merged "$COMMIT" --contains "$OWN_COMMIT" 2>/dev/null \
    | grep -xE 'v[1-9][0-9]*\.[0-9]+\.[0-9]+' | sort -V | tail -n 1) || true
if [[ -z $TAG ]]; then
    echo "0.r$(git rev-list --count "$COMMIT").$HASH"
    exit
fi
SINCE=$(git rev-list --count "refs/tags/$TAG..$COMMIT")
if [[ $SINCE == 0 ]]; then
    echo "${TAG#v}"
else
    echo "${TAG#v}+$SINCE.g$HASH"
fi
