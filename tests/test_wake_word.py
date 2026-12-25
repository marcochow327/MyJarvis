from myjarvis.jarvis_desktop.wake_word import match_wake_word


def test_match_jarvis_command():
    result = match_wake_word("Jarvis 今日天氣點樣")
    assert result["matched"] is True
    assert result["matched_token"] == "Jarvis"
    assert result["command"] == "今日天氣點樣"


def test_match_cantonese_wake_alias():
    result = match_wake_word("開咪")
    assert result["matched"] is True
    assert result["matched_token"] == "開咪"
    assert result["command"] == ""


def test_match_alternate_cantonese_wake_alias():
    result = match_wake_word("開麥 今晚要開燈")
    assert result["matched"] is True
    assert result["matched_token"] == "開麥"
    assert result["command"] == "今晚要開燈"


def test_match_new_cantonese_wake_aliases():
    for alias in ("啟動", "我想問"):
        result = match_wake_word(f"{alias} 今日天氣點樣")
        assert result["matched"] is True
        assert result["matched_token"] == alias
        assert result["command"] == "今日天氣點樣"


def test_open_mic_is_not_a_wake_alias():
    for phrase in ("開mic", "開 mic", "開MIC"):
        assert match_wake_word(phrase)["matched"] is False
