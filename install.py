#!/usr/bin/env python3
"""Code Runner installer for Zed.

Copies code-runner.sh into Zed's configuration directory and adds the task and
keyboard shortcut to ~/.config/zed/tasks.json and ~/.config/zed/keymap.json,
preserving existing settings and comments (JSONC).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

REPO_DIR = Path(__file__).resolve().parent
SCRIPT_SOURCE = REPO_DIR / "code-runner.sh"
SCRIPT_RELATIVE = Path("code-runner") / "code-runner.sh"

TASK_LABEL = "Code Runner: Run C/C++ file"
DEFAULT_KEY_LINUX = "ctrl-alt-n"
DEFAULT_KEY_MACOS = "cmd-alt-n"


class InstallError(Exception):
    """Error that prevents installation."""


def default_config_dir() -> Path:
    configured = os.environ.get("ZED_CONFIG_DIR")
    if configured:
        return Path(configured).expanduser()

    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config_home).expanduser() if xdg_config_home else Path.home() / ".config"
    return base / "zed"


def default_key() -> str:
    return DEFAULT_KEY_MACOS if sys.platform == "darwin" else DEFAULT_KEY_LINUX


def make_task(script_path: str) -> dict[str, Any]:
    return {
        "label": TASK_LABEL,
        "command": "sh",
        "args": [script_path, "$ZED_FILE"],
        "tags": ["c-main", "cpp-main"],
        "reveal": "always",
        "hide": "never",
        "save": "current",
        "show_summary": False,
        "show_command": False,
        "use_new_terminal": False,
        "allow_concurrent_runs": False,
    }


def make_binding() -> list[Any]:
    return ["task::Spawn", {"task_name": TASK_LABEL}]


# ---------------------------------------------------------------------------
# Reading and editing JSONC (JSON with comments and trailing commas)
# ---------------------------------------------------------------------------


def strip_jsonc(text: str) -> str:
    """Remove // and /* */ comments outside strings."""
    out: list[str] = []
    i = 0
    n = len(text)

    while i < n:
        c = text[i]

        if c == '"':
            out.append(c)
            i += 1
            while i < n:
                c = text[i]
                out.append(c)
                i += 1
                if c == "\\":
                    if i < n:
                        out.append(text[i])
                        i += 1
                elif c == '"':
                    break
            continue

        if c == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in "\r\n":
                i += 1
            continue

        if c == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i = i + 2 if i + 1 < n else n
            out.append(" ")
            continue

        out.append(c)
        i += 1

    return "".join(out)


def strip_trailing_commas(text: str) -> str:
    """Remove commas before ] or } outside strings."""
    out: list[str] = []
    i = 0
    n = len(text)

    while i < n:
        c = text[i]

        if c == '"':
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                elif text[j] == '"':
                    j += 1
                    break
                else:
                    j += 1
            out.append(text[i:j])
            i = j
            continue

        if c == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "]}":
                i += 1
                continue

        out.append(c)
        i += 1

    return "".join(out)


def parse_jsonc(text: str) -> Any:
    return json.loads(strip_trailing_commas(strip_jsonc(text)))


def top_level_array_info(text: str) -> tuple[int, tuple[int, str] | None]:
    """Return (root ']' position, last significant character before it).

    Comments and whitespace are ignored. Strings count as a single token.
    """
    i = 0
    n = len(text)
    depth = 0
    started = False
    close_pos: int | None = None
    last_sig: tuple[int, str] | None = None

    while i < n:
        c = text[i]

        if c == '"':
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                i += 1
            if depth > 0:
                last_sig = (i - 1, '"')
            continue

        if c == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in "\r\n":
                i += 1
            continue

        if c == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i = i + 2 if i + 1 < n else n
            continue

        if c == "[":
            if depth == 0:
                if started:
                    raise ValueError("there is more than one root-level value")
                started = True
                last_sig = None
            else:
                last_sig = (i, c)
            depth += 1
            i += 1
            continue

        if c == "]":
            if depth == 0:
                raise ValueError("unexpected ']'")
            depth -= 1
            if depth == 0:
                close_pos = i
                break
            last_sig = (i, c)
            i += 1
            continue

        if depth > 0 and c not in " \t\r\n":
            last_sig = (i, c)
        i += 1

    if not started or close_pos is None:
        raise ValueError("the JSON must contain a top-level array")

    return close_pos, last_sig


def indent_item(item: Any, indent: str, newline: str) -> str:
    raw = json.dumps(item, indent=2, ensure_ascii=False)
    return newline.join(indent + line for line in raw.splitlines())


