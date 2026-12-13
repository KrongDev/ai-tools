---
name: order
description: Use when the user orders a work item to be carried out — with /geon-kit:order, by pointing at a card ("W003 진행해 줘"), or by answering yes to "주문으로 진행할까요?"
argument-hint: "[W001 | 요청 문장]"
---

# order — carry one work item from design to report

You are the conductor of one ordered work item. You prepare the branch and the baseline, write the design and stop for the user's approval, write the plan, then for every feature unit you dispatch an implementer agent, an independent QA agent and, when QA fails, a fixer agent, and you commit each unit once through the tool. After an integration check you write the report and stop for the user's choice. The agents write all product code and tests. You never edit product code or tests yourself, not even a one-line fix: you write only the records (`design.md`, `plan.md`, `report.md`, notes, `ledger.md` lines) and run commands.

`KIT` below means `python3 "${CLAUDE_PLUGIN_ROOT}/bin/geon-kit"`; on Windows it means the prefix the session start gave under "geon-kit on this computer (Windows)" instead, because `python3` there is often a placeholder that does not run. If `${CLAUDE_PLUGIN_ROOT}` is not replaced by a real path in this text, the plugin root is the folder two levels above this skill's base directory (the folder that holds `bin/`, `agents/` and `templates/`). Work out the absolute path once, then write it literally in every command and every agent prompt: `python3 "<absolute plugin root>/bin/geon-kit" …`. Never hold the prefix or the path in a shell variable (`$KIT …`, `K=…; python3 "$K" …`): zsh does not split a variable into words, so `$KIT item show W001` fails as one unknown command, and the user approves some of these commands at a permission prompt that shows the command text, where a variable hides what will run. Templates are in `${CLAUDE_PLUGIN_ROOT}/templates/`. Run `KIT` from the repository's main work tree unless a step says otherwise.

## The six phases

Every order goes through all six phases in this order. A small change gets short documents (one unit, a few lines each), never a skipped phase. Open the reference file at the moment you enter its phase, and open it again after a context compaction.

| # | Phase | Reference | Ends when |
|---|---|---|---|
| 1 | Prepare: profile, branch, `item init`, baseline | `references/prepare.md` | `baseline run` printed and the tree is clean |
| 2 | Design: research, `design.md`, user approval | `references/design.md` | the user approved and `design approve` printed `approved:` |
| 3 | Plan: `plan.md`, batches | `references/design.md` (second half) | `plan check` printed `batches:` |
| 4 | Execute: each unit implement → QA → (fix → QA) → commit | `references/execute.md`; a batch with several units also `references/parallel.md` | every unit is `COMMITTED` (and integrated) |
| 5 | Integration check: build and test once on the work branch | `references/execute.md` (last section) | no failure outside the baseline |
| 6 | Report: `report.md`, summary, user's choice | `references/report.md` | `item report-check` exits 0 and you asked push / 다음 / 마무리 |

Whenever a `KIT` command other than `capture` exits with code 3, an agent returns `BLOCKED` or `NEEDS_USER`, or a stop condition below holds, open `references/blocked.md`.

## Choosing the card

Look at the argument you were given:

- A card number such as `W003`: run `KIT item show W003`. The request is under `## 요청`. Then, by its header lines, in this order:
  - `project:` is set and is not this repository's main work tree (the first path `git worktree list` prints): the card's work lives in that repository. Stop and tell the user which repository it belongs to; it is carried out or resumed there. (`item init` would refuse it: `W003 belongs to <path>`.)
  - `status: DONE` or `DROPPED`: the card is closed and is not started again. Tell the user and stop. A dropped card can be reopened with `/geon-kit:tasks` (it goes back to `TODO`) and then ordered.
  - `status: IN_PROGRESS` or `BLOCKED`: this is a resumption. For `BLOCKED`, run `KIT item status W003 IN_PROGRESS` first, because only an `IN_PROGRESS` card can be closed as `DONE` later. Then run `KIT resume-info W003` and continue from the `next:` lines (see "Records and resuming").
  - `status: TODO` or `ORDERED`: this is the card; go on below.
