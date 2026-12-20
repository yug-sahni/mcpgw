"""Allow and deny lists over qualified tool names (``gateway.policy``)."""

from __future__ import annotations

from collections.abc import Sequence
from fnmatch import fnmatchcase


class Policy:
    """Patterns use shell wildcards on qualified names, e.g. ``github__*`` or ``*__delete_*``.

    A tool is permitted if the allow list is empty or matches it, and no deny pattern matches."""

    def __init__(self, allow: Sequence[str] = (), deny: Sequence[str] = ()) -> None:
        self.allow = list(allow)
        self.deny = list(deny)

    def permits(self, qualified_name: str) -> bool:
        if self.allow and not any(fnmatchcase(qualified_name, p) for p in self.allow):
            return False
        return not any(fnmatchcase(qualified_name, p) for p in self.deny)
