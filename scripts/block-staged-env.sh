#!/usr/bin/env sh
# Block commits that have any .env file staged (root or subdir).
# Used by pre-commit; do not run directly unless testing.
if git diff --cached --name-only | grep -qE '(^|/)\.env$'; then
  echo "ERROR: A .env file is staged (root or subdir). Remove it before committing."
  exit 1
fi
exit 0
