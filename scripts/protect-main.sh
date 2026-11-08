#!/bin/sh
# Turn on server-side protection for main: every change must arrive by pull request.
# Needs GitHub Pro for a private repo (free with the GitHub Student Developer Pack).
# Run from anywhere with an authenticated gh CLI:   sh scripts/protect-main.sh
#
# REVIEWS: number of approvals a PR needs before merging (0 = PR required, no approval).
# Admins can still bypass in an emergency (enforce_admins=false).
set -eu
REPO="${REPO:-cg05dev/touchalytics}"
REVIEWS="${REVIEWS:-0}"

gh api -X PUT "repos/$REPO/branches/main/protection" --input - <<EOF
{
  "required_status_checks": null,
  "enforce_admins": false,
  "required_pull_request_reviews": {
    "required_approving_review_count": $REVIEWS,
    "dismiss_stale_reviews": true
  },
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
EOF
echo "main is protected on $REPO (PR required, $REVIEWS approval(s), no force-push/delete)."
