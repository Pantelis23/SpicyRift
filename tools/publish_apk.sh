#!/usr/bin/env bash
# Builds the release's SpicyRift.apk on the machine that has the signing key, adds it to a draft release, and publishes that.
# The draft is made by hand before, with the other files and SHA256SUMS.txt. The key is only read by krc here.
#   tools/publish_apk.sh v0.5.0        (make publish-apk TAG=v0.5.0)
set -euo pipefail
die() { echo "error: $*" >&2; exit 1; }
TAG=${1:?usage: tools/publish_apk.sh <tag>}
REF=ced363373ab4a532f9172e61cf45c17aa6f06e1d          # KernRift v2.12.1, the compiler that a release is built with
ROOT=$(cd "$(dirname "$0")/.." && pwd)
# names that are given are those from where it was started
KERNRIFT_DIR=$(realpath -m "${KERNRIFT_DIR:-$ROOT/../KernRift}")
KEY=$(realpath -m "${SPICYRIFT_APK_KEY:-$ROOT/keys/spicyrift.key}")
KRC=${KRC:-krc}
case $KRC in */*) KRC=$(realpath -m "$KRC");; esac
cd "$ROOT"

[ -f "$KEY" ] || die "no signing key $KEY"
[ -z "$(git status --porcelain)" ] || die "there are changes that are not committed"
[ "$(git rev-parse HEAD)" = "$(git rev-parse "$TAG^{commit}")" ] || die "this is not the commit of $TAG"
ON_GITHUB=$(git ls-remote origin "refs/tags/$TAG" "refs/tags/$TAG^{}" | sort -k2 | tail -1 | cut -f1)     # ^{}: an annotated tag's commit
[ "$ON_GITHUB" = "$(git rev-parse HEAD)" ] || die "$TAG is another commit on GitHub: ${ON_GITHUB:-it is not there}"
[ "$(git -C "$KERNRIFT_DIR" rev-parse HEAD)" = "$REF" ] || die "$KERNRIFT_DIR is not at $REF"
[ -z "$(git -C "$KERNRIFT_DIR" status --porcelain --untracked-files=no)" ] || die "$KERNRIFT_DIR has changes"
[ "$(gh release view "$TAG" --json isDraft --jq .isDraft)" = true ] || die "there is no draft release $TAG"

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
gh release download "$TAG" --pattern SHA256SUMS.txt --dir "$T" || die "the draft has no SHA256SUMS.txt"
[ -s "$T/SHA256SUMS.txt" ] || die "the draft has no SHA256SUMS.txt"
# the compiler of that commit, not the one that happens to be installed
"$KRC" --arch=x86_64 --target=linux "$KERNRIFT_DIR/src/main.kr" -o "$T/krc1"
"$T/krc1" --arch=x86_64 --target=linux "$KERNRIFT_DIR/src/main.kr" -o "$T/krc"
[ "$("$T/krc" --apk-key-info="$KEY")" = "$(cat assets/apk-signing.sha256)" ] || die "$KEY is not the key of assets/apk-signing.sha256"
make apk KRC="$T/krc" SPICYRIFT_APK_KEY="$KEY"

grep -v ' [ *]SpicyRift\.apk$' "$T/SHA256SUMS.txt" > "$T/sums" || die "SHA256SUMS.txt names no other file"
sha256sum SpicyRift.apk >> "$T/sums"
mv "$T/sums" "$T/SHA256SUMS.txt"
gh release upload "$TAG" SpicyRift.apk "$T/SHA256SUMS.txt" --clobber
gh release edit "$TAG" --draft=false
