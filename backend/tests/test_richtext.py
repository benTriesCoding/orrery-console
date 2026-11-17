"""The rich-text cleaner for app content (FR-APP-03): only the allow-list survives."""

import pytest

from app.core.richtext import clean_html, text_of

REL = 'rel="noopener noreferrer nofollow"'


def test_editor_markup_is_kept() -> None:
    html = (
        "<h2>Title</h2><h3>Sub</h3><p><strong>b</strong> <em>i</em> <u>u</u> <s>s</s><br>x</p>"
        "<ul><li><p>one</p></li></ul><ol><li><p>two</p></li></ol>"
        "<blockquote><p>q</p></blockquote><hr>"
    )

    assert clean_html(html) == html


@pytest.mark.parametrize(
    ("dirty", "clean"),
    [
        ("<p>a<script>alert(1)</script></p>", "<p>a</p>"),
        ("<style>p{color:red}</style><p>a</p>", "<p>a</p>"),
        ('<p onclick="alert(1)" style="color:red" class="x">a</p>', "<p>a</p>"),
        ('<img src="x" onerror="alert(1)"><p>a</p>', "<p>a</p>"),
        ('<iframe src="https://example.com"></iframe><p>a</p>', "<p>a</p>"),
        ("<h1>big</h1><div>box</div>", "bigbox"),  # unknown tags go, their text stays
        ("<!-- note --><p>a</p>", "<p>a</p>"),
        ('<a href="javascript:alert(1)">x</a>', f"<a {REL}>x</a>"),
        ('<a href=" JaVaScRiPt:alert(1)">x</a>', f"<a {REL}>x</a>"),
        ('<a href="data:text/html,hi">x</a>', f"<a {REL}>x</a>"),
        (
            '<a href="https://example.com" target="_blank" onclick="x()">x</a>',
            f'<a href="https://example.com" {REL}>x</a>',
        ),
        (
            '<a href="mailto:help@example.com">m</a>',
            f'<a href="mailto:help@example.com" {REL}>m</a>',
        ),
        ("<p>unclosed <strong>bold", "<p>unclosed <strong>bold</strong></p>"),
    ],
)
def test_everything_else_is_removed(dirty: str, clean: str) -> None:
    assert clean_html(dirty) == clean


def test_cleaning_twice_changes_nothing() -> None:
    once = clean_html('<p>a <a href="https://example.com">l</a> &amp; <br>b</p><img src=x>')

    assert clean_html(once) == once


def test_text_counts_only_the_characters_a_reader_sees() -> None:
    assert text_of(clean_html("<p>1 &lt; 2</p><p>ab</p>")) == "1 < 2ab"
    assert text_of(clean_html("<p>&nbsp;</p><p></p><hr>")).strip() == ""
