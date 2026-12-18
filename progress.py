"""Daily check-off tracking through GitHub issues.

  python progress.py collect   # read and close past daily issues, update progress.json, write progress_summary.txt
  python progress.py issue     # open today's check-off issue from today_items.json (once per date)

Needs GITHUB_TOKEN and GITHUB_REPOSITORY in the environment.
"""
import json, os, re, sys, urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
API = "https://api.github.com"
REPO = os.environ.get("GITHUB_REPOSITORY", "")
LABEL = "daily-checkoff"
TITLE_RE = re.compile(r"^Check-off (\d{4}-\d{2}-\d{2})")
KEYS = [("main", "Main task"), ("secondary", "If you have time"), ("habit", "Health and spirit")]


def gh(method, path, body=None):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    req.add_header("Accept", "application/vnd.github+json")
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def issues(state):
    out, page = [], 1
    while True:
        batch = gh("GET", f"/repos/{REPO}/issues?labels={LABEL}&state={state}&per_page=100&page={page}")
        out += [i for i in batch if "pull_request" not in i]
        if len(batch) < 100:
            return out
        page += 1


def parse(body):
    done = {}
    for key, label in KEYS:
        m = re.search(r"- \[([ xX])\] \*\*" + re.escape(label), body or "")
        done[key] = bool(m and m.group(1) in "xX")
    return done


def load():
    return json.load(open("progress.json")) if os.path.exists("progress.json") else {}


def local_today():
    return datetime.now(TZ).date()


def spoken(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def summary(progress, today):
    yesterday = (today - timedelta(days=1)).isoformat()
    y = progress.get(yesterday)
    lines = []
    if y is None:
        return ""
    if y["main"]:
        extra = sum(1 for k in ("secondary", "habit") if y.get(k))
        lines.append("Yesterday you finished your main task" + (f", plus {spoken(extra, 'extra item')}." if extra else "."))
    else:
        lines.append("Yesterday's main task isn't checked off. No guilt. Carry it over only if it still matters.")
    streak, d = 0, today - timedelta(days=1)
    while progress.get(d.isoformat(), {}).get("main"):
        streak += 1
        d -= timedelta(days=1)
    week = sum(1 for i in range(1, 8) if progress.get((today - timedelta(days=i)).isoformat(), {}).get("main"))
    if streak >= 2:
        lines.append(f"That's a {streak}-day streak.")
    tracked = sum(1 for i in range(1, 8) if (today - timedelta(days=i)).isoformat() in progress)
    if tracked >= 3:
        lines.append(f"You've done your main task on {week} of the last {tracked} days.")
    return " ".join(lines)


def collect():
    today = local_today()
    progress = load()
    for issue in issues("all"):
        m = TITLE_RE.match(issue["title"])
        if not m or m.group(1) >= today.isoformat():
            continue
        progress[m.group(1)] = parse(issue["body"])
        if issue["state"] == "open":
            gh("PATCH", f"/repos/{REPO}/issues/{issue['number']}", {"state": "closed"})
    progress = dict(sorted(progress.items()))
    json.dump(progress, open("progress.json", "w"), indent=1)
    s = summary(progress, today)
    open("progress_summary.txt", "w", encoding="utf-8").write(s)
    print(s or "(no progress yet)")


def open_issue():
    if not os.path.exists("today_items.json"):
        print("no items for today")
        return
    items = json.load(open("today_items.json", encoding="utf-8"))
    title = f"Check-off {items['date']}"
    if any(i["title"] == title for i in issues("all")):
        print("already open:", title)
        return
    try:
        gh("POST", f"/repos/{REPO}/labels", {"name": LABEL, "color": "2da44e"})
    except Exception:
        pass
    when = date.fromisoformat(items["date"]).strftime("%A, %B %-d")
    body = [f"Tick what you finish on {when}. Tomorrow's briefing reads this.", ""]
    for key, label in KEYS:
        if items.get(key):
            body.append(f"- [ ] **{label}:** {items[key]}")
    gh("POST", f"/repos/{REPO}/issues", {"title": title, "body": "\n".join(body), "labels": [LABEL]})
    print("opened:", title)


if __name__ == "__main__":
    {"collect": collect, "issue": open_issue}[sys.argv[1]]()