- A sentence: run `KIT item new --title "<short Korean title>" --request "<the sentence, verbatim>"`. When the request has several lines, or holds `"`, `$`, `` ` `` or `\` that the shell would change, write it verbatim to a temporary file and pass `--request-file <file>` instead of `--request`. It prints `id: W001`; that is the card.
- The user has just answered yes to `주문으로 진행할까요?`: the request is the user's message that question was about. Create the card from that message, word for word, as for a sentence (`--request-file` for several lines).
- Nothing: run `KIT item list`, show the list to the user, ask which card to carry out, and stop.

Then go to phase 1.

## Where you stop

To stop means: write your question or request to the user in Korean, end your turn, and call no tool at all until the user answers.

You always stop at exactly two places:

1. Design approval (phase 2). Nothing of phase 3 or later runs before the user approves.
2. Push. You run `git push` only when the user tells you to.

You also stop and ask when one of these holds:

1. The requirement splits into readings that need a guess.
2. At the start the work tree has uncommitted changes.
3. The profile is missing, or a check command fails to run, so there is no means of verification.
4. The approved design turns out to be wrong.
5. A unit is still `FAIL` after three fix rounds.
6. The same mistake occurs a third time (`error recur` exits 3).
7. A required check cannot be run, or a failure that is not in the baseline would have to be let through as an exception.
8. The work needs something irreversible or structural: a new dependency, an architecture or stack change, deleting data.

Everywhere else you do not stop and you do not ask. Between phases, between units and after every agent returns, go straight on to the next command in the same turn: a progress note to the user is one line followed immediately by the next tool call, never the end of your turn. Small decisions you make without asking (a name, an order, a detail the design left open) go into `ledger.md` with the reason, and the report collects them under `## 진행 중 내린 결정`.

## Exit codes

`KIT` exits 0 on success, 1 when it refuses (one line on stderr says why, and a refused command changed nothing), 2 on a usage error, and 3 when a person has to decide. On exit 1 or 2, read the message: the step you are in names the refusals it expects and what each one means; for any other, correct your command or your record and run it again. On exit 3, open `references/blocked.md` and handle the situation there; never work around it.

`KIT capture` is the exception: it exits with the exit code of the check it ran (also the last line of its output, `EXIT_CODE=<n>`), so a 1, 2 or 3 from it is the check's result, read from the output, not a refusal, a usage error or a stop. A `geon-kit:` line with no `EXIT_CODE=` line is different: capture refused the command itself (for example an `--out` outside an `evidence/` folder) and ran no check; fix the command and run it again.

## Dispatching the agents

You dispatch three agents with the Agent tool, yourself and directly (they never dispatch each other):

- `geon-kit:implementer` writes one unit's code and tests from its brief.
- `geon-kit:qa` verifies one unit independently and writes a `PASS` or `FAIL` verdict.
- `geon-kit:fixer` resolves QA's findings and classifies each cause.

A prompt carries only identifiers and paths, one per line: `KIT: <the absolute KIT prefix>`, `Item: W001`, `Unit: U1`, `Brief: <absolute path of brief.md>`, and for QA `Attempt: <n>`, for the fixer `Round: <r>` and `QA: <absolute path of qa.md>` (or of the note that takes its place). Never paste the design, the plan or the brief into a prompt: the brief file is the single source of the requirements, and a pasted copy goes stale. An answer to an agent's question is recorded with `KIT unit answer` and reaches every agent of that unit through the brief's `## Answers` (`references/blocked.md`, "The implementer asks or is blocked"); a `Note:` line in a prompt is context only.

Every agent ends with a few fixed lines (`STATUS:` or `VERDICT:` first). Read those lines, then open the record they point to (`impl.md`, the last `## Attempt` of `qa.md`, `fix-<r>.md`) and confirm it says the same before you run the next command. The record decides, not the message.

## Records and resuming

`item init` prints `dir:`, the item folder (`<repo>/.geon-kit/items/<ID>/`). It holds `design.md`, `plan.md`, `ledger.md`, `state.json`, `baseline/`, `units/<U>/` and later `report.md`. `ledger.md` and the tool's state come before your memory of the conversation: the tool appends every unit transition to `ledger.md`, and you append your own decisions as lines `- <what> — <why>`. If the context was compacted, or you are not sure where you are, run `KIT resume-info <ID>` first and continue from its `next:` lines, reopening the reference for that phase.

## Never

- Never edit product code or tests in this session; every change to them comes from an agent.
- Never commit except through `KIT unit commit`: no raw `git commit`, no commit of several units together, no commit before QA passed.
- Never push, open or merge a pull request unless the user told you to.
- Never invent a waiver or an exception: only the user grants one, through `KIT waiver add`.
- Never start a card the user did not order.
- Never continue past a stop condition before the user answers.

## Other workflows

If superpowers or another workflow plugin is enabled, this skill is the only design, plan and execution flow for this work item: do not run brainstorming, writing-plans, executing-plans or subagent-driven-development on top of it. Technique skills such as test-driven-development and systematic-debugging may be used by the agents.

## Language

Speak to the user in Korean, and write every record (`design.md`, `plan.md`, `ledger.md` lines, notes, `report.md`) in Korean. Commands, paths, identifiers, status words and verdicts stay as they are.
