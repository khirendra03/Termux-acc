"""Workspace path containment guard preventing traversal and symlink escapes."""

from __future__ import annotations

import os
from pathlib import Path

from ..core.errors import AppError


class PathGuard:
    """Enforces that resolved filesystem paths stay strictly inside allowed workspace roots."""

    def __init__(self, allowed_roots: tuple[Path, ...]) -> None:
        self._roots = tuple(Path(os.path.realpath(str(r))) for r in allowed_roots)

    @property
    def allowed_roots(self) -> tuple[Path, ...]:
        return self._roots

    def is_within_roots(self, candidate: Path) -> bool:
        resolved = Path(os.path.realpath(str(candidate)))
        for root in self._roots:
            try:
                if os.path.commonpath([str(root), str(resolved)]) == str(root):
                    return True
            except ValueError:
                continue
        return False

    def resolve_safe(self, raw_path: str | Path, *, base_root: Path | None = None) -> Path:
        """Resolve a user-supplied path and verify containment inside allowed workspace roots."""
        text = str(raw_path)
        if "\x00" in text:
            raise AppError("INVALID_PATH", "Path contains null byte.", status_code=400)
        if not text.strip():
            raise AppError("INVALID_PATH", "Path must not be empty.", status_code=400)

        candidate = Path(text)
        if not candidate.is_absolute():
            anchor = base_root if base_root is not None else (self._roots[0] if self._roots else None)
            if anchor is None:
                raise AppError("PATH_OUTSIDE_WORKSPACE", "No workspace root configured.", status_code=403)
            candidate = anchor / candidate

        resolved = Path(os.path.realpath(str(candidate)))

        if base_root is not None:
            resolved_base = Path(os.path.realpath(str(base_root)))
            try:
                inside_base = os.path.commonpath([str(resolved_base), str(resolved)]) == str(resolved_base)
            except ValueError:
                inside_base = False
            if not inside_base:
                raise AppError(
                    "PATH_OUTSIDE_WORKSPACE",
                    "Resolved path escapes the allowed project directory.",
                    status_code=403,
                )

        if not self.is_within_roots(resolved):
            raise AppError(
                "PATH_OUTSIDE_WORKSPACE",
                "Resolved path escapes configured workspace roots.",
                status_code=403,
            )

        return resolved
