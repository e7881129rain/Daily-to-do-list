#!/usr/bin/env python3
"""Offline daily reminder CLI and Windows Toast notifier."""

from __future__ import annotations

import argparse
import calendar
import csv
import datetime as dt
import http.server
import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / "reminders.csv"
STATE_PATH = BASE_DIR / ".notified_state.json"

FIELDNAMES = [
    "id",
    "title",
    "category",
    "due_date",
    "repeat",
    "remind_days",
    "status",
    "notes",
]

VALID_REPEATS = {"none", "monthly", "yearly"}


def ensure_csv_exists() -> None:
    """Create an empty reminders.csv with UTF-8 BOM if it does not exist."""
    if not CSV_PATH.exists():
        with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
            writer.writeheader()


def load_reminders() -> list[dict[str, str]]:
    """Load all rows from reminders.csv."""
    ensure_csv_exists()
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return [row for row in reader if row.get("title", "").strip()]


def save_reminders(rows: list[dict[str, str]]) -> None:
    """Write all rows back to reminders.csv with UTF-8 BOM for Excel."""
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def parse_date(date_str: str) -> dt.date:
    """Parse YYYY-MM-DD date string."""
    return dt.date.fromisoformat(date_str.strip())


def add_months(d: dt.date, months: int) -> dt.date:
    """Advance date by N months, clamping day to the target month's last day."""
    year = d.year + (d.month - 1 + months) // 12
    month = (d.month - 1 + months) % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return dt.date(year, month, min(d.day, last_day))


def classify_urgency(delta_days: int) -> tuple[int, str]:
    """Return sort priority and Traditional Chinese urgency label."""
    if delta_days < 0:
        return (0, f"已過期 {-delta_days} 天")
    if delta_days == 0:
        return (1, "今日到期")
    return (2, f"還有 {delta_days} 天")


def get_due_items(today: dt.date) -> list[dict[str, Any]]:
    """Return active items that are overdue, due today, or within remind_days."""
    due_items: list[dict[str, Any]] = []
    for row in load_reminders():
        if row.get("status", "active").strip().lower() != "active":
            continue
        try:
            due_date = parse_date(row["due_date"])
            remind_days = int(row.get("remind_days") or 3)
        except (ValueError, KeyError):
            continue

        delta_days = (due_date - today).days
        if delta_days <= remind_days:
            priority, urgency = classify_urgency(delta_days)
            due_items.append(
                {
                    "id": row["id"].strip(),
                    "title": row["title"].strip(),
                    "category": row.get("category", "").strip() or "一般",
                    "due_date": due_date,
                    "delta_days": delta_days,
                    "priority": priority,
                    "urgency": urgency,
                    "repeat": row.get("repeat", "none").strip().lower(),
                    "notes": row.get("notes", "").strip(),
                }
            )

    due_items.sort(key=lambda x: (x["priority"], x["delta_days"], x["id"]))
    return due_items


def load_notified_ids(today: dt.date) -> set[str]:
    """Load item IDs already notified today."""
    if not STATE_PATH.exists():
        return set()
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if data.get("date") == today.isoformat():
            return set(str(i) for i in data.get("notified_ids", []))
    except (json.JSONDecodeError, OSError):
        pass
    return set()


def save_notified_ids(today: dt.date, notified_ids: set[str]) -> None:
    """Persist item IDs notified today."""
    payload = {"date": today.isoformat(), "notified_ids": sorted(notified_ids)}
    STATE_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def send_windows_toast(title: str, body: str) -> bool:
    """Send a native Windows 10/11 Toast notification via PowerShell."""
    ps_script = f"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$template = @"
<toast>
  <visual>
    <binding template="ToastGeneric">
      <text>{title}</text>
      <text>{body}</text>
    </binding>
  </visual>
