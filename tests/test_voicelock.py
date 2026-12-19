import numpy as np
import pytest

import policy
import speaker


def test_fbank_shape():
    x = (np.random.randn(16000) * 3000).astype(np.int16)
    f = speaker.fbank(x)
    assert f.shape == (98, 80)
    assert abs(float(f.mean())) < 1e-3            # mean-normalised


@pytest.mark.parametrize("role,tool,ok", [
    ("author", "open_url", True), ("author", "power", True), ("author", "learn_voice", True),
    ("coauthor", "open_url", True), ("coauthor", "power", False), ("coauthor", "set_voice_role", False),
    ("guest", "open_url", False), ("unknown", "type_text", False), ("ignored", "open_url", False),
    ("guest", "list_voices", True),
])
def test_policy_with_lock(role, tool, ok):
    assert policy.decide(role, tool, has_author=True)[0] is ok


def test_policy_before_enrollment():
    assert policy.decide("unknown", "open_url", has_author=False)[0]
    assert policy.decide("unknown", "learn_voice", has_author=False)[0]
    ok, why = policy.decide("unknown", "uninstall_app", has_author=False)
    assert not ok and "voice" in why


@pytest.mark.skipif(not speaker.MODEL.exists(), reason="speaker model not downloaded")
def test_roles_and_identify(tmp_path, monkeypatch):
    vp = speaker.Voiceprints(store=tmp_path)
    a = np.zeros(256, np.float32); a[0] = 1
    b = np.zeros(256, np.float32); b[1] = 1
    vp.people = {"boss": {"role": "author", "vec": a, "vecs": a[None]}, "ali": {"role": "coauthor", "vec": b, "vecs": b[None]}}
    monkeypatch.setattr(vp, "embed", lambda pcm: a)
    assert vp.identify(np.zeros(32000, np.int16))[:2] == ("boss", "author")
    monkeypatch.setattr(vp, "embed", lambda pcm: (a + b) / np.sqrt(2) * 0 + np.eye(256, dtype=np.float32)[5])
    assert vp.identify(np.zeros(32000, np.int16))[1] == "guest"
    assert vp.set_role("ali", "ignored")["ok"] and vp.people["ali"]["role"] == "ignored"
    assert not vp.set_role("boss", "guest")["ok"]          # the Boss can't be demoted


def test_speaker_note_wording():
    import agent
    assert "the Boss" in agent.speaker_note("boss", "author")
    n = agent.speaker_note(None, "guest")
    assert "NOT from the Boss" in n and "call them Boss" in n
    assert "Ali" in agent.speaker_note("ali", "coauthor") and "not the Boss" in agent.speaker_note("ali", "coauthor")
    assert "silent" in agent.speaker_note("sam", "ignored")


@pytest.mark.skipif(not speaker.MODEL.exists(), reason="speaker model not downloaded")
def test_boss_always_author_and_adapts(tmp_path, monkeypatch):
    vp = speaker.Voiceprints(store=tmp_path)
    monkeypatch.setattr(vp, "embed", lambda pcm: np.eye(256, dtype=np.float32)[0])
    vp.enroll("boss", np.zeros(16000 * 12, np.int16), "coauthor")     # wrong role requested
    assert vp.people["boss"]["role"] == "author"
    before = vp.people["boss"]["vec"].copy()
    e = np.eye(256, dtype=np.float32)[0] * 0.9 + np.eye(256, dtype=np.float32)[1] * 0.44
    monkeypatch.setattr(vp, "embed", lambda pcm: e / np.linalg.norm(e))
    name, role, s = vp.identify(np.zeros(32000, np.int16))
    assert role == "author" and s > 0.62
    assert not np.allclose(before, vp.people["boss"]["vec"])          # learned a bit from a confident match


@pytest.mark.skipif(not speaker.MODEL.exists(), reason="speaker model not downloaded")
def test_several_samples_cover_different_moods(tmp_path, monkeypatch):
    vp = speaker.Voiceprints(store=tmp_path)
    calm, shouting = np.eye(256, dtype=np.float32)[0], np.eye(256, dtype=np.float32)[1]
    monkeypatch.setattr(vp, "embed", lambda pcm: calm)
    vp.enroll("boss", np.zeros(16000 * 12, np.int16), "author")
    monkeypatch.setattr(vp, "embed", lambda pcm: shouting)
    assert vp.identify(np.zeros(32000, np.int16))[1] == "guest"          # new mood not known yet
    assert vp.add_sample("boss", shouting)["ok"]                           # "that was me"
    assert vp.identify(np.zeros(32000, np.int16))[1] == "author"
    vp2 = speaker.Voiceprints(store=tmp_path)                              # survives restart
    assert vp2.people["boss"]["vecs"].shape == (2, 256)


def test_that_was_me_needs_the_boss():
    assert policy.decide("guest", "that_was_me", has_author=True)[0] is False
    assert policy.decide("author", "that_was_me", has_author=True)[0] is True


# ---- steadier recognition ----
import agent


@pytest.mark.skipif(not speaker.MODEL.exists(), reason="speaker model not downloaded")
def test_boss_wins_near_ties_and_grows_new_samples(tmp_path, monkeypatch):
    vp = speaker.Voiceprints(store=tmp_path)
    a = np.zeros(256, np.float32); a[0] = 1
    b = np.zeros(256, np.float32); b[0] = 0.6; b[1] = 0.8           # a look-alike voiceprint
    vp.people = {"boss": {"role": "author", "vec": a, "vecs": a[None]},
                 "alex": {"role": "guest", "vec": b, "vecs": b[None]}}
    e = np.zeros(256, np.float32); e[0] = 0.55; e[1] = 0.3375; e[2] = 0.764   # boss 0.55, alex 0.60
    monkeypatch.setattr(vp, "embed", lambda pcm: e)
    assert vp.identify(np.zeros(32000, np.int16))[:2] == ("boss", "author")
    f = np.zeros(256, np.float32); f[0] = 0.7; f[2] = 0.714; f /= np.linalg.norm(f)    # confident, new mood
    monkeypatch.setattr(vp, "embed", lambda pcm: f)
    assert vp.identify(np.zeros(32000, np.int16))[1] == "author"
    assert len(vp.people["boss"]["vecs"]) == 2


def test_resolve_identity():
    # early + unsure: wait for the whole sentence instead of calling the Boss a stranger
    assert agent.resolve_identity(None, "guest", 0.20, 999, early=True) is None
    # right after a sure match, a muffled sentence that still sounds like him counts as probably-him
    assert agent.resolve_identity(None, "guest", 0.38, 5, early=False) == ("boss", "likely_author")
    # ...but not long after, and not if it doesn't sound like him
    assert agent.resolve_identity(None, "guest", 0.38, 60, early=False) == (None, "guest")
    assert agent.resolve_identity(None, "guest", 0.10, 5, early=False) == (None, "guest")
    assert agent.resolve_identity("boss", "author", 0.7, 999, early=True) == ("boss", "author")


def test_probably_boss_can_do_normal_things_but_not_critical():
    assert policy.decide("likely_author", "open_url", True)[0]
    assert not policy.decide("likely_author", "power", True)[0]
    assert not policy.decide("likely_author", "that_was_me", True)[0]
    assert "likely_author" and "probably the Boss" in agent.speaker_note("boss", "likely_author")
