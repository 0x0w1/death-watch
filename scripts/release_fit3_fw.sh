#!/usr/bin/env bash
# Fit3 firmware-mode release: build the package of a tagged commit from your stock firmware and upload it to Google Drive.
# The package holds Samsung's firmware, so it is never attached to a GitHub release or committed: Drive (the project's Google account) is where it goes.
#
#   scripts/release_fit3_fw.sh <stock-aza3.bin> [--build-only] [--upload-existing] [--allow-dirty]      # make fit3-fw-release STOCK=...
#
# --build-only       stop after building and checking; no upload
# --upload-existing  upload what this script already built for the current tag (no rebuild)
# --allow-dirty      build uncommitted changes (name gets "-dirty"; never uploaded)
# --variant test1    a test package instead of the release: every stock language pack and no image file at all (the stock layout: tells whether the image
#                    files stop the install)
# --variant test2    every stock language pack and the image files of theme 0 only (29 new files, 2.6 MB on the watch: tells new files from free space)
#                    Every package keeps the Bluetooth patches (the watch stays flashable from a PC; v0.5.0, the last one a watch installed before v0.8.2, had them).
#                    Test packages may be 10 MiB .. 40 MiB.
#
# A release package must be 10 MiB (what fit3-toolkit f3_flash.py accepts) .. 12 MB (DW_FW_MAX_BYTES).
# Drive layout: DeathWatch/<tag> in My Drive (DW_GDRIVE_FOLDER), made on first use, with
#   deathwatch-fw-<tag>.bin, its .sha256 and deathwatch-fw-<tag>.build-info.json.
# Needs: arm-none-eabi-gcc, the fit3-toolkit checkout (FIT3_TOOLKIT), python3 with Pillow and numpy, and gcloud signed in to the
# project account with Drive access (the upload uses the Drive REST API with curl, not any other client):
#   gcloud auth login <account> --enable-gdrive-access
set -euo pipefail
account=${DW_GDRIVE_ACCOUNT:-rootsik1221@gmail.com}
# Package size: fit3-toolkit f3_flash.py takes 10 MiB .. 40 MiB; this project keeps a release at most 12 MB (English and Korean, the CRT animations).
size_min=$((10 << 20)) size_max=${DW_FW_MAX_BYTES:-12000000}
folder_root=${DW_GDRIVE_FOLDER:-DeathWatch}
stock="" upload=1 existing=0 allow_dirty=0 variant=""
args=()
while (($#)); do if [[ "$1" == --variant ]]; then args+=("--variant=${2:-}"); shift 2; else args+=("$1"); shift; fi; done
for arg in "${args[@]}"; do
  case "$arg" in
    --build-only) upload=0 ;;
    --upload-existing) existing=1 ;;
    --allow-dirty) allow_dirty=1 ;;
    --variant=*) variant=${arg#--variant=} ;;
    -*) echo "unknown option: $arg" >&2; exit 2 ;;
    *) [[ -z "$stock" ]] || { echo "one stock package only" >&2; exit 2; }; stock=$arg ;;
  esac
done
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$here/.." && pwd)
fail() { echo "release_fit3_fw: $*" >&2; exit 1; }
json() { python3 -I -c 'import json,sys
v=json.load(sys.stdin)
for k in sys.argv[1].split("."):
    v = v[int(k)] if isinstance(v, list) else (v or {}).get(k)
print("" if v is None else v)' "$1"; }

# 1. Source state: a release package must be traceable to a tag.
dirty=""
if [[ -n "$(git -C "$repo" status --porcelain -- fit3 scripts Makefile)" ]]; then
  ((allow_dirty)) || fail "uncommitted changes under fit3/, scripts/ or Makefile; commit first or pass --allow-dirty"
  dirty="-dirty"; upload=0
fi
tag=$(git -C "$repo" tag --points-at HEAD --list 'v[0-9]*.[0-9]*.[0-9]*' | sort -V | tail -1)
if [[ -z "$tag" ]]; then
  ((allow_dirty)) || fail "HEAD has no vX.Y.Z tag: release it first (the package of a release is built from its tag)"
  tag="untagged"
fi
case "$variant" in
  "") build_args=(--languages en,ko --no-bluetooth-patches); bt=False;  langs="en,ko"; images="all" ;;
  test1) build_args=(--languages all --no-fx); bt=True; langs="all"; images="none"; size_max=$((40 << 20)) ;;
  test2) build_args=(--languages all --fx-themes 0); bt=True; langs="all"; images="theme 0"; size_max=$((40 << 20)) ;;
  *) fail "unknown --variant $variant (test1, test2)" ;;
