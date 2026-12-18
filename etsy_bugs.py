"""Anonymous bug reports from Report a Bug.

Each report is saved in bug-reports/ in the work folder. If mail.json is there too, it is
also emailed, subject "BatchwiseLab bug", from the owner's own mail account:

    {"username": "you@gmail.com", "app_password": "abcd efgh ijkl mnop", "to": "you@gmail.com"}

("host" and "port" default to Gmail's smtp.gmail.com and 587; "to" defaults to username.)
The owner makes that file on the server themselves; it's never committed or shown to the page.

Anonymous means anonymous: no name, shop, email, internet address or log-on is kept or sent,
only what the person typed, which program was open, and whether it was a phone or a computer.
"""
import json
import os
import smtplib
import ssl
import threading
import time
from datetime import datetime, timezone
from email.message import EmailMessage

SUBJECT = "BatchwiseLab bug"
MAX_TEXT = 4000
PER_HOUR = 20  # across everyone, so a flood can't fill the owner's inbox
MAIL_FILE, FOLDER = "mail.json", "bug-reports"


class BugProblem(Exception):
    """Something the person can fix, said in plain English."""


class Bugs:
    def __init__(self, workdir, smtp=smtplib.SMTP, background=True):
        self.workdir = workdir  # a function, so it follows etsy_bulk.set_workdir
        self.smtp, self.background = smtp, background
        self.recent, self.lock = [], threading.Lock()

    def mail_settings(self):
        try:
            with open(os.path.join(self.workdir(), MAIL_FILE), encoding="utf-8") as f:
                m = json.load(f)
            if not (m.get("username") and m.get("app_password")):
                return None
            return {"host": m.get("host", "smtp.gmail.com"), "port": int(m.get("port", 587)),
                    "username": m["username"], "app_password": m["app_password"], "to": m.get("to") or m["username"]}
        except (OSError, ValueError, TypeError, AttributeError):
            return None

    def report(self, body):
        text = lambda k, n=MAX_TEXT: str((body or {}).get(k) or "").strip()[:n]
        what = text("what")
        if not what:
            raise BugProblem("Please say what went wrong.")
        if len(str(body.get("what"))) > MAX_TEXT or len(str(body.get("doing") or "")) > MAX_TEXT:
            raise BugProblem(f"Please keep each box under {MAX_TEXT} characters.")
        now = time.time()
        with self.lock:
            self.recent = [t for t in self.recent if now - t < 3600]
            if len(self.recent) >= PER_HOUR:
                raise BugProblem("A lot of reports have come in this hour. Please try again a bit later.")
            self.recent.append(now)
        record = {"time": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "what": what,
                  "doing": text("doing"), "program": text("program", 80), "device": text("device", 20)}
        folder = os.path.join(self.workdir(), FOLDER)
        os.makedirs(folder, exist_ok=True)
        name = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + ".json"
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            json.dump(record, f, indent=1, ensure_ascii=False)
        mail = self.mail_settings()
        if mail:
            job = lambda: self._email(mail, record)
            threading.Thread(target=job, daemon=True).start() if self.background else job()
        return {"saved": True, "emailed": bool(mail)}

    def _email(self, mail, record):
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = SUBJECT, mail["username"], mail["to"]
        msg.set_content(
            f"What went wrong:\n{record['what']}\n\n"
            f"What they were doing:\n{record['doing'] or '(not said)'}\n\n"
            f"Program open: {record['program'] or '(none)'}\nDevice: {record['device'] or '(not known)'}\n"
            f"Sent: {record['time']}\n\nThis report is anonymous.\n")
        try:
            with self.smtp(mail["host"], mail["port"], timeout=20) as s:
                s.starttls(context=ssl.create_default_context())
                s.login(mail["username"], mail["app_password"])
                s.send_message(msg)
        except Exception as e:  # the report is saved already; just say why the email didn't go
            print(f"Couldn't email a bug report ({e.__class__.__name__}). It's saved in {FOLDER}/.")
