# Phase 6 — Report

## 1. Gather the facts

    KIT item summary <ID>

It prints the card, its status and branch, one line per unit (`U1 COMMITTED <sha> fix_rounds=<n> qa_attempts=<n>`; the sha is `-` for an extra unit that needed no change, and for a unit not committed), `unpushed: <count>`, `waivers: <count>` and `baseline_failed: <checks>`. Also read `ledger.md`, every unit's last `## Attempt` in `qa.md`, every `fix-<r>.md` (including those under `units/<U>/earlier-fixes-<k>/`, the rounds before a reset, and `units/<U>/discarded-<k>/`, the run before a discard), `units/<U>/answers.md` where it exists, `waivers.md` if it exists, the baseline outputs of the failed checks, and the integration check outputs. Take every statement in the report from these files, not from memory.

## 2. Write report.md

Write `<dir>/report.md` from `${CLAUDE_PLUGIN_ROOT}/templates/report.md`, in Korean, with the headings exactly in this order:

- `# 보고 — <ID> <title>`
- `결과: 완료`, `결과: 일부 완료` or `결과: 중단` (one of the three, as its own line).
- `## 한 일`: one line per unit: what it does now and its commit hash (`-` for an extra unit that needed no change).
- `## 해결한 문제`: each QA failure, and each commit a repository hook refused: the finding, its classification, what was fixed, and the ErrorLog entry (`E-<n>`). List a recurrence separately and mark it `재발`, with the entry number and why its old guard did not prevent it. Write `없음` if QA never failed.
- `## 검증 근거`: the checks that ran and their results, each pointing to its evidence file: every unit's final QA evidence (`units/<U>/evidence/qa-<n>-<name>.txt`), the integration check (`evidence/integration-<name>.txt`), and the baseline (`baseline/<name>.txt`). Every "통과" names the file that shows it. What was not verified is written as `UNVERIFIED: …`.
- `## 남은 이슈와 위험`: everything not finished or not verified (a unit the user left, a parked or blocked unit, each named), the failures that were already in the baseline (name each failing test or error, for example `test_known_broken`, with `baseline/<name>.txt`), the waivers granted, the files a commit hook changed after QA passed (`ledger.md`: `commit hooks changed the content after PASS: …`), and the risks you see.
- `## 대응 방안`: for each issue and risk above, how to handle it and what decision it needs.
- `## 진행 중 내린 결정`: the decisions made without asking (from `ledger.md`), the answers recorded for agents' questions, and the decisions and exceptions the user made, each with its reason.
- `## 다음`: the number of commits waiting for a push (`unpushed:`), what could follow, or `남은 일 없음`.

Run `KIT item report-check <ID>`. Exit 0 means the form is right. On exit 1, fix each `report.md: …` line and run it again.

## 3. Tell the user and stop

Post a Korean summary in the conversation: the result line, the units with their commits, the problems solved, the remaining issues (including the baseline failures), and the path of `report.md`. End by asking the user to choose one of three:

- `push`: push the work branch;
- `다음`: go on to the next card;
- `마무리`: close this card.

Then stop. Leave the card `IN_PROGRESS` until the user answers.

## 4. The user's choice

The card is finished when every unit is committed and integrated and `## 남은 이슈와 위험` lists nothing open (only baseline failures and risks the user accepted). A finished card is closed with `KIT item status <ID> DONE` whichever of the three the user chose, so that later sessions no longer show it as work in progress; the command refuses, with the reasons, while a unit is not committed and integrated or the report fails its check.

- `push`: run `git push` (with `-u origin <branch>` when the branch has no upstream); the user is asked to approve the command at a prompt that names the branches pushed and warns for `main`, `master`, the base branch and the profile's protected branches. Push only when the user said so, and never open or merge a pull request unless they ask for that too. Then close the card if it is finished.
- `다음`: close the card if it is finished. Then run `KIT item list` and propose the next card (the first `ORDERED` card, otherwise the first `TODO`), and ask whether to start it. Start nothing the user has not ordered. When they order it, begin again with SKILL.md "Choosing the card"; `references/prepare.md` step 3 decides its branch.
- `마무리`: a finished card: `KIT item status <ID> DONE`. If issues remain, keep the card open and ask whether to order a follow-up or to close it as it is. When the user decides to close it:
  - every unit is committed and integrated (only risks or baseline failures remain): `KIT item status <ID> DONE`;
  - some unit is not finished (blocked, parked, left, discarded or never started): `DONE` would be refused, so the choices are to keep the card open, or `KIT item status <ID> DROPPED` (closed without finishing). A unit that still holds a work tree makes `DROPPED` refuse (exit 3 `cannot drop <ID> while units hold a work tree: …`), because it would refuse every later commit in that tree: first settle each unit it names, with the user. A unit still in flight is blocked first (`KIT unit block <ID> <U> --reason "<one line>"`); a blocked unit is thrown away (`references/blocked.md`, "Throw it away": show what it deletes, then `KIT unit discard <ID> <U> --yes`) or, in the main work tree, parked (`KIT unit park <ID> <U>`); a committed worktree unit is integrated (`KIT unit integrate <ID> <U>`). Before `DROPPED`, make sure `report.md` lists which units were committed (with their commits) and which were not, and run `KIT item report-check <ID>` again.
