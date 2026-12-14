"""Emoji support for job messages: ``:shortcode:`` → emoji (e.g. ``:thumbs_up:`` → 👍).

Shortcodes follow the emoji package's names plus the common GitHub/Slack aliases
(``:+1:``, ``:tada:``, ``:heart:``). Unknown shortcodes and things like ``10:30:00``
are left unchanged; emojis typed or pasted directly always work.
"""

import emoji


def render(text):
    """Replace known :shortcodes: in text with the emoji."""
    if not text or ":" not in text:
        return text
    return emoji.emojize(text, language="alias")


def single(value):
    """Return the emoji for value (an emoji or one :shortcode:), or None if it isn't exactly one."""
    value = render((value or "").strip())
    return value if value and emoji.is_emoji(value) else None
