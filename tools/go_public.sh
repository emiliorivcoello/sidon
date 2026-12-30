#!/bin/sh
# SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
# SPDX-License-Identifier: AGPL-3.0-only
# Make the Sidon project public, in a safe order. Only the owner needs this file, and only 1 time.
#
#   sh tools/go_public.sh            show the plan and check everything. It changes nothing
#   sh tools/go_public.sh --yes      do it
#
# The rule that protects the main branch needs a public repository on a free GitHub plan. So this file makes
# the project public and protects it directly after that. If the protection fails, the project is private again.
set -eu
REPO="emiliorivcoello/sidon"
cd "$(dirname "$0")/.."
DO=0
[ "${1:-}" = "--yes" ] && DO=1

say() { printf '%s\n' "$*"; }
stop() { say "STOP: $*"; exit 1; }
run() {
  say "  gh $*"
  if [ "$DO" = 1 ]; then gh "$@" >/dev/null; fi
}

# A setting that is good to have. If it does not work, the owner can set it by hand on the page.
try() {
  say "  gh $*"
  if [ "$DO" = 1 ]; then gh "$@" >/dev/null 2>&1 || say "    This did not work. Set it by hand: https://github.com/$REPO/settings"; fi
}

say "1. Checks before the change"
gh api "repos/$REPO" --jq .permissions.admin 2>/dev/null | grep -qx true || stop "this GitHub account is not the owner of $REPO, or gh is not signed in."
[ -z "$(git status --porcelain)" ] || stop "there are changes that are not in a commit."
git fetch -q origin main
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || stop "this copy is not the same as the main version on GitHub."
python3 src/sidon/guard.py --all || stop "the guard found a private file."
python3 tools/scan_private.py || stop "the scan found personal data in the files."
python3 tools/scan_private.py --history || stop "the scan found personal data in the commits."
python3 tools/release.py --check || stop "the list of files is not up to date."
say "  Branches that become public: $(gh api "repos/$REPO/branches" --jq '[.[].name] | join(", ")')"
say "  Pull requests that become public: $(gh api "repos/$REPO/pulls?state=all&per_page=100" --jq length)"
say "  Issues that become public: $(gh api "repos/$REPO/issues?state=all&per_page=100" --jq length)"
say "  Commits that become public: $(git rev-list --count HEAD)"
say "  Runs of the automatic checks that become public: $(gh api "repos/$REPO/actions/runs?per_page=1" --jq .total_count)"
say "  Look at each of these before you go on."

say "2. Settings that work in a private project too"
run api -X PATCH "repos/$REPO" -F is_template=true -F has_wiki=false -F has_projects=false -F has_issues=true \
  -F allow_merge_commit=false -F allow_squash_merge=true -F allow_rebase_merge=true -F delete_branch_on_merge=true \
  -f description="A private personal finance tracker that your AI assistant sets up with you" \
  -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=BLANK
run api -X PUT "repos/$REPO/actions/permissions/workflow" -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false

say "3. Make it public"
run api -X PATCH "repos/$REPO" -f visibility=public
[ "$DO" = 0 ] || [ "$(gh api "repos/$REPO" --jq .visibility)" = public ] || stop "GitHub did not make the project public."

say "4. Protect the main branch"
say "  gh api -X POST repos/$REPO/rulesets --input .github/protect-main.json"
if [ "$DO" = 1 ] && ! gh api -X POST "repos/$REPO/rulesets" --input .github/protect-main.json >/dev/null; then
  gh api -X PATCH "repos/$REPO" -f visibility=private >/dev/null
  stop "the protection did not work, so the project is private again."
fi

say "5. Security of GitHub, free for a public project"
try api -X PUT "repos/$REPO/private-vulnerability-reporting"
try api -X PUT "repos/$REPO/vulnerability-alerts"
try api -X PUT "repos/$REPO/automated-security-fixes"
try api -X PUT "repos/$REPO/actions/permissions/fork-pr-contributor-approval" -f approval_policy=first_time_contributors
try api -X PATCH "repos/$REPO" -F "security_and_analysis[secret_scanning][status]=enabled" -F "security_and_analysis[secret_scanning_push_protection][status]=enabled"

if [ "$DO" = 1 ]; then
  say "Done. The project is public: https://github.com/$REPO"
  say "The rules of the main branch: $(gh api "repos/$REPO/rulesets" --jq '[.[] | .name + " (" + .enforcement + ")"] | join(", ")')"
else
  say "This was only the plan. Nothing changed. To do it: sh tools/go_public.sh --yes"
fi
