#!/usr/bin/env bash
set -euo pipefail
repo="${1:?upstream owner/repository required}"
major="${2:?supported major required}"
floor="${3:?minimum qualified tag required}"
[[ "$repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]
[[ "$major" =~ ^(0|[1-9][0-9]*)$ ]]
family="^v${major}\.[0-9]+\.[0-9]+$"
[[ "$floor" =~ $family ]]
latest="$(gh api "repos/$repo/releases/latest" --jq .tag_name)"
[[ "$latest" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "::error::Unexpected upstream stable tag"; exit 1; }
review=false
if [[ "$latest" =~ $family ]]; then
  tag="$latest"
else
  review=true
  tags="$(gh api --paginate "repos/$repo/releases?per_page=100" --jq '.[] | select(.draft == false and .prerelease == false) | .tag_name')"
  tag="$(printf '%s\n' "$tags" | grep -E "$family" | sort -V | tail -n 1)" || { echo "::error::No stable release in the supported family"; exit 1; }
fi
[[ "$tag" =~ $family ]]
[[ "$(printf '%s\n' "$tag" "$floor" | sort -V | tail -n 1)" == "$tag" ]] || { echo "::error::Refusing to downgrade below the qualified release"; exit 1; }
printf 'tag=%s\nversion=%s\nlatest=%s\nreview_required=%s\n' "$tag" "${tag#v}" "$latest" "$review" >> "$GITHUB_OUTPUT"
printf 'Official latest: `%s`\n\nCompatible release under test: `%s`\n\n' "$latest" "$tag" >> "$GITHUB_STEP_SUMMARY"
if [[ "$review" == true ]]; then
  echo "::notice::Upstream major change requires migration review; rolling publication disabled."
  echo "Migration review required. Only the supported contract is tested; the newer major release is not qualified. Rolling publication is disabled." >> "$GITHUB_STEP_SUMMARY"
fi
printf 'UPSTREAM_SELECTION latest=%s selected=%s review_required=%s\n' "$latest" "$tag" "$review"
