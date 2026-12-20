import discord

from modules.discord.application.contracts.history import (
    Attachment,
    FileKind,
    Message,
)


def file_kind(
    *,
    mime: str | None,
) -> FileKind:
    if not mime:
        return FileKind.OTHER

    media = mime.partition(";")[0].lower()

    if media in {
        "application/zip",
        "application/x-rar-compressed",
        "application/x-7z-compressed",
        "application/gzip",
        "application/x-tar",
        "application/vnd.rar",
    }:
        return FileKind.ARCHIVE

    if media in {
        "application/pdf",
        "application/msword",
        "application/rtf",
    } or (media.startswith("application/vnd.openxmlformats-")):
        return FileKind.DOCUMENT

    return {
        "image": FileKind.IMAGE,
        "audio": FileKind.AUDIO,
        "video": FileKind.VIDEO,
        "text": FileKind.DOCUMENT,
    }.get(media.partition("/")[0], FileKind.OTHER)


def snapshot(
    *,
    item: discord.Message,
    content: bool,
) -> Message | None:
    ref = item.reference

    if (
        item.webhook_id
        or item.type.value not in (0, 19)
        or (ref and ref.type == discord.MessageReferenceType.forward)
    ):
        return None

    reply = None

    if item.type.value == 19 and ref and ref.channel_id == item.channel.id:
        reply = ref.message_id

    files = tuple(
        Attachment(
            attachment_id=a.id,
            filename=a.filename,
            size=a.size,
            kind=file_kind(mime=a.content_type),
        )
        for a in sorted(item.attachments, key=lambda a: a.id)
    )

    return Message(
        message_id=item.id,
        author_id=item.author.id,
        kind=item.type.value,
        reply_to_id=reply,
        edited_at=item.edited_at,
        content=item.content if content else None,
        attachments=files if content else None,
        pinned=item.pinned,
    )
