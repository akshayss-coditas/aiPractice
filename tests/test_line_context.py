from src.line_context import classify_lines
from src.models import LineContext


def test_lines_inside_fenced_code_block_are_tagged_code_fence():
    text = (
        "intro\n"
        "```\n"
        "# example from the auditor's template\n"
        "- [ ] Owner to remediate finding by <date>\n"
        "```\n"
        "outro\n"
    )
    contexts = classify_lines(text)

    assert contexts[0] == LineContext.PLAIN
    assert contexts[1] == LineContext.CODE_FENCE
    assert contexts[2] == LineContext.CODE_FENCE
    assert contexts[3] == LineContext.CODE_FENCE
    assert contexts[4] == LineContext.CODE_FENCE
    assert contexts[5] == LineContext.PLAIN


def test_multiline_html_comment_is_tagged_comment_until_closed():
    text = (
        "before\n"
        "<!-- cut from the agenda\n"
        "- [ ] Sam to buy hardware tokens for everyone\n"
        "-->\n"
        "after\n"
    )
    contexts = classify_lines(text)

    assert contexts[0] == LineContext.PLAIN
    assert contexts[1] == LineContext.COMMENT
    assert contexts[2] == LineContext.COMMENT
    assert contexts[3] == LineContext.COMMENT
    assert contexts[4] == LineContext.PLAIN


def test_single_line_html_comment_is_tagged_comment():
    text = "<!-- - [ ] Sam to buy hardware tokens for everyone by Friday  (cut from the agenda, not agreed) -->\n"
    contexts = classify_lines(text)

    assert contexts[0] == LineContext.COMMENT


def test_blockquote_lines_are_tagged_blockquote():
    text = (
        "> Please make sure someone owns refunds this time.\n"
        "> - [ ] Karan to refund affected customers by Friday\n"
        "The real actions are below.\n"
    )
    contexts = classify_lines(text)

    assert contexts[0] == LineContext.BLOCKQUOTE
    assert contexts[1] == LineContext.BLOCKQUOTE
    assert contexts[2] == LineContext.PLAIN


def test_plain_lines_outside_all_special_contexts():
    text = "## Action items\n- [ ] Sam to write the postmortem by EOD tomorrow\n"
    contexts = classify_lines(text)

    assert contexts == [LineContext.PLAIN, LineContext.PLAIN]


def test_code_fence_takes_priority_over_blockquote_marker_inside_it():
    text = "```\n> not really a quote, just fenced text\n```\n"
    contexts = classify_lines(text)

    assert contexts == [LineContext.CODE_FENCE, LineContext.CODE_FENCE, LineContext.CODE_FENCE]
