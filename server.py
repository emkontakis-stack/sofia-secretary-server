"""
server.py — Cloud server για τη Σοφία
Τρέχει στο Railway, καλείται από το Retell AI ως custom tool.
"""
import os
import json
import tempfile
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI()

API_KEY = os.environ.get("SOFIA_API_KEY", "")

def _check_auth(x_api_key: str):
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")

def _get_creds():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request

    token_json = os.environ.get("GOOGLE_TOKEN_JSON")
    if not token_json:
        raise RuntimeError("GOOGLE_TOKEN_JSON env var not set")

    token_data = json.loads(token_json)
    scopes = [
        "https://www.googleapis.com/auth/calendar.readonly",
        "https://www.googleapis.com/auth/gmail.send",
    ]
    creds = Credentials.from_authorized_user_info(token_data, scopes)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        # Ανανέωση token στο env (για logging μόνο, δεν αποθηκεύεται persistent)
    return creds


class CalendarRequest(BaseModel):
    days: int = 1

class EmailRequest(BaseModel):
    to: str
    subject: str
    body: str


@app.get("/health")
def health():
    return {"status": "ok", "service": "Sofia Secretary"}


@app.post("/calendar")
def get_calendar(req: CalendarRequest, x_api_key: str = Header(default="")):
    _check_auth(x_api_key)
    try:
        from googleapiclient.discovery import build
        creds = _get_creds()
        service = build("calendar", "v3", credentials=creds)

        now = datetime.now(timezone.utc)
        end = now + timedelta(days=req.days)
        result = service.events().list(
            calendarId="primary",
            timeMin=now.isoformat(),
            timeMax=end.isoformat(),
            singleEvents=True,
            orderBy="startTime",
            maxResults=20,
        ).execute()

        events = result.get("items", [])
        formatted = []
        for e in events:
            start = e["start"].get("dateTime", e["start"].get("date", ""))
            if "T" in start:
                dt = datetime.fromisoformat(start)
                # Μετατροπή σε ώρα Αθήνας (UTC+3)
                athens = dt.astimezone(timezone(timedelta(hours=3)))
                time_str = athens.strftime("%H:%M")
            else:
                time_str = "Όλη μέρα"
            formatted.append({
                "title": e.get("summary", "(χωρίς τίτλο)"),
                "time": time_str,
                "location": e.get("location", ""),
            })

        if not formatted:
            return {"success": True, "message": "Δεν έχεις κανένα ραντεβού σήμερα.", "events": []}

        lines = [f"{e['time']} — {e['title']}" + (f" ({e['location']})" if e["location"] else "") for e in formatted]
        summary = "Το πρόγραμμά σου:\n" + "\n".join(lines)
        return {"success": True, "message": summary, "events": formatted}

    except Exception as e:
        return {"success": False, "message": f"Σφάλμα ημερολογίου: {e}"}


@app.post("/email")
def send_email(req: EmailRequest, x_api_key: str = Header(default="")):
    _check_auth(x_api_key)
    try:
        import base64
        from email.mime.text import MIMEText
        from googleapiclient.discovery import build

        creds = _get_creds()
        service = build("gmail", "v1", credentials=creds)

        msg = MIMEText(req.body, "plain", "utf-8")
        msg["to"] = req.to
        msg["subject"] = req.subject
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        service.users().messages().send(userId="me", body={"raw": raw}).execute()
        return {"success": True, "message": f"Email στάλθηκε στο {req.to}"}
    except Exception as e:
        return {"success": False, "message": f"Σφάλμα email: {e}"}
