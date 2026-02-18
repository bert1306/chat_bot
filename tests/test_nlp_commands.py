from app.nlp_commands import parse_natural_command


def test_parse_natural_command_search():
    assert parse_natural_command("поиск коты") == ("search", "коты")
    assert parse_natural_command("найди отчет") == ("search", "отчет")


def test_parse_natural_command_ask():
    assert parse_natural_command("вопрос что это") == ("ask", "что это")


def test_parse_natural_command_summary():
    assert parse_natural_command("конспект") == ("summary", "")
    assert parse_natural_command("конспект 12") == ("summary", "12")


def test_parse_natural_command_review():
    assert parse_natural_command("обзор финансы") == ("review", "финансы")


def test_parse_natural_command_sources():
    assert parse_natural_command("источники") == ("sources", "")


def test_parse_natural_command_source_url():
    assert parse_natural_command("источник https://example.com") == ("source_url", "https://example.com")
