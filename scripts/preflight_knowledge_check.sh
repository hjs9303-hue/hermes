#!/usr/bin/env bash
# preflight_knowledge_check.sh
# Usage: ./preflight_knowledge_check.sh <key>
# Example: ./preflight_knowledge_check.sh model.provider
# Searches LESSON/ markdown files for the given keyword (case-insensitive) and prints a summary.
# If matches are found, it lists them and asks for confirmation to continue.
# Returns 0 if user confirms (y) or no matches, 1 if user aborts.

set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <search-keyword>"
  exit 1
fi

SEARCH_KEY="$1"
LESSON_DIR="$HOME/.hermes/governance/lessons"

if [[ ! -d "$LESSON_DIR" ]]; then
  echo "Error: Lesson directory not found: $LESSON_DIR"
  exit 1
fi

# Use grep -ril to find files containing the keyword (case-insensitive)
MATCHING_FILES=$(grep -ril -- "$SEARCH_KEY" "$LESSON_DIR" 2>/dev/null || true)

if [[ -z "$MATCHING_FILES" ]]; then
  echo "✅ No related lessons found for keyword: $SEARCH_KEY"
  exit 0
fi

echo "⚠️  Related lessons found for keyword: $SEARCH_KEY"
echo "$MATCHING_FILES" | while read -r file; do
  echo "  - $(basename "$file")"
  # Show a brief snippet: first few lines after the title, or up to 5 lines
  head -n 20 "$file" | sed -n '/^## /,/^$/p' | head -n 5 || :
  echo
done

read -rp "Continue with the operation? [y/N] " answer
case "$answer" in
  [Yy]*)
    echo "Proceeding..."
    exit 0
    ;;
  *)
    echo "Operation aborted by user."
    exit 1
    ;;
esac