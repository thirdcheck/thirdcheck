"""Show text from uploaded evidence as plain text.

Streamlit reads most text as Markdown, so a customer's message could otherwise add
links or load an image from the internet, which tells its sender that it was read.
"""
import html
import re

_MARKDOWN = re.compile(r"([\\`*_{}\[\]()<>#+!|~:$])")


def plain(value):
    """Escape a value for use inside Markdown text, on one line."""
    return _MARKDOWN.sub(r"\\\1", " ".join(str(value).split()))


def html_text(value):
    """Escape a value for use inside an HTML block, keeping its line breaks.

    A blank line would end the block and the rest would be read as Markdown.
    """
    return html.escape(str(value)).replace("\r", "").replace("\n", "&#10;")
