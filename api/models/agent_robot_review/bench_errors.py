"""Shared prerequisite failure type for CLI and imported adapters; checked 2026-10-09."""


class Blocked(RuntimeError):
    """An experiment cannot proceed until its named prerequisite is satisfied."""
