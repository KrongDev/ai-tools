from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from . import GeonKitError, limits, locking, paths, state

_ERROR_LINE = re.compile(r"error|exception|failed|not found|undefined|expected", re.IGNORECASE)
_VAGUE = ("조심", "주의한다", "careful")
_MIN_GUARD_CHARS = 15


def signature(text: str) -> Optional[str]:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if not lines:
        return None
    base = next((line for line in lines if _ERROR_LINE.search(line)), lines[0])
    base = re.sub(r"0x[0-9a-fA-F]+", "HEX", base)
    base = re.sub(r"\S*/(?=\S)", "", base)
    base = re.sub(r"\b\d+\b", "N", base)
    return re.sub(r"\s+", " ", base).strip()[:300]


# ---- storage ----

def _index_path(home: Path) -> Path:
    return Path(home) / "errors" / "index.json"


def _load(home: Path) -> dict:
    path = _index_path(home)
    if not path.is_file():
        return {"next": 1, "entries": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(path))


def _save(home: Path, index: dict) -> None:
    _atomic_write(_index_path(home), json.dumps(index, ensure_ascii=False, indent=2) + "\n")
    _atomic_write(Path(home) / "errorlog.md", _render_log(index))
    _atomic_write(Path(home) / "guards.md", _render_guards(index))


@contextmanager
def _index_lock(home: Path):
    with locking.locked(Path(home) / "errors" / ".lock"):
        yield


def _render_log(index: dict) -> str:
    out = ["# ErrorLog\n"]
    for e in index["entries"]:
        o = e["origin"]
        out += ["\n## %s — %s\n" % (e["id"], e["title"]),
                "- 발생: %s / %s / %s·%s / %s" % (o["date"], o["project"], o["item"],
                                                  o["unit"], o["stage"]),
                "- 증상: %s" % e["symptom"],
                "- 근본 원인: %s" % e["cause"],
                "- 조치: %s" % e["fix"],
                "- 재발 방지 규칙: %s" % (e["guard_id"] or "(없음)"),
                "- 횟수: %d" % e["count"]]
        if e.get("signature"):
            out.append("- 오류 서명: %s" % e["signature"])
        out.append("- 키워드: %s" % ", ".join(e["keywords"]))
        for r in e["recurrences"]:
            out += ["\n### 재발 (%s)\n" % r["date"],
                    "%s / %s·%s — %s" % (r["project"], r["item"], r["unit"], r["why"])]
    return "\n".join(out) + "\n"


def _render_guards(index: dict) -> str:
    out = ["# 재발 방지 규칙\n"]
    for e in index["entries"]:
        if not e["guard"]:
            continue
        out += ["\n## %s — [%s]\n" % (e["guard_id"], e["scope"]), e["guard"],
                "- 출처: %s (×%d)" % (e["id"], e["count"]),
                "- 키워드: %s" % ", ".join(e["keywords"])]
    return "\n".join(out) + "\n"


# ---- queries ----

def _in_scope(entry: dict, project: Optional[str]) -> bool:
    if entry["scope"] == "global":
        return True
    return project is not None and entry["scope"] == "project:%s" % project


def _read_text(path: Optional[str]) -> str:
    if not path:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise GeonKitError("cannot read %s: %s" % (path, exc))


def _keywords(raw: Optional[str]) -> list:
    return [k.strip() for k in (raw or "").split(",") if k.strip()]


def _text_relevance(entry: dict, text: str) -> int:
    folded = text.casefold()
    return sum(1 for k in entry["keywords"] if k.casefold() in folded)


def guards_for(home: Path, project: str, text: str = "", limit: int = 15) -> list:
    entries = [e for e in _load(home)["entries"] if _in_scope(e, project) and e["guard"]]
    entries.sort(key=lambda e: (_text_relevance(e, text), int(e["id"][2:])), reverse=True)
    return [{"guard_id": e["guard_id"], "scope": e["scope"], "guard": e["guard"],
             "id": e["id"], "count": e["count"]} for e in entries[:limit]]


def digest(home: Path, project: str, max_chars: int) -> str:
    entries = [e for e in _load(home)["entries"] if _in_scope(e, project) and e["guard"]]
    entries.sort(key=lambda e: int(e["id"][2:]), reverse=True)
    lines, used = [], 0
    for e in entries:
        line = "- %s [%s] %s" % (e["guard_id"], e["scope"], e["guard"])
        if used + len(line) + 1 > max_chars:
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)


# ---- commands ----

def _check_guard(text: str) -> None:
    if len(text.strip()) < _MIN_GUARD_CHARS or any(w in text for w in _VAGUE):
        raise GeonKitError("guard is not checkable")