</toast>
"@
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml($template)
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("DailyToDoReminder").Show($toast)
"""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    result = subprocess.run(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
        capture_output=True,
        text=True,
        creationflags=creationflags,
    )
    return result.returncode == 0


def send_macos_notification(title: str, body: str) -> bool:
    """Send a native macOS notification via osascript."""
    script = f"display notification {json.dumps(body)} with title {json.dumps(title)}"
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def send_notification(title: str, body: str) -> bool:
    """Dispatch desktop notification based on current OS."""
    if sys.platform == "darwin":
        return send_macos_notification(title, body)
    if sys.platform == "win32":
        return send_windows_toast(xml_escape(title), xml_escape(body))
    return False


def cmd_check(args: argparse.Namespace) -> int:
    """Print today's due/upcoming reminders in the terminal."""
    today = dt.date.today()
    items = get_due_items(today)
    if not items:
        print(f"[{today.isoformat()}] 目前沒有到期或即將到期的項目。")
        return 0

    print(f"=== 提醒摘要 ({today.isoformat()}) ===")
    for item in items:
        print(
            f"#{item['id']} [{item['urgency']}] [{item['category']}] "
            f"{item['title']} (到期日: {item['due_date'].isoformat()})"
        )
        if item["notes"]:
            print(f"   備註: {item['notes']}")
    return 0


def cmd_notify(args: argparse.Namespace) -> int:
    """Send Windows Toast notification for unnotified due items (quiet if none)."""
    today = dt.date.today()
    items = get_due_items(today)
    if not items:
        return 0

    already_notified = load_notified_ids(today)
    pending = [item for item in items if item["id"] not in already_notified]
    if not pending:
        return 0

    lines = [
        f"[{item['urgency']}] {item['category']} - {item['title']}"
        for item in pending[:5]
    ]
    if len(pending) > 5:
        lines.append(f"...還有 {len(pending) - 5} 項，請執行 remind.py check 查看")

    title = f"今日待辦與到期提醒 ({len(pending)} 項)"
    body = "\n".join(lines)

    if send_notification(title, body):
        already_notified.update(item["id"] for item in pending)
        save_notified_ids(today, already_notified)
        return 0
    return 1


def cmd_list(args: argparse.Namespace) -> int:
    """List upcoming reminders within N days, or all items."""
    today = dt.date.today()
    rows = load_reminders()
    results: list[tuple[int, dt.date, dict[str, str], str]] = []

    for row in rows:
        status = row.get("status", "active").strip().lower()
        if not args.all and status != "active":
            continue
        cat = row.get("category", "").strip() or "一般"
        if args.category and cat != args.category:
            continue
        try:
            due_date = parse_date(row["due_date"])
        except ValueError:
            continue

        delta_days = (due_date - today).days
        if not args.all and delta_days > args.days:
            continue

        priority, urgency = classify_urgency(delta_days)
        results.append((priority, due_date, row, urgency))

    results.sort(key=lambda x: (x[0], x[1], x[2].get("id", "")))
    if not results:
        print(f"未來 {args.days} 天內沒有符合條件的項目。")
        return 0

    print(f"=== 項目清單 ({'全部' if args.all else f'未來 {args.days} 天內'}) ===")
    for _, due_date, row, urgency in results:
        status = row.get("status", "active").strip()
        repeat = row.get("repeat", "none").strip()
        cat = row.get("category", "").strip() or "一般"
        print(
            f"#{row['id'].strip()} [{status}] [{urgency}] [{cat}] "
            f"{row['title'].strip()} | {due_date.isoformat()} | 週期: {repeat}"
        )
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    """Add a new reminder item to reminders.csv."""
    try:
        parse_date(args.date)
    except ValueError:
        print("錯誤：日期格式必須為 YYYY-MM-DD，例如 2026-12-31。", file=sys.stderr)
        return 1

    rows = load_reminders()
    max_id = max((int(r["id"]) for r in rows if r.get("id", "").isdigit()), default=0)
    new_id = str(max_id + 1)

    rows.append(
        {
            "id": new_id,
            "title": args.title,
            "category": args.category,
            "due_date": args.date,
            "repeat": args.repeat,
            "remind_days": str(args.remind),
            "status": "active",
            "notes": args.notes,
        }
    )
    save_reminders(rows)
    print(f"已新增 #{new_id}：{args.title}（到期日 {args.date}，週期 {args.repeat}）")
    return 0


