#!/usr/bin/env bash
# Pushes this project into YOUR GitHub repo (default: my_ai_portfolio/mini_project) with a meaningful commit history.
# Usage:  bash push_to_github.sh [repo_url] [folder_in_repo]
#   e.g.  bash push_to_github.sh https://github.com/srreevaishnavi3112/my_ai_portfolio.git mini_project
# Needs: git installed and you logged in to GitHub (HTTPS token / GitHub CLI / SSH).
# It copies ONLY the safe files listed below - never .streamlit/secrets.toml or .env.
set -euo pipefail

REPO_URL="${1:-https://github.com/srreevaishnavi3112/my_ai_portfolio.git}"
FOLDER="${2:-mini_project}"
SRC="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"

# Safety: refuse to continue if a real-looking Groq key is in any file we are about to publish.
if grep -rIl --exclude-dir=.git --exclude=push_to_github.sh --exclude=README.md --exclude=test_logic.py -E 'gsk_[A-Za-z0-9]{20,}' \
     "$SRC/app.py" "$SRC/core.py" "$SRC/prompts" "$SRC/tests" "$SRC/.env.example" "$SRC/.streamlit/secrets.toml.example" 2>/dev/null | grep -q .; then
  echo "STOP: a real-looking API key (gsk_...) was found in the project files. Remove it first." >&2
  exit 1
fi

git clone "$REPO_URL" "$WORK/repo"
cd "$WORK/repo"
if ! git rev-parse HEAD >/dev/null 2>&1; then git checkout -b main; fi
mkdir -p "$FOLDER"

commit_files() {  # commit_files "message" file1 file2 ...
  local msg="$1"; shift
  for f in "$@"; do
    mkdir -p "$FOLDER/$(dirname "$f")"
    cp -R "$SRC/$f" "$FOLDER/$f"
  done
  git add "$FOLDER"
  git commit -m "$msg"
}

commit_files "Add project setup: requirements, .gitignore, .env.example, secrets example" \
  requirements.txt .gitignore .env.example .streamlit/secrets.toml.example
commit_files "Add synthetic bug report dataset (110 rows) and generator with edge cases" \
  generate_data.py data/bug_reports.csv data/bug_reports_answer_key.csv
commit_files "Add AI prompts for duplicate check (v1, v2) and severity/summary" \
  prompts/duplicate_check.txt prompts/duplicate_check_v2.txt prompts/severity_summary.txt prompts/prompts.md
commit_files "Add core logic: validation, difflib candidates, module rule, grouping, AI output checks" \
  core.py
commit_files "Add Streamlit app: upload, AI duplicate check, prioritised table, downloads" \
  app.py
commit_files "Add logic tests and evaluation script for duplicate precision" \
  tests/test_logic.py evaluate.py
commit_files "Add test log and README" \
  test-log.md README.md

git push -u origin HEAD:main
echo
echo "Done. Next: deploy on https://share.streamlit.io (main file: $FOLDER/app.py) and add GROQ_API_KEY in Secrets."
