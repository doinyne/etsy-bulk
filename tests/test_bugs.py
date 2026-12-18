"""Report a Bug: anonymous reports, saved, and emailed to the owner when mail.json is set up."""
import json
import os

import etsy_bugs
import etsy_bulk as eb
from test_web import web  # noqa: F401  (fixture)
from test_web_login import hosted  # noqa: F401  (a server with a password)


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port, self.steps = host, port, []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        self.steps.append("tls")

    def login(self, user, password):
        self.steps.append(("login", user, password))

    def send_message(self, msg):
        assert self.steps[0] == "tls"  # never log in before the connection is private
        FakeSMTP.sent.append((self.host, self.port, msg))


def saved(folder):
    d = os.path.join(folder, etsy_bugs.FOLDER)
    return [json.load(open(os.path.join(d, n), encoding="utf-8")) for n in sorted(os.listdir(d))] if os.path.isdir(d) else []


def bugs(tmp_path):
    FakeSMTP.sent = []
    return etsy_bugs.Bugs(lambda: str(tmp_path), smtp=FakeSMTP, background=False)


def test_a_report_is_saved_with_nothing_that_says_who_sent_it(web):  # noqa: F811
    status, out = web.call("POST", "/api/bug", {"what": "Send went blank", "doing": "Changing prices",
                                                 "program": "My Shop", "device": "phone", "email": "me@example.com"})
    assert status == 200 and out == {"saved": True, "emailed": False}  # no mail.json: saved only
    [r] = saved(eb.HERE)
    assert set(r) == {"time", "what", "doing", "program", "device"}  # nothing else, whatever is sent
    assert r["what"] == "Send went blank" and r["program"] == "My Shop" and r["device"] == "phone"


def test_an_empty_or_huge_report_is_turned_away_in_plain_english(web):  # noqa: F811
    status, out = web.call("POST", "/api/bug", {"what": "   "})
    assert status == 400 and "what went wrong" in out["error"]
    status, out = web.call("POST", "/api/bug", {"what": "x" * (etsy_bugs.MAX_TEXT + 1)})
    assert status == 400 and "under" in out["error"]
    assert saved(eb.HERE) == []


def test_reports_need_the_page_token_and_a_log_on(web, hosted):  # noqa: F811
    assert web.call("POST", "/api/bug", {"what": "x"}, token=False)[0] == 403
    _, visitor = hosted
    assert visitor().request("POST", "/api/bug", body={"what": "x"})[0] in (303, 401, 403)


def test_with_mail_json_each_report_is_emailed_with_the_subject(tmp_path):
    (tmp_path / "mail.json").write_text(json.dumps({"username": "owner@example.com", "app_password": "app pass"}))
    b = bugs(tmp_path)
    assert b.report({"what": "The Library won't open", "program": "Library", "device": "computer"})["emailed"] is True
    [(host, port, msg)] = FakeSMTP.sent
    assert (host, port) == ("smtp.gmail.com", 587)
    assert msg["Subject"] == "BatchwiseLab bug" and msg["To"] == "owner@example.com" and msg["From"] == "owner@example.com"
    body = msg.get_content()
    assert "The Library won't open" in body and "Program open: Library" in body and "anonymous" in body
    assert len(saved(tmp_path)) == 1  # saved as well, in case the email doesn't arrive


def test_a_failed_email_still_keeps_the_report(tmp_path, capsys):
    (tmp_path / "mail.json").write_text(json.dumps({"username": "o@example.com", "app_password": "p"}))

    class Down(FakeSMTP):
        def login(self, user, password):
            raise OSError("no route")
    b = etsy_bugs.Bugs(lambda: str(tmp_path), smtp=Down, background=False)
    assert b.report({"what": "x"})["saved"] is True
    assert len(saved(tmp_path)) == 1 and "saved in bug-reports" in capsys.readouterr().out


def test_a_flood_of_reports_is_slowed_down(tmp_path):
    b = bugs(tmp_path)
    for _ in range(etsy_bugs.PER_HOUR):
        b.report({"what": "x"})
    try:
        b.report({"what": "one too many"})
        assert False, "should have been refused"
    except etsy_bugs.BugProblem as e:
        assert "try again" in str(e)


def test_mail_settings_are_never_committed():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ignored = open(os.path.join(root, ".gitignore"), encoding="utf-8").read().split()
    assert "/mail.json" in ignored and "/bug-reports/" in ignored