def _new(args) -> int:
    home = paths.home(args.home)
    project = paths.project_name(args.repo)
    folder = state.find_item_dir(args.repo, args.item)
    _check_guard(args.guard)
    scope = "global" if args.scope == "global" else "project:%s" % project
    text = _read_text(args.error_text_file)
    with _index_lock(home), state.locked(folder):
        data = state.load(folder)
        state.unit_record(data, args.unit)
        # The cap is on the guards an item adds, not on the entries: past it the
        # mistake is still recorded, so that a recurrence can be counted.
        capped = data["guards_added"] >= limits.MAX_GUARDS_PER_ITEM
        index = _load(home)
        number = index["next"]
        entry = {"id": "E-%03d" % number, "guard_id": None if capped else _guard_id(number),
                 "title": args.title, "scope": scope, "keywords": _keywords(args.keywords),
                 "signature": signature(text), "count": 1,
                 "origin": {"project": project, "item": args.item, "unit": args.unit,
                            "stage": args.stage, "date": paths.today()},
                 "symptom": args.symptom, "cause": args.cause, "fix": args.fix,
                 "guard": "" if capped else args.guard, "recurrences": []}
        index["entries"].append(entry)
        index["next"] = number + 1
        _save(home, index)
        if not capped:
            data["guards_added"] += 1
            state.save(folder, data)
    print("error: %s" % entry["id"])
    if capped:
        print("guard: none (cap reached for %s)" % args.item)
    else:
        print("guard: %s" % entry["guard_id"])
    return 0


def _guard_id(number: int) -> str:
    return "G-%03d" % number


def _find(args) -> int:
    home = paths.home(args.home)
    wanted = {k.casefold() for k in _keywords(args.keywords)}
    sig = signature(_read_text(args.error_text_file))
    scored = []
    for e in _load(home)["entries"]:
        if args.project and not _in_scope(e, args.project):
            continue
        score = len(wanted & {k.casefold() for k in e["keywords"]})
        if sig and e.get("signature") == sig:
            score += 100
        if score > 0:
            scored.append((score, e))
    if not scored:
        print("(후보 없음)")
        return 0
    scored.sort(key=lambda pair: (pair[0], int(pair[1]["id"][2:])), reverse=True)
    for score, e in scored:
        guard = "%s: %s" % (e["guard_id"], e["guard"]) if e["guard"] else "guard: none"
        print("%s  score=%d  %s  [%s]" % (e["id"], score, e["title"], guard))
    return 0


def _recur(args) -> int:
    home = paths.home(args.home)
    project = paths.project_name(args.repo)
    folder = state.find_item_dir(args.repo, args.item)
    if args.guard is not None:
        _check_guard(args.guard)
    with _index_lock(home):
        index = _load(home)
        entry = next((e for e in index["entries"] if e["id"] == args.id), None)
        if entry is None:
            raise GeonKitError("unknown error: %s" % args.id)
        with state.locked(folder):
            state.unit_record(state.load(folder), args.unit)
        here = (project, args.item, args.unit)
        seen = [(entry["origin"]["project"], entry["origin"]["item"], entry["origin"]["unit"])]
        seen += [(r["project"], r["item"], r["unit"]) for r in entry["recurrences"]]
        if here in seen:
            raise GeonKitError("same unit: not a recurrence")
        entry["count"] += 1
        entry["recurrences"].append({"date": paths.today(), "project": project,
                                     "item": args.item, "unit": args.unit, "why": args.why})
        if args.guard is not None:
            entry["guard"] = args.guard
            entry["guard_id"] = entry["guard_id"] or _guard_id(int(entry["id"][2:]))
        _save(home, index)
    print("count: %d" % entry["count"])
    if entry["count"] >= limits.ESCALATE_AT_COUNT:
        print("escalate: %s recurred %d times" % (entry["id"], entry["count"]))
        return 3
    return 0


def _guard_list(args) -> int:
    home = paths.home(args.home)
    rows = guards_for(home, args.project, _read_text(args.text_file), args.limit)
    if not rows:
        print("(규칙 없음)")
        return 0
    for r in rows:
        print("%s [%s] %s (%s ×%d)" % (r["guard_id"], r["scope"], r["guard"], r["id"], r["count"]))
    return 0


def register(subparsers) -> None:
    group = subparsers.add_parser("error", help="ErrorLog").add_subparsers(
        dest="cmd", metavar="COMMAND", required=True)
    p = group.add_parser("new")
    p.add_argument("--item", required=True)
    p.add_argument("--unit", required=True)
    p.add_argument("--stage", required=True, choices=["implement", "fix"])
    for name in ("title", "symptom", "cause", "fix", "guard", "keywords"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--scope", required=True, choices=["global", "project"])
    p.add_argument("--error-text-file")
    p.set_defaults(func=_new)
    p = group.add_parser("find")
    p.add_argument("--keywords")
    p.add_argument("--error-text-file")
    p.add_argument("--project")
    p.set_defaults(func=_find)
    p = group.add_parser("recur")
    p.add_argument("id")
    p.add_argument("--item", required=True)
    p.add_argument("--unit", required=True)
    p.add_argument("--why", required=True)
    p.add_argument("--guard")
    p.set_defaults(func=_recur)


def register_guard(subparsers) -> None:
    group = subparsers.add_parser("guard", help="guards").add_subparsers(
        dest="cmd", metavar="COMMAND", required=True)
    p = group.add_parser("list")
    p.add_argument("--project")
    p.add_argument("--text-file")
    p.add_argument("--limit", type=int, default=limits.BRIEF_MAX_GUARDS)
    p.set_defaults(func=_guard_list)
