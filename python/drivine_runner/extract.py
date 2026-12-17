from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from drivine_runner.paths import PathSafetyError, resolve_under, validate_relative_path

PATH_LABEL_PREFIXES = (
    "python ",
    "text ",
    "plaintext ",
    "json ",
    "typescript ",
    "javascript ",
    "python:",
    "text:",
    "plaintext:",
    "json:",
)


@dataclass(frozen=True)
class ExtractedFile:
    path: str
    content: str


class ExtractionError(ValueError):
    pass


_FENCE_LABEL_NEWLINES = ("\n", "\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")


def _fence_label_has_newline(label: str) -> bool:
    return any(ch in label for ch in _FENCE_LABEL_NEWLINES)


def _reject_newline_fence_labels(text: str) -> None:
    """Refuse an opening fence whose label contains a newline character.

    Line endings are not part of the label. A carriage return that belongs
    to a CRLF ending is removed before the check; a newline embedded in the
    label itself is rejected.
    """
    start = 0
    length = len(text)
    while start <= length:
        newline_at = text.find("\n", start)
        segment = text[start:] if newline_at < 0 else text[start:newline_at]
        if segment.endswith("\r"):
            segment = segment[:-1]
        stripped = segment.strip()
        if stripped.startswith("```") and stripped != "```" and "`" not in stripped[3:]:
            label = stripped[3:]
            if _fence_label_has_newline(label):
                raise ExtractionError("fence label must not contain a newline")
        if newline_at < 0:
            break
        start = newline_at + 1


def _normalize_fence_label(label: str) -> str:
    if _fence_label_has_newline(label):
        raise ExtractionError("fence label must not contain a newline")
    label = label.strip()
    lower = label.lower()
    for prefix in PATH_LABEL_PREFIXES:
        if lower.startswith(prefix):
            label = label[len(prefix) :].strip()
            break
    if label.lower().startswith("file:"):
        label = label[5:].strip()
    if label.lower().startswith("path:"):
        label = label[5:].strip()
    label = label.lstrip("./")
    if not label:
        raise ExtractionError("fenced block missing explicit file path in label")
    if label.lower() == "python":
        label = "python"
    validate_relative_path(label, label="fence path")
    return label


def _fence_label(line: str) -> str | None:
    stripped = line.strip()
    if not stripped.startswith("```") or stripped == "```" or "`" in stripped[3:]:
        return None
    return stripped[3:]


def extract_fenced_files(text: str) -> list[ExtractedFile]:
    if not text or not text.strip():
        raise ExtractionError("empty answer text")
    _reject_newline_fence_labels(text)
    lines = text.splitlines(keepends=True)
    found: list[ExtractedFile] = []
    seen: set[str] = set()
    index = 0
    count = len(lines)
    while index < count:
        label = _fence_label(lines[index])
        if label is None:
            index += 1
            continue
        cursor = index + 1
        closed_at: int | None = None
        while cursor < count:
            if lines[cursor].strip() == "```":
                closed_at = cursor
                break
            if _fence_label(lines[cursor]) is not None:
                break
            cursor += 1
        if closed_at is None:
            if cursor < count and _fence_label(lines[cursor]) is not None:
                index = cursor
                continue
            break
        body = "".join(lines[index + 1 : closed_at])
        index = closed_at + 1
        if not body.strip() or label.endswith("/"):
            continue
        try:
            path = _normalize_fence_label(label)
        except PathSafetyError as exc:
            raise ExtractionError(str(exc)) from exc
        if path.endswith("/"):
            continue
        if path in seen:
            raise ExtractionError(f"duplicate extracted path {path!r}")
        seen.add(path)
        content = body.rstrip("\n") + "\n"
        found.append(ExtractedFile(path=path, content=content))
    if not found:
        raise ExtractionError("no fenced code blocks with explicit file paths found")
    return found


def filter_declared_outputs(
    extracted: list[ExtractedFile], declared: tuple[str, ...]
) -> dict[str, str]:
    declared_set = set(declared)
    out: dict[str, str] = {}
    for item in extracted:
        if item.path not in declared_set:
            raise ExtractionError(
                f"extracted undeclared output file {item.path!r}; "
                f"allowed: {sorted(declared_set)}"
            )
        if item.path in out:
            raise ExtractionError(f"duplicate extracted path {item.path!r}")
        out[item.path] = item.content
    missing = declared_set - set(out)
    if missing:
        raise ExtractionError(f"missing declared output files: {sorted(missing)}")
    return out


def load_project_outputs(project_dir: Path, declared: tuple[str, ...]) -> dict[str, str]:
    project_dir = project_dir.resolve()
    if not project_dir.is_dir():
        raise ExtractionError(f"project directory not found: {project_dir}")
    out: dict[str, str] = {}
    for rel in declared:
        src = project_dir / rel
        if src.is_symlink():
            raise ExtractionError(f"refusing symlink output: {rel}")
        if not src.is_file():
            raise ExtractionError(f"project missing declared file: {rel}")
        try:
            validate_relative_path(rel)
        except PathSafetyError as exc:
            raise ExtractionError(str(exc)) from exc
        try:
            resolved = resolve_under(project_dir, rel)
        except PathSafetyError as exc:
            raise ExtractionError(str(exc)) from exc
        if resolved.is_symlink() or not resolved.is_file():
            raise ExtractionError(f"project path escapes root: {rel}")
        out[rel] = resolved.read_text(encoding="utf-8")
    return out


def copy_fixture_tree(fixture_root: Path, dest: Path) -> None:
    if fixture_root.is_symlink():
        raise ExtractionError(f"fixture root is a symlink: {fixture_root}")
    if not fixture_root.exists():
        raise ExtractionError(f"fixture root does not exist: {fixture_root}")
    if ".." in dest.parts:
        raise ExtractionError(f"destination path contains '..': {dest}")
    if dest.is_symlink():
        raise ExtractionError(f"destination is a symlink: {dest}")
    if dest.exists() and any(dest.iterdir()):
        raise ExtractionError(f"destination is not empty: {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    for dirpath, dirnames, filenames in os.walk(fixture_root, followlinks=False):
        current = Path(dirpath)
        for name in list(dirnames):
            entry = current / name
            rel = entry.relative_to(fixture_root)
            if ".." in rel.parts or entry.is_symlink():
                raise ExtractionError(f"fixture symlink refused: {rel.as_posix()}")
            (dest / rel).mkdir(parents=True, exist_ok=True)
        for name in filenames:
            entry = current / name
            rel = entry.relative_to(fixture_root)
            if ".." in rel.parts or entry.is_symlink():
                raise ExtractionError(f"fixture symlink refused: {rel.as_posix()}")
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(entry, target, follow_symlinks=False)