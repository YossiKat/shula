import tools_claude_log


def test_is_hq_chat():
    assert tools_claude_log.is_hq_chat("💬 מהמטה: מה קורה?")
    assert tools_claude_log.is_hq_chat("  💬 מהמטה → ג׳סיקה: פוסט")
    assert not tools_claude_log.is_hq_chat("מה קורה?")


def test_log_hq_reply_writes_row(monkeypatch):
    calls = {}

    class Req:
        def execute(self):
            return {}

    class Values:
        def append(self, **kw):
            calls.update(kw)
            return Req()

    class Sheets:
        def spreadsheets(self):
            return self

        def values(self):
            return Values()

    monkeypatch.setattr(tools_claude_log.google_auth, "service", lambda *a, **k: Sheets())
    assert tools_claude_log.log_hq_reply("שלום יוסי")
    row = calls["body"]["values"][0]
    assert row[2] == "💬 צ׳אט המטה – שולה" and row[4] == "שלום יוסי"


def test_log_hq_reply_never_raises(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no scope")
    monkeypatch.setattr(tools_claude_log.google_auth, "service", boom)
    assert tools_claude_log.log_hq_reply("x") is False