def advance_or_complete(target_id: str) -> tuple[bool, str]:
    """Mark an item done, or advance due_date if recurring."""
    rows = load_reminders()
    for row in rows:
        if row.get("id", "").strip() == target_id:
            repeat = row.get("repeat", "none").strip().lower()
            try:
                cur_date = parse_date(row["due_date"])
            except ValueError:
                return False, f"#{target_id} 的日期格式無效：{row.get('due_date', '')}"

            if repeat == "monthly":
                row["due_date"] = add_months(cur_date, 1).isoformat()
                save_reminders(rows)
                return True, f"#{target_id}「{row['title']}」已推進至下一期：{row['due_date']}"
            if repeat == "yearly":
                row["due_date"] = add_months(cur_date, 12).isoformat()
                save_reminders(rows)
                return True, f"#{target_id}「{row['title']}」已推進至下一年：{row['due_date']}"

            row["status"] = "done"
            save_reminders(rows)
            return True, f"#{target_id}「{row['title']}」已標記為完成 (done)。"

    return False, f"找不到編號 #{target_id} 的項目。"


def snooze_item(target_id: str, days: int) -> tuple[bool, str]:
    """Postpone an item's due_date by N days."""
    rows = load_reminders()
    for row in rows:
        if row.get("id", "").strip() == target_id:
            try:
                cur_date = parse_date(row["due_date"])
            except ValueError:
                return False, f"#{target_id} 的日期格式無效：{row.get('due_date', '')}"
            new_date = cur_date + dt.timedelta(days=days)
            row["due_date"] = new_date.isoformat()
            save_reminders(rows)
            return True, f"#{target_id}「{row['title']}」已延後 {days} 天，新到期日：{row['due_date']}"
    return False, f"找不到編號 #{target_id} 的項目。"


def set_item_status(target_id: str, new_status: str) -> tuple[bool, str]:
    """Update an item's status."""
    rows = load_reminders()
    for row in rows:
        if row.get("id", "").strip() == target_id:
            row["status"] = new_status
            save_reminders(rows)
            return True, f"#{target_id}「{row['title']}」狀態已更新為：{new_status}"
    return False, f"找不到編號 #{target_id} 的項目。"