esac
name="deathwatch-fw-$tag$dirty${variant:+-$variant}"
out="$repo/build/fit3/release"
folder_path="$folder_root/$tag"

# 2. Drive access first, so a build does not end in an auth error.
drive_token() { gcloud auth print-access-token --account="$account" 2>/dev/null; }
# curl for the Drive API: prints the body of a 2xx answer. gcloud's OAuth client shares a per-minute request quota, so a 403 about a rate limit or quota, a 429,
# a 5xx or a failed connection is retried with a growing pause; any other answer stops with its message.
dcurl() {
  local attempt code tmp
  tmp=$(mktemp)
  for attempt in 1 2 3 4 5 6; do
    code=$(curl -sS -o "$tmp" -w '%{http_code}' "$@") || code=000
    if [[ "$code" == 2?? ]]; then cat "$tmp"; rm -f "$tmp"; return 0; fi
    if [[ "$code" == 429 || "$code" == 5?? || "$code" == 000 ]] || { [[ "$code" == 403 ]] && grep -qiE 'ratelimit|quota' "$tmp"; }; then
      sleep $((attempt * attempt)); continue
    fi
    break
  done
  echo "release_fit3_fw: Drive API HTTP $code: $(head -c 300 "$tmp" | tr -d '\n')" >&2; rm -f "$tmp"; return 1
}
if ((upload)); then
  command -v gcloud >/dev/null || fail "gcloud is not installed (brew install --cask google-cloud-sdk)"
  token=$(drive_token) || fail "sign in: gcloud auth login $account --enable-gdrive-access"
  who=$(dcurl -H "Authorization: Bearer $token" "https://www.googleapis.com/drive/v3/about?fields=user(emailAddress)" | json user.emailAddress) || who=""
  [[ -n "$who" ]] || fail "no Drive access for $account; run: gcloud auth login $account --enable-gdrive-access"
  [[ "$who" == "$account" ]] || fail "Drive token belongs to $who, not $account"
fi

# 3. Build and check (or reuse what was built for this tag).
if ((existing)); then
  [[ -f "$out/$name.bin" && -f "$out/$name.build-info.json" ]] || fail "no build $name in $out; build it first"
  echo "Using the build: $out/$name.bin"
else
  [[ -n "$stock" && -f "$stock" ]] || fail "give the stock package R390XXU0AZA3 (stock-aza3.bin)"
  stock_sha=$(shasum -a 256 "$stock" | cut -d' ' -f1)
  [[ "$stock_sha" == 25e692badec82afe111c517c19c5dbdb1d28c8558c2b027143c43f5c8d05998a ]] || fail "$stock is not the stock R390XXU0AZA3 package (SHA-256 $stock_sha)"
  "$here/fetch_fit3_fonts.sh" >/dev/null || fail "the fonts could not be fetched (scripts/fetch_fit3_fonts.sh)"
  python3 -I "$here/gen_fit3_fonts.py" --check >/dev/null || fail "fit3/fw/fonts.h is out of date: run make fit3-fonts"
  python3 -I "$here/test_build_fit3_fw.py" >/dev/null 2>&1 || fail "scripts/test_build_fit3_fw.py fails"
  mkdir -p "$out"
  python3 -I "$here/build_fit3_fw.py" "$stock" "$out/$name.bin" "${build_args[@]}" >/dev/null || fail "build_fit3_fw.py failed (it runs validate_fwd.py on the package)"
  size=$(wc -c < "$out/$name.bin" | tr -d ' ')
  ((size >= size_min && size <= size_max)) || fail "$name.bin is $size bytes: a release must be $size_min..$size_max bytes"
  (cd "$out" && shasum -a 256 "$name.bin" > "$name.bin.sha256")
  python3 -I - "$out/$name.build-info.json" "$tag" "$(git -C "$repo" rev-parse HEAD)" "$dirty" "$stock_sha" "$out/$name.bin" "$variant" "$langs" "$images" "$bt" <<'PY'
