# Phase 6 — Report

## 1. Gather the facts

    KIT item summary <ID>

It prints the card, its status and branch, one line per unit (`U1 COMMITTED <sha> fix_rounds=<n> qa_attempts=<n>`), `unpushed: <count>`, `waivers: <count>` and `baseline_failed: <checks>`. Also read `ledger.md`, every unit's last `## Attempt` in `qa.md`, every `fix-<r>.md` (including those under `units/<U>/earlier-fixes-<k>/`, the rounds before a reset, and `units/<U>/discarded-<k>/`, the run before a discard), `waivers.md` if it exists, the baseline outputs of the failed checks, and the integration check outputs. Take every statement in the report from these files, not from memory.

## 2. Write report.md

Write `<dir>/report.md` from `${CLAUDE_PLUGIN_ROOT}/templates/report.md`, in Korean, with the headings exactly in this order:

- `# 보고 — <ID> <title>`
- `결과: 완료`, `결과: 일부 완료` or `결과: 중단` (one of the three, as its own line).
- `## 한 일`: one line per unit: what it does now and its commit hash.
- `## 해결한 문제`: each QA failure: the finding, its classification, what was fixed, and the ErrorLog entry (`E-<n>`). List a recurrence separately and mark it `재발`, with the entry number and why its old guard did not prevent it. Write `없음` if QA never failed.
- `## 검증 근거`: the checks that ran and their results, each pointing to its evidence file: every unit's final QA evidence (`units/<U>/evidence/qa-<n>-<name>.txt`), the integration check (`evidence/integration-<name>.txt`), and the baseline (`baseline/<name>.txt`). Every "통과" names the file that shows it. What was not verified is written as `UNVERIFIED: …`.
- `## 남은 이슈와 위험`: everything not finished or not verified, the failures that were already in the baseline (name each failing test or error, for example `test_known_broken`, with `baseline/<name>.txt`), the waivers granted, and the risks you see.
- `## 대응 방안`: for each issue and risk above, how to handle it and what decision it needs.
- `## 진행 중 내린 결정`: the decisions made without asking (from `ledger.md`) and the decisions and exceptions the user made, each with its reason.
- `## 다음`: the number of commits waiting for a push (`unpushed:`), what could follow, or `남은 일 없음`.

Run `KIT item report-check <ID>`. Exit 0 means the form is right. On exit 1, fix each `report.md: …` line and run it again.

## 3. Tell the user and stop

Post a Korean summary in the conversation: the result line, the units with their commits, the problems solved, the remaining issues (including the baseline failures), and the path of `report.md`. End by asking the user to choose one of three:

- `push`: push the work branch;
- `다음`: go on to the next card;
- `마무리`: close this card.

Then stop. Leave the card `IN_PROGRESS` until the user answers.

## 4. The user's choice

- `push`: run `git push` (with `-u origin <branch>` when the branch has no upstream); the user is asked to approve the command. Push only when the user said so, and never open or merge a pull request unless they ask for that too.
- `다음`: run `KIT item list` and propose the next card (the first `ORDERED` card, otherwise the first `TODO`), and ask whether to start it. Start nothing the user has not ordered. When they order it, begin again with SKILL.md "Choosing the card"; `references/prepare.md` step 3 decides its branch.
- `마무리`: if every unit is committed and integrated and `## 남은 이슈와 위험` lists nothing open, run `KIT item status <ID> DONE` (it refuses, with the reasons, while a unit is not committed and integrated or the report fails its check). If issues remain, keep the card open and ask whether to order a follow-up or to close it as it is. When the user decides to close it:
  - every unit is committed and integrated (only risks or baseline failures remain): `KIT item status <ID> DONE`;
  - some unit is not finished (blocked, parked, discarded or never started): `DONE` would be refused, so the choices are to keep the card open, or `KIT item status <ID> DROPPED` (closed without finishing). Before `DROPPED`, make sure `report.md` lists which units were committed (with their commits) and which were not, and run `KIT item report-check <ID>` again.
