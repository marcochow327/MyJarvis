from ultron.jarvis_desktop.wake_word import match_wake_word


def test_match_jarvis_command():
    result = match_wake_word("Jarvis 今日天氣點樣")
    assert result["matched"] is True
    assert result["matched_token"] == "Jarvis"
    assert result["command"] == "今日天氣點樣"


def test_match_cantonese_wake_alias():
    result = match_wake_word("麥開")
    assert result["matched"] is True
    assert result["matched_token"] == "麥開"
    assert result["command"] == ""


def test_match_alternate_cantonese_wake_alias():
    result = match_wake_word("開麥 今晚要開燈")
    assert result["matched"] is True
    assert result["matched_token"] == "開麥"
    assert result["command"] == "今晚要開燈"