import datetime, hashlib, json, os, sys
f, tag, commit, dirty, stock, pkg, variant, langs, images, bt = sys.argv[1:]
json.dump(dict(version=tag, commit=commit, dirty=bool(dirty), firmware="R390XXU0AZA3", stock_sha256=stock,
               sha256=hashlib.sha256(open(pkg, "rb").read()).hexdigest(), size=os.path.getsize(pkg),
               variant=variant or "release", languages=langs, image_files=images, helmet_types=["ASSAULT", "VANGUARD", "HEAVY", "GREY KNIGHT", "STEEL CHAOS", "SKULL"],
               bluetooth_patches=(bt == "True"), built_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")),
          open(f, "w"), indent=2); open(f, "a").write("\n")
PY
  echo "Built and checked: $out/$name.bin"
fi
((upload)) || exit 0
(cd "$out" && shasum -a 256 -c "$name.bin.sha256" >/dev/null) || fail "checksum of $name.bin changed"

# 4. Upload to the Drive folder (made on first use), checking each file.
token=$(drive_token)
q_quote() { python3 -I -c 'import sys; print("\x27" + sys.argv[1].replace("\\", "\\\\").replace("\x27", "\\\x27") + "\x27")' "$1"; }
lookup_child() {                                                   # Drive allows duplicate names: refuse to guess
  local parent=$1 name=$2 mime=$3 q result
  q="$(q_quote "$parent") in parents and name=$(q_quote "$name") and trashed=false"
  [[ -z "$mime" ]] || q="$q and mimeType=$(q_quote "$mime")"
  result=$(dcurl -G -H "Authorization: Bearer $token" \
    --data-urlencode "q=$q" --data-urlencode 'fields=nextPageToken,files(id,md5Checksum,webViewLink)' \
    'https://www.googleapis.com/drive/v3/files') || return 1
  python3 -I -c 'import json,sys
v=json.load(sys.stdin); fs=v.get("files")
if not isinstance(fs, list) or v.get("nextPageToken") or len(fs) > 1: sys.exit(1)
if fs: print(json.dumps(fs[0]))' <<<"$result"
}
ensure_folder() {
  local parent=root part entry id
  local -a parts
  IFS=/ read -r -a parts <<<"$1"
  for part in "${parts[@]}"; do
    entry=$(lookup_child "$parent" "$part" application/vnd.google-apps.folder) || fail "cannot uniquely resolve Drive folder $part"
    if [[ -n "$entry" ]]; then
      id=$(json id <<<"$entry")
    else
      id=$(dcurl -X POST -H "Authorization: Bearer $token" -H "Content-Type: application/json" \
        -d "$(python3 -I -c 'import json,sys; print(json.dumps(dict(name=sys.argv[1], mimeType="application/vnd.google-apps.folder", parents=[sys.argv[2]])))' "$part" "$parent")" \
        "https://www.googleapis.com/drive/v3/files?fields=id" | json id) || return 1
      entry=$(lookup_child "$parent" "$part" application/vnd.google-apps.folder) || fail "ambiguous new Drive folder $part"
      [[ "$(json id <<<"$entry")" == "$id" ]] || fail "Drive folder verification failed: $part"
    fi
    [[ -n "$id" ]] || fail "missing Drive folder: $part"
    parent=$id
  done
  echo "$parent"
}
folder=$(ensure_folder "$folder_path")
upload_file() {
  local file=$1 mime=$2 meta location result existing expected
  expected=$(md5 -q "$file" 2>/dev/null || md5sum "$file" | cut -d' ' -f1) || return 1
  existing=$(lookup_child "$folder" "$(basename "$file")" "") || fail "cannot uniquely resolve $file in Drive"
  if [[ -n "$existing" ]]; then
    [[ "$(json md5Checksum <<<"$existing")" == "$expected" ]] || fail "existing Drive file differs: $file"
    json webViewLink <<<"$existing"
    return
  fi
  meta=$(python3 -I -c 'import json,sys; print(json.dumps(dict(name=sys.argv[1], parents=[sys.argv[2]])))' "$(basename "$file")" "$folder")
  local hdr; hdr=$(mktemp)
  dcurl -D "$hdr" -X POST \
    -H "Authorization: Bearer $token" -H "Content-Type: application/json; charset=UTF-8" \
    -H "X-Upload-Content-Type: $mime" -d "$meta" \
    "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id,webViewLink,md5Checksum,parents" >/dev/null || fail "Drive refused to start an upload for $file"
  location=$(awk 'tolower($1)=="location:"{print $2}' "$hdr" | tr -d '\r'); rm -f "$hdr"
  [[ -n "$location" ]] || fail "Drive did not start an upload for $file"
  result=$(dcurl -X PUT -H "Authorization: Bearer $token" -H "Content-Type: $mime" --data-binary @"$file" "$location") || fail "upload of $file failed"
  [[ "$(json parents.0 <<<"$result")" == "$folder" ]] || fail "upload destination mismatch: $file"
  [[ "$(json md5Checksum <<<"$result")" == "$expected" ]] || fail "checksum mismatch after uploading $file"
  json webViewLink <<<"$result"
}
link=$(upload_file "$out/$name.bin" application/octet-stream)
upload_file "$out/$name.bin.sha256" text/plain >/dev/null
upload_file "$out/$name.build-info.json" application/json >/dev/null
[[ -n "$link" ]] || fail "missing package link"
echo "Uploaded to Google Drive ($account / $folder_path): $link"
