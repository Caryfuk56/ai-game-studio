from game_studio.domain.project import MessageSource, MessageType
from game_studio.services import messenger


def test_messenger_creates_deterministic_user_message() -> None:
    message = messenger.progress("Creating production plan...")

    assert message.source is MessageSource.MESSENGER
    assert message.type is MessageType.INFO
    assert message.text == "Creating production plan..."


def test_messenger_error_uses_system_source_by_default() -> None:
    message = messenger.error("Something failed.")

    assert message.source is MessageSource.SYSTEM
    assert message.type is MessageType.ERROR