def append_to_jsonc_array(text: str, item: Any) -> str:
    """Append `item` to the root array while preserving the rest of the text."""
    parsed = parse_jsonc(text)
    if not isinstance(parsed, list):
        raise ValueError("the JSON must contain a top-level array")

    newline = "\r\n" if "\r\n" in text else "\n"
    close_pos, last_sig = top_level_array_info(text)

    if parsed:
        if last_sig is None:
            raise ValueError("could not locate the last item in the array")
        last_pos, last_char = last_sig
        if last_char != ",":
            text = text[: last_pos + 1] + "," + text[last_pos + 1 :]
            close_pos += 1

    line_start = text.rfind("\n", 0, close_pos) + 1
    prefix_on_line = text[line_start:close_pos]
    leading = prefix_on_line[: len(prefix_on_line) - len(prefix_on_line.lstrip(" \t"))]

    if prefix_on_line.strip() == "":
        # The ']' is alone on its line: insert the item on the line before it.
        closing_indent = prefix_on_line
        item_indent = closing_indent + "  "
        insertion = indent_item(item, item_indent, newline) + newline
        new_text = text[:line_start] + insertion + text[line_start:]
    else:
        closing_indent = leading
        item_indent = closing_indent + "  "
        insertion = (
            newline
            + indent_item(item, item_indent, newline)
            + newline
            + closing_indent
        )
        new_text = text[:close_pos] + insertion + text[close_pos:]

    validated = parse_jsonc(new_text)
    if not isinstance(validated, list) or not validated or validated[-1] != item:
        raise ValueError("failed to validate the generated JSON")

    return new_text


# ---------------------------------------------------------------------------
# Planning (no side effects)
# ---------------------------------------------------------------------------


def read_existing(path: Path) -> str | None:
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8")


def plan_tasks(path: Path, task: dict[str, Any]) -> dict[str, Any]:
    original = read_existing(path)
    try:
        if original is None or original.strip() == "":
            content = json.dumps([task], indent=2, ensure_ascii=False) + "\n"
            return {"status": "create", "content": content, "original": original}

        parsed = parse_jsonc(original)
        if not isinstance(parsed, list):
            raise ValueError("the JSON must contain a top-level array")

        for existing in parsed:
            if isinstance(existing, dict) and existing.get("label") == TASK_LABEL:
                if existing == task:
                    return {"status": "unchanged", "original": original}
                return {
                    "status": "conflict",
                    "message": (
                        f"a task named {TASK_LABEL!r} already exists with a different "
                        "configuration; remove or rename it and run the installer again"
                    ),
                    "original": original,
                }

        return {
            "status": "update",
            "content": append_to_jsonc_array(original, task),
            "original": original,
        }
    except (ValueError, json.JSONDecodeError) as error:
        raise InstallError(f"{path}: invalid JSON ({error})") from error


def plan_keymap(
    path: Path, key: str, binding: list[Any], skip: bool
) -> dict[str, Any]:
    if skip:
        return {"status": "skipped", "message": "shortcut not installed (--skip-keybinding)"}

    context_item = {"context": "Workspace", "bindings": {key: binding}}
    original = read_existing(path)

    try:
        if original is None or original.strip() == "":
            content = json.dumps([context_item], indent=2, ensure_ascii=False) + "\n"
            return {"status": "create", "content": content, "original": original, "key": key}

        parsed = parse_jsonc(original)
        if not isinstance(parsed, list):
            raise ValueError("the JSON must contain a top-level array")

        conflicts: list[tuple[str, Any]] = []
        for entry in parsed:
            if not isinstance(entry, dict):
                continue
            bindings = entry.get("bindings")
            if isinstance(bindings, dict) and key in bindings:
                conflicts.append((str(entry.get("context", "no context")), bindings[key]))

        differing = [(context, value) for context, value in conflicts if value != binding]
        if differing:
            details = "; ".join(
                f"context {context!r} -> {json.dumps(value, ensure_ascii=False)}"
                for context, value in differing
            )
            return {
                "status": "conflict",
                "message": (
                    f"key {key!r} is already in use ({details}); the shortcut was not "
                    "added. Use --key to choose another key or --skip-keybinding to "
                    "skip it"
                ),
                "original": original,
                "key": key,
            }

        if conflicts:
            return {"status": "unchanged", "original": original, "key": key}

        return {
            "status": "update",
            "content": append_to_jsonc_array(original, context_item),
            "original": original,
            "key": key,
        }
    except (ValueError, json.JSONDecodeError) as error:
        raise InstallError(f"{path}: invalid JSON ({error})") from error


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def make_backup(path: Path) -> Path | None:
    if not path.exists():
        return None

    stamp = time.strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.name}.bak.{stamp}")
    counter = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak.{stamp}-{counter}")
        counter += 1

    shutil.copy2(path, candidate)
    return candidate


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temp.write_text(content, encoding="utf-8")
    if path.exists():
        shutil.copymode(path, temp)
    os.replace(temp, path)


