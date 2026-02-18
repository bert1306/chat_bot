from app.bot_utils import parse_command_arg, split_long_text


def test_parse_command_arg():
    assert parse_command_arg("/search hello", "search") == "hello"
    assert parse_command_arg("/search", "search") == ""
    assert parse_command_arg("/ask    q", "ask") == "q"


def test_split_long_text():
    text = "a" * 9000
    parts = split_long_text(text, limit=3800)
    assert len(parts) == 3
    assert "".join(parts) == text
