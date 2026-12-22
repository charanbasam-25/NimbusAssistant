
#!/bin/sh

# Usage: <command> 2>&1 | scripts/share.sh [name]

# Saves the piped output to review/<name>.txt, then commits and pushes only that file.

set -eu

name="${1:-latest}"

out="review/$name.txt"

mkdir -p review

{ echo "# $(date -u +%Y-%m-%dT%H:%M:%SZ) at $(git rev-parse --short HEAD)"; cat; } > "$out"

if grep -Eq 'sk-[A-Za-z0-9_-]{16,}|OPENAI_API_KEY=|PRIVATE KEY' "$out"; then

echo "Refused: output looks like it contains a secret. Nothing was committed."

rm -f "$out"; exit 1

fi

git add -- "$out"

git commit -q -m "review: $name" -- "$out"

git push -q

echo "Shared $out in commit $(git rev-parse --short HEAD)"

