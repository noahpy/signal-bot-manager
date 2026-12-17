"""Answer a person's first direct message to the bot with a welcome text, once per person.

Use with a message trigger (pattern ``.``, no listen chats). Group messages and the bot's
own messages are ignored. Config:

    {"message": "Servus! ...", "namespace": "dm_welcome", "keywords": ["wie"]}

``namespace`` (optional) is where the "already welcomed" list is stored; change it to
send a new welcome text to everyone again. ``keywords`` (optional): a DM containing one
of these as a stand-alone word (case-insensitive) gets the message again, even if the
person was already welcomed. ``:shortcodes:`` in the message become emojis.
"""

import re

from core import emojis
from core.models import KeyValue
from core.utils import get_own_number


def run(ctx):
    tc = ctx.trigger_context or {}
    sender = tc.get("sender")
    if not sender:
        ctx.log.info("Not triggered by a message, nothing to do")
        return
    if tc.get("group"):
        ctx.log.info("Group message, ignored")
        return
    if sender == get_own_number() or tc.get("conversation", sender) != sender:
        ctx.log.info("Own message, ignored")
        return
    message = emojis.render((ctx.config.get("message") or "").strip())
    if not message:
        raise ValueError("config 'message' is empty")

    namespace = ctx.config.get("namespace") or "dm_welcome"
    if _has_keyword(tc.get("message") or "", ctx.config.get("keywords") or []):
        KeyValue.objects.update_or_create(namespace=namespace, key=sender, defaults={"value": True})
        ctx.signal.send(sender, message)
        ctx.log.info("Keyword found, sent message again")
        return
    # Claim first, so two quick messages from the same person don't both get the welcome.
    _, created = KeyValue.objects.get_or_create(namespace=namespace, key=sender, defaults={"value": True})
    if not created:
        ctx.log.info("Already welcomed, skipping")
        return
    try:
        ctx.signal.send(sender, message)
    except Exception:
        KeyValue.objects.filter(namespace=namespace, key=sender).delete()  # retry on their next message
        raise
    ctx.log.info("Sent welcome message")


def _has_keyword(text, keywords):
    return any(re.search(rf"(?<!\w){re.escape(k)}(?!\w)", text, re.IGNORECASE)
               for k in keywords if k)