def install_script(destination: Path, dry_run: bool) -> str:
    source_bytes = SCRIPT_SOURCE.read_bytes()

    if destination.exists() and destination.read_bytes() == source_bytes:
        if not dry_run and not os.access(destination, os.X_OK):
            destination.chmod(destination.stat().st_mode | 0o111)
        return "unchanged"

    status = "update" if destination.exists() else "create"
    if dry_run:
        return status

    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(f".{destination.name}.tmp-{os.getpid()}")
    temp.write_bytes(source_bytes)
    temp.chmod(0o755)
    os.replace(temp, destination)
    return status


def apply_config_change(
    path: Path, plan: dict[str, Any], dry_run: bool
) -> tuple[str, Path | None]:
    status = plan["status"]
    if status not in ("create", "update"):
        return status, None

    if dry_run:
        return status, None

    backup = make_backup(path)
    atomic_write_text(path, plan["content"])
    return status, backup


def show_path(path: Path) -> str:
    try:
        return str(path.relative_to(Path.home()))
    except ValueError:
        return str(path)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Install Code Runner (task + script + shortcut) in Zed."
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=None,
        help="Zed configuration directory (default: ~/.config/zed)",
    )
    parser.add_argument(
        "--key",
        default=None,
        help=f"keyboard shortcut (default: {default_key()})",
    )
    parser.add_argument(
        "--skip-keybinding",
        action="store_true",
        help="do not add a keyboard shortcut",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would be done without changing files",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if not SCRIPT_SOURCE.is_file():
        print(f"Error: script not found at {SCRIPT_SOURCE}", file=sys.stderr)
        return 1

    config_dir = (args.config_dir or default_config_dir()).expanduser().resolve()
    script_dest = config_dir / SCRIPT_RELATIVE
    tasks_path = config_dir / "tasks.json"
    keymap_path = config_dir / "keymap.json"
    key = args.key or default_key()

    task = make_task(str(script_dest))
    binding = make_binding()

    try:
        tasks_plan = plan_tasks(tasks_path, task)
        keymap_plan = plan_keymap(keymap_path, key, binding, args.skip_keybinding)
    except InstallError as error:
        print(f"Error: {error}", file=sys.stderr)
        print("No files were changed.", file=sys.stderr)
        return 1

    if tasks_plan["status"] == "conflict":
        print(f"Error: {tasks_path}: {tasks_plan['message']}", file=sys.stderr)
        print("No files were changed.", file=sys.stderr)
        return 1

    dry_run = args.dry_run
    prefix = "[dry-run] " if dry_run else ""
    print(f"{prefix}Installing Code Runner into {config_dir}")

    script_status = install_script(script_dest, dry_run)
    if script_status == "unchanged":
        print(f"  = Script is already up to date: {script_dest}")
    elif script_status == "create":
        print(f"  + Script {'would be installed' if dry_run else 'installed'}: {script_dest}")
    else:
        print(f"  ~ Script {'would be updated' if dry_run else 'updated'}: {script_dest}")

    tasks_status, tasks_backup = apply_config_change(tasks_path, tasks_plan, dry_run)
    if tasks_status == "unchanged":
        print(f"  = Task is already installed: {show_path(tasks_path)}")
    elif tasks_status == "create":
        print(f"  + Task {'would be created' if dry_run else 'created'} in {show_path(tasks_path)}")
    else:
        print(f"  ~ Task {'would be added' if dry_run else 'added'} in {show_path(tasks_path)}")
    if tasks_backup:
        print(f"    backup: {show_path(tasks_backup)}")

    keymap_status = keymap_plan["status"]
    keymap_backup: Path | None = None
    if keymap_status in ("create", "update"):
        keymap_status, keymap_backup = apply_config_change(keymap_path, keymap_plan, dry_run)
        if keymap_status == "create":
            print(
                f"  + Shortcut {key} {'would be created' if dry_run else 'created'} "
                f"in {show_path(keymap_path)}"
            )
        else:
            print(
                f"  ~ Shortcut {key} {'would be added' if dry_run else 'added'} "
                f"in {show_path(keymap_path)}"
            )
        if keymap_backup:
            print(f"    backup: {show_path(keymap_backup)}")
    elif keymap_status == "unchanged":
        print(f"  = Shortcut {key} is already installed in {show_path(keymap_path)}")
    elif keymap_status == "skipped":
        print(f"  - {keymap_plan['message']}")
    elif keymap_status == "conflict":
        print(f"  ! Warning: {keymap_plan['message']}")

    if dry_run:
        print("No files were changed (dry-run).")
        return 0

    shortcut_ready = keymap_status in ("create", "update", "unchanged")
    print()
    print("Done! To use it in Zed:")
    if shortcut_ready:
        print(f"  1. Open a .c or .cpp file and press {key}.")
        print("  2. Or click the run icon next to main, when it appears.")
        print("  3. Or open the command palette: 'task: spawn' ->")
        print(f"     '{TASK_LABEL}'.")
    else:
        print("  1. Open a .c or .cpp file and open the command palette:")
        print(f"     'task: spawn' -> '{TASK_LABEL}'.")
    print("Compilation and program output appear in Zed's terminal.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
