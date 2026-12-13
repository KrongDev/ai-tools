#!/bin/sh
# Make a small git repository for rehearsing the order flow.
# Usage: sh tests/rehearsal/make-practice-repo.sh DIR
# The last line of the output is the absolute path of DIR.
set -eu

if [ "$#" -ne 1 ]; then
    echo "usage: make-practice-repo.sh DIR" >&2
    exit 2
fi
DIR=$1
if [ -e "$DIR" ] && [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
    echo "make-practice-repo: $DIR is not empty" >&2
    exit 1
fi
mkdir -p "$DIR"
DIR=$(cd "$DIR" && pwd -P)
cd "$DIR"

git init -q
git symbolic-ref HEAD refs/heads/main
git config user.name "geon-kit practice"
git config user.email "practice@example.invalid"

# The Python check.test runs: python3, or the py launcher where python3 does not start
# (on Windows python3 is often the Microsoft Store placeholder, which only prints a hint).
TEST_PYTHON=python3
if ! python3 -c 'import sys' > /dev/null 2>&1 && py -3 -c 'import sys' > /dev/null 2>&1; then
    TEST_PYTHON="py -3"
fi

# The project space is ignored before anything else is written into it.
mkdir .geon-kit
printf '*\n' > .geon-kit/.gitignore
cat > .geon-kit/profile.md <<EOF
---
name: practice
base_branch: main
protected_branches: main
branch_pattern: feature/{slug}
commit_convention: Conventional Commits, 한국어 설명
check.format:
check.lint:
check.build:
check.test: $TEST_PYTHON -m unittest -v 2>&1
check.integration:
conventions:
---
# 프로젝트 프로필

연습 저장소의 프로필이다.
EOF

printf '__pycache__/\n*.pyc\n' > .gitignore

cat > calc.py <<'EOF'
def add(a, b):
    return a + b
EOF

cat > test_calc.py <<'EOF'
import unittest

from calc import add


class CalcTest(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)

    def test_known_broken(self):
        # Fails on purpose: the baseline must record it as a pre-existing failure.
        self.assertEqual(add(2, 2), 5)


if __name__ == "__main__":
    unittest.main()
EOF

git add .gitignore calc.py test_calc.py
git commit -q -m "chore: 연습 저장소 시작"
git checkout -q -b feature/practice

echo "$DIR"
