import app.auth as auth


def test_signup_can_be_closed(monkeypatch):
    monkeypatch.setattr(auth, "ALLOW_SIGNUP", False)
    monkeypatch.setattr(auth, "SIGNUP_EMAILS", set())

    assert not auth.signup_allowed("anyone@example.com")
    assert not auth.signup_available()


def test_signup_allowlist_overrides_the_global_switch(monkeypatch):
    monkeypatch.setattr(auth, "ALLOW_SIGNUP", False)
    monkeypatch.setattr(auth, "SIGNUP_EMAILS", {"allowed@example.com"})

    assert auth.signup_allowed("allowed@example.com")
    assert not auth.signup_allowed("other@example.com")
    assert auth.signup_available()
