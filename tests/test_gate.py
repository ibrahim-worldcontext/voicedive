from speech_gate import SpeechGate


def test_silence_not_sent():
    g = SpeechGate(threshold=0.02, preroll=3, hang=2)
    assert [g.feed(b"s", 0.001) for _ in range(5)] == [[]] * 5


def test_speech_sends_preroll_then_live_then_hang():
    g = SpeechGate(threshold=0.02, preroll=2, hang=2)
    g.feed(b"a", 0.0); g.feed(b"b", 0.0); g.feed(b"c", 0.0)
    assert g.feed(b"V", 0.1) == [b"b", b"c", b"V"]   # pre-roll keeps word starts
    assert g.feed(b"W", 0.1) == [b"W"]
    assert g.feed(b"q1", 0.0) == [b"q1"]               # hang time
    assert g.feed(b"q2", 0.0) == [b"q2"]
    assert g.feed(b"q3", 0.0) == []
    assert g.just_ended() is True                       # caller sends audio_stream_end once
    assert g.just_ended() is False


def test_steady_music_closes_gate_but_louder_voice_opens_it():
    g = SpeechGate(threshold=0.02, preroll=2, hang=2, adapt=True)
    sent = [g.feed(b"m", 0.05) for _ in range(400)]   # 20 s of steady music at 0.05
    assert sent[-20:] == [[]] * 20                     # noise floor adapted: no longer sent
    assert g.feed(b"VOICE", 0.25) != []                # you speaking close to the mic still gets through


def test_a_normal_sentence_is_not_cut_off():
    g = SpeechGate(threshold=0.018, adapt=True)
    for _ in range(40):
        g.feed(b"q", 0.003)                            # quiet room
    sent = [g.feed(b"v", 0.06) for _ in range(100)]    # 5 s sentence
    assert all(sent)
