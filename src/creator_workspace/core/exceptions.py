class CreatorWorkspaceError(Exception):
    """Base exception for user-facing application failures."""


class TranscriptionError(CreatorWorkspaceError):
    """A transcription backend failed or returned unusable output."""


class TranscriptionCancelled(CreatorWorkspaceError):
    """A transcription stopped at a cooperative cancellation point."""


class SummaryError(CreatorWorkspaceError):
    """A summary provider failed or is unavailable."""

