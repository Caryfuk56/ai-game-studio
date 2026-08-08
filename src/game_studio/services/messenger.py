"""Reusable deterministic user-facing message helpers."""

from game_studio.domain.project import MessageSource, MessageType, UserMessage


def message(source: MessageSource, type: MessageType, text: str) -> UserMessage:
    """Create one user-facing message."""
    return UserMessage(source=source, type=type, text=text)


def info(text: str, source: MessageSource = MessageSource.SYSTEM) -> UserMessage:
    """Create an informational message."""
    return message(source, MessageType.INFO, text)


def success(text: str, source: MessageSource = MessageSource.SYSTEM) -> UserMessage:
    """Create a success message."""
    return message(source, MessageType.SUCCESS, text)


def warning(text: str, source: MessageSource = MessageSource.SYSTEM) -> UserMessage:
    """Create a warning message."""
    return message(source, MessageType.WARNING, text)


def error(text: str, source: MessageSource = MessageSource.SYSTEM) -> UserMessage:
    """Create an error message."""
    return message(source, MessageType.ERROR, text)


def approval_required(text: str) -> UserMessage:
    """Create a deterministic approval-required message."""
    return info(text, MessageSource.MESSENGER)


def progress(text: str) -> UserMessage:
    """Create a deterministic progress message."""
    return info(text, MessageSource.MESSENGER)
