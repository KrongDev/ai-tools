---
name: tasks
description: Use when the user wants to see, add, or update their work list — 작업 목록, 할 일, 카드
argument-hint: "[add <제목> | <카드 번호>]"
---

# tasks — the work list

The work list is a set of cards (`W001`, `W002`, …) in the user's personal space. This skill shows, adds and updates cards. It never carries one out.

`KIT` below means `python3 "${CLAUDE_PLUGIN_ROOT}/bin/geon-kit"`. If `${CLAUDE_PLUGIN_ROOT}` is not replaced by a real path in this text, the plugin root is the folder two levels above this skill's base directory (the folder that holds `bin/`). Write every command out in full with the absolute prefix (`python3 "<absolute plugin root>/bin/geon-kit" item list`), never through a shell variable such as `$KIT`: zsh does not split a variable into words. Exit code 1 means the command refused and changed nothing (stderr says why); 2 is a usage error.

## Choose by the argument

- Nothing: show the list.
- `add <제목>`, or the user asks to add work: add a card.
- A card number such as `W003`: show that card.
- The user asks to change a card ("다음에 할 것", "그만두자"): change its status.

## Show the list

Run `KIT item list`. Each line is `W001  TODO  <title>  [<project folder, or - when not started>]`. `DONE` and `DROPPED` cards are hidden; add `--all` when the user asks for everything, or `--status <STATUS>` for one status. `(작업 없음)` means there is nothing to show: say so in Korean.

Show the lines as a Korean Markdown table with the columns 번호, 상태, 제목, 프로젝트, in the order printed. Keep the status words as they are (`TODO`, `ORDERED`, `IN_PROGRESS`, `BLOCKED`, `DONE`, `DROPPED`).

## Add a card

    KIT item new --title "<short Korean title>" --request "<the user's request, verbatim>"

The request goes in word for word, without summarising or fixing it: the `order` skill later designs from it. For a request of several lines, write it to a temporary file and pass `--request-file <file>` instead of `--request`. The command prints `id: W004`; tell the user the number. A new card is `TODO`.

## Show one card

Run `KIT item show <ID>`. It prints the card: the header lines (`id`, `title`, `status`, `source`, `project`, `branch`, `created`, `updated`) and the request under `## 요청`. Show the title, status, project and the request in Korean.

## Change a status

    KIT item status <ID> <STATUS>

- The user wants it done next: `ORDERED` (allowed from `TODO`).
- The user gives it up: `DROPPED` (allowed from any status except `DONE` and `DROPPED`).
- The user wants a dropped card back: `TODO` (allowed from `DROPPED`).

`IN_PROGRESS`, `BLOCKED` and `DONE` belong to the `order` flow; do not set them here. Exit 1 `illegal transition: A -> B` means the change is not allowed from the card's present status: tell the user, and run nothing else.

## Never start the work here

Do not design, plan, write code, or run `item init` from this skill. Work on a card starts only when the user orders it (`/geon-kit:order W003`, or "W003 진행해 줘"), and then the `order` skill starts it. A card that is `IN_PROGRESS` or `BLOCKED` is continued with `/geon-kit:resume <ID>`. After showing or changing the list, end your turn.

Speak to the user in Korean.
