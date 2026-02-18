from app.intent import is_help_request, is_question


def test_is_help_request():
    assert is_help_request("что умеешь?")
    assert is_help_request("напомни что еще можешь")
    assert not is_help_request("привет")


def test_is_question():
    assert is_question("как дела?")
    assert is_question("что ты умеешь")
    assert not is_question("обычная фраза")