def cmd_done(args: argparse.Namespace) -> int:
    """Mark an item done, or advance due_date if recurring."""
    ok, msg = advance_or_complete(str(args.id).strip())
    print(msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def cmd_snooze(args: argparse.Namespace) -> int:
    """Postpone an item's due_date by N days."""
    ok, msg = snooze_item(str(args.id).strip(), args.days)
    print(msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def cmd_pause(args: argparse.Namespace) -> int:
    """Pause an item so it stops triggering reminders."""
    ok, msg = set_item_status(str(args.id).strip(), "paused")
    print(msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def cmd_resume(args: argparse.Namespace) -> int:
    """Resume a paused item."""
    ok, msg = set_item_status(str(args.id).strip(), "active")
    print(msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def _upsert_imported_events(events: list[dict[str, str]]) -> tuple[int, int]:
    """Append imported events to reminders.csv, skipping existing (title, due_date)."""
    rows = load_reminders()
    existing = {
        (r.get("title", "").strip(), r.get("due_date", "").strip()) for r in rows
    }
    max_id = max((int(r["id"]) for r in rows if r.get("id", "").isdigit()), default=0)
    added = 0
    skipped = 0

    for ev in events:
        key = (ev["title"].strip(), ev["due_date"].strip())
        if key in existing:
            skipped += 1
            continue
        max_id += 1
        rows.append(
            {
                "id": str(max_id),
                "title": ev["title"].strip(),
                "category": ev.get("category", "活動"),
                "due_date": ev["due_date"].strip(),
                "repeat": ev.get("repeat", "none"),
                "remind_days": str(ev.get("remind_days", "3")),
                "status": "active",
                "notes": ev.get("notes", "").strip(),
            }
        )
        existing.add(key)
        added += 1

    if added:
        save_reminders(rows)
    return added, skipped


def _parse_ics_date(val: str) -> str | None:
    """Parse DTSTART value (e.g. 20261215 or 20261215T090000Z) to YYYY-MM-DD."""
    m = re.search(r"(\d{4})(\d{2})(\d{2})", val.strip())
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return None


def cmd_import_ics(args: argparse.Namespace) -> int:
    """Import VEVENT entries from a local .ics file."""
    ics_path = Path(args.file)
    if not ics_path.exists():
        print(f"找不到檔案：{ics_path}", file=sys.stderr)
        return 1

    raw = ics_path.read_text(encoding="utf-8", errors="replace")
    unfolded = re.sub(r"\r?\n[ \t]", "", raw)
    events: list[dict[str, str]] = []

    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, flags=re.DOTALL):
        summary = ""
        due_date = None
        repeat = "none"
        notes = ""
        for line in block.splitlines():
            if line.startswith("SUMMARY:"):
                summary = line.split(":", 1)[1].strip()
            elif line.startswith("DTSTART"):
                due_date = _parse_ics_date(line.split(":", 1)[1])
            elif line.startswith("RRULE:"):
                if "FREQ=MONTHLY" in line:
                    repeat = "monthly"
                elif "FREQ=YEARLY" in line:
                    repeat = "yearly"
            elif line.startswith("DESCRIPTION:"):
                notes = line.split(":", 1)[1].replace("\\n", " ").strip()[:120]

        if summary and due_date:
            events.append(
                {
                    "title": summary,
                    "due_date": due_date,
                    "repeat": repeat,
                    "category": "行事曆",
                    "notes": notes,
                }
            )

    added, skipped = _upsert_imported_events(events)
    print(f"ICS 匯入完成：新增 {added} 筆，略過重複 {skipped} 筆。")
    return 0


def cmd_import_mac_cal(args: argparse.Namespace) -> int:
    """Import upcoming events from macOS Calendar app via osascript."""
    if sys.platform != "darwin":
        print("此指令僅支援 macOS 系統。", file=sys.stderr)
        return 1

    days = args.days
    script = f"""
set startDate to current date
set time of startDate to 0
set endDate to startDate + ({days} * days)
set outputLines to {{}}
tell application "Calendar"
    repeat with cal in calendars
        set evs to (every event of cal whose start date >= startDate and start date <= endDate)
        repeat with ev in evs
            set d to start date of ev
            set y to year of d as string
            set m to text -2 thru -1 of ("0" & ((month of d as integer) as string))
            set dy to text -2 thru -1 of ("0" & (day of d as string))
            set end of outputLines to (summary of ev) & "||" & y & "-" & m & "-" & dy
        end repeat
    end repeat
end tell
set AppleScript's text item delimiters to linefeed
return outputLines as string
"""
    res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if res.returncode != 0:
        print(f"讀取 macOS 行事曆失敗：{res.stderr.strip()}", file=sys.stderr)
        return 1

    events: list[dict[str, str]] = []
    for line in res.stdout.splitlines():
        if "||" not in line:
            continue
        title, due_date = line.rsplit("||", 1)
        if title.strip() and _parse_ics_date(due_date.replace("-", "")):
            events.append(
                {"title": title.strip(), "due_date": due_date.strip(), "category": "行事曆"}
            )

    added, skipped = _upsert_imported_events(events)
    print(f"macOS 行事曆匯入完成：新增 {added} 筆，略過重複 {skipped} 筆。")
    return 0


def cmd_import_gcal(args: argparse.Namespace) -> int:
    """Import upcoming events from Google Calendar API using an OAuth access token."""
    token = args.token.strip()
    if not token:
        token_file = BASE_DIR / ".gcal_token.txt"
        if token_file.exists():
            token = token_file.read_text(encoding="utf-8").strip()
    if not token:
        print(
            "請提供 Google Calendar OAuth Access Token：\n"
            "  python remind.py import-gcal --token <YOUR_ACCESS_TOKEN>\n"
            "或將 Token 存放在 .gcal_token.txt 中。",
            file=sys.stderr,
        )
        return 1

    now = dt.datetime.now(dt.timezone.utc)
    time_min = now.isoformat().replace("+00:00", "Z")
    time_max = (now + dt.timedelta(days=args.days)).isoformat().replace("+00:00", "Z")
    params = urllib.parse.urlencode(
        {
            "timeMin": time_min,
            "timeMax": time_max,
            "singleEvents": "true",
            "orderBy": "startTime",
        }
    )
    cal_id = urllib.parse.quote(args.calendar, safe="")
    url = f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events?{params}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"Google Calendar API 錯誤 ({e.code})：{e.reason}", file=sys.stderr)
        return 1
    except urllib.error.URLError as e:
        print(f"網路連線失敗：{e.reason}", file=sys.stderr)
        return 1

    events: list[dict[str, str]] = []
    for item in data.get("items", []):
        title = item.get("summary", "").strip()
        start = item.get("start", {})
        raw_date = start.get("date") or start.get("dateTime", "")
        due_date = raw_date[:10] if len(raw_date) >= 10 else ""
        if title and due_date:
            events.append(
                {
                    "title": title,
                    "due_date": due_date,
                    "category": "行事曆",
                    "notes": item.get("description", "")[:120],
                }
            )

    added, skipped = _upsert_imported_events(events)
    print(f"Google 行事曆匯入完成：新增 {added} 筆，略過重複 {skipped} 筆。")
    return 0


def oauth_login_gcal() -> tuple[bool, str]:
    """Run local OAuth 2.0 flow using credentials.json and save .gcal_token.txt."""
    cred_path = BASE_DIR / "credentials.json"
    if not cred_path.exists():
        return False, "找不到 credentials.json，請先依說明從 Google Cloud Console 下載。"

    try:
        cred_data = json.loads(cred_path.read_text(encoding="utf-8"))
        cfg = cred_data.get("installed") or cred_data.get("web") or {}
        client_id = cfg["client_id"]
        client_secret = cfg["client_secret"]
    except (json.JSONDecodeError, KeyError, OSError):
        return False, "credentials.json 格式不正確。"

    auth_code: dict[str, str] = {}

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if "code" in qs:
                auth_code["code"] = qs["code"][0]
                body = "<h2>授權成功！請關閉此分頁並回到提醒工具。</h2>".encode("utf-8")
            else:
                auth_code["error"] = qs.get("error", ["unknown"])[0]
                body = "<h2>授權失敗或已取消，請關閉此分頁。</h2>".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), CallbackHandler)
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}"

    auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/calendar.readonly",
            "access_type": "offline",
            "prompt": "consent",
        }
    )
    webbrowser.open(auth_url)
    server.timeout = 120
    server.handle_request()
    server.server_close()

    if "code" not in auth_code:
        return False, f"未取得授權碼：{auth_code.get('error', '逾時或使用者取消')}"

    token_req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=urllib.parse.urlencode(
            {
                "code": auth_code["code"],
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(token_req, timeout=15) as resp:
            token_data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError) as e:
        return False, f"換取 Token 失敗：{e}"

    access_token = token_data.get("access_token", "").strip()
    if not access_token:
        return False, "Google 未回傳 access_token。"

    (BASE_DIR / ".gcal_token.txt").write_text(access_token, encoding="utf-8")
    return True, access_token


def cmd_summary(args: argparse.Namespace) -> int:
    """Print weekly overview: overdue, this week (0-7d), next week (8-14d)."""
    today = dt.date.today()
    overdue, this_week, next_week = [], [], []
    for row in load_reminders():
        if row.get("status", "active").strip().lower() != "active":
            continue
        try:
            due_date = parse_date(row["due_date"])
        except ValueError:
            continue
        delta = (due_date - today).days
        entry = f"#{row['id'].strip()} [{row.get('category', '').strip() or '一般'}] {row['title'].strip()} ({due_date.isoformat()})"
        if delta < 0:
            overdue.append(entry)
        elif delta <= 7:
            this_week.append(entry)
        elif delta <= 14:
            next_week.append(entry)

    print(f"=== 週報摘要 ({today.isoformat()}) ===")
    print(f"已過期 ({len(overdue)} 項):")
    for e in overdue:
        print(f"  - {e}")
    print(f"本週到期 0~7 天 ({len(this_week)} 項):")
    for e in this_week:
        print(f"  - {e}")
    print(f"下週預告 8~14 天 ({len(next_week)} 項):")
    for e in next_week:
        print(f"  - {e}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="本機行程／待辦／續約到期提醒小工具")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("check", help="在終端機顯示今日到期與即將到期摘要")
    sub.add_parser("notify", help="背景檢查並發送 Windows 桌面通知（無到期時靜默）")

    p_list = sub.add_parser("list", help="列出未來 N 天內或全部項目")
    p_list.add_argument("--days", type=int, default=30, help="顯示未來幾天內的項目（預設 30）")
    p_list.add_argument("--category", default="", help="依分類篩選（如：繳費、訂閱）")
    p_list.add_argument("--all", action="store_true", help="顯示全部項目（包含已完成與暫停）")

    p_add = sub.add_parser("add", help="快速新增一筆提醒項目")
    p_add.add_argument("title", help="項目名稱")
    p_add.add_argument("--date", required=True, help="到期日 (YYYY-MM-DD)")
    p_add.add_argument("--category", default="一般", help="分類標籤（如：繳費、訂閱、證照、活動）")
    p_add.add_argument(
        "--repeat",
        choices=sorted(VALID_REPEATS),
        default="none",
        help="週期：none / monthly / yearly（預設 none）",
    )
    p_add.add_argument("--remind", type=int, default=3, help="提前幾天開始提醒（預設 3）")
    p_add.add_argument("--notes", default="", help="備註")

    p_done = sub.add_parser("done", help="標記項目完成（週期項目會自動推進至下一期）")
    p_done.add_argument("id", help="項目編號")

    p_snooze = sub.add_parser("snooze", help="將項目到期日延後 N 天")
    p_snooze.add_argument("id", help="項目編號")
    p_snooze.add_argument("days", type=int, help="延後天數")

    p_pause = sub.add_parser("pause", help="暫停項目提醒")
    p_pause.add_argument("id", help="項目編號")

    p_resume = sub.add_parser("resume", help="恢復已暫停的項目提醒")
    p_resume.add_argument("id", help="項目編號")

    sub.add_parser("summary", help="顯示已過期、本週到期與下週預告摘要")

    p_ics = sub.add_parser("import-ics", help="從 .ics 行事曆檔匯入活動")
    p_ics.add_argument("file", help=".ics 檔案路徑")

    p_mac = sub.add_parser("import-mac-cal", help="從 macOS 行事曆 App 匯入未來活動")
    p_mac.add_argument("--days", type=int, default=30, help="匯入未來幾天內的活動（預設 30）")

    p_gcal = sub.add_parser("import-gcal", help="從 Google Calendar API 匯入未來活動")
    p_gcal.add_argument("--days", type=int, default=30, help="匯入未來幾天內的活動（預設 30）")
    p_gcal.add_argument("--calendar", default="primary", help="行事曆 ID（預設 primary）")
    p_gcal.add_argument("--token", default="", help="Google OAuth Access Token")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.command in (None, "check"):
        return cmd_check(args)
    if args.command == "notify":
        return cmd_notify(args)
    if args.command == "list":
        return cmd_list(args)
    if args.command == "add":
        return cmd_add(args)
    if args.command == "done":
        return cmd_done(args)
    if args.command == "snooze":
        return cmd_snooze(args)
    if args.command == "pause":
        return cmd_pause(args)
    if args.command == "resume":
        return cmd_resume(args)
    if args.command == "summary":
        return cmd_summary(args)
    if args.command == "import-ics":
        return cmd_import_ics(args)
    if args.command == "import-mac-cal":
        return cmd_import_mac_cal(args)
    if args.command == "import-gcal":
        return cmd_import_gcal(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
