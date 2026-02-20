from app.nlp_commands import parse_natural_command


def test_parse_natural_command_search():
    assert parse_natural_command("поиск коты") == ("search", "коты")
    assert parse_natural_command("найди отчет") == ("search", "отчет")


def test_parse_natural_command_ask():
    assert parse_natural_command("вопрос что это") == ("ask", "что это")
    assert parse_natural_command("вопрос: сколько файлов") == ("ask", "сколько файлов")


def test_parse_natural_command_summary():
    assert parse_natural_command("конспект") == ("summary", "")
    assert parse_natural_command("конспект 12") == ("summary", "12")


def test_parse_natural_command_review():
    assert parse_natural_command("обзор финансы") == ("review", "финансы")


def test_parse_natural_command_sources():
    assert parse_natural_command("источники") == ("sources", "")


def test_parse_natural_command_source_url():
    assert parse_natural_command("источник https://example.com") == ("source_url", "https://example.com")


def test_parse_natural_command_count_files():
    assert parse_natural_command("сколько файлов") == ("count_files", "")


def test_parse_natural_command_count_forwarded():
    assert parse_natural_command("переслано сообщений") == ("count_forwarded", "")


def test_parse_natural_command_count_sources():
    assert parse_natural_command("сколько источников") == ("count_sources", "")


def test_parse_natural_command_chat_recent():
    assert parse_natural_command("о чем там?") == ("chat_recent", "")
    assert parse_natural_command("что в этих документах") == ("chat_recent", "")


def test_parse_natural_command_dump_text():
    assert parse_natural_command("выгрузи текст из источников") == ("dump_text", "")
    assert parse_natural_command("покажи текст, как в источнике") == ("dump_original", "")
