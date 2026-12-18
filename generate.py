"""Builds today's Alexa Flash Briefing (briefing.json) from the decrypted plan data.

Usage: python generate.py PLAN_JSON [YYYY-MM-DD]
"""
import json, os, re, sys, urllib.request, uuid
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
LAT, LON = 39.95, -75.17  # Philadelphia

TAG_FOCUS = {"CAREER": "career", "EDUCATION": "career", "FINANCE": "finance", "INVEST": "finance",
             "PHL_MULTI": "finance", "BUSINESS": "business", "HEALTH": "personal", "FAITH": "personal",
             "RELATIONSHIPS": "personal", "PERSONAL": "personal"}
FOCUS_WORD = {"career": "career", "finance": "money and property", "business": "business", "personal": "personal"}


def ordinal(n):
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def clean(text, plan):
    for a, b in plan.get("scrub", []):
        text = text.replace(a, b)
    text = re.sub(r"\[[A-Z_/ +]+\]\s*", "", text)
    text = text.replace("’", "'").replace("&", "and").replace("/", " or ")
    return re.sub(r"\s+", " ", text).strip()


def sentence(text):
    text = text.strip().rstrip(".;")
    return text[:1].upper() + text[1:] + "." if text else ""


def lower_first(text):
    text = text.strip().rstrip(".;")
    return text[:1].lower() + text[1:]


def weather():
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={LAT}&longitude={LON}"
           "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weathercode"
           "&temperature_unit=fahrenheit&timezone=America%2FNew_York&forecast_days=1")
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            d = json.load(r)["daily"]
        hi, lo = round(d["temperature_2m_max"][0]), round(d["temperature_2m_min"][0])
        rain = d["precipitation_probability_max"][0]
        code = d["weathercode"][0]
        kind = "snow" if code in (71, 73, 75, 77, 85, 86) else "rain"
        s = f"In Philadelphia today, expect a high of {hi} and a low of {lo}"
        s += f", with a {rain} percent chance of {kind}." if rain and rain >= 20 else ", and it should stay dry."
        if lo <= 32:
            s += " Dress warm."
        return s
    except Exception:
        return "The weather forecast isn't available this morning."


def build(plan, today, progress_line=""):
    key = today.isoformat()
    day = plan["days"].get(key)
    dow = today.strftime("%A")
    when = f"{dow}, {today.strftime('%B')} {ordinal(today.day)}"
    parts = [f"Good morning. It's {when}.", weather()]
    if progress_line:
        parts.append(progress_line)
    build.items = None
    if not day:
        parts.append("There's no plan entry for today, so pick one small step toward your goals.")
        return " ".join(parts)

    month = plan["months"].get(day["month"], {})
    tag = re.match(r"\[([A-Z_]+)", day["main"])
    focus_key = TAG_FOCUS.get(tag.group(1), "personal") if tag else "personal"
    focus = clean(month.get(focus_key, ""), plan)

    main = clean(day["main"], plan)
    main = re.sub(r"for the (career|property|business|personal|finance) focus above",
                  "for this month's focus", main)
    main = main.replace("against the finish line above", "against this week's goals")
    main = re.sub(r"toward ([A-Z])", lambda m: "toward " + m.group(1).lower(), main)

    if today.day == 1 and month.get("finish") and month["finish"].rstrip(".") not in day["main"]:
        parts.append(f"It's the first of the month. This month's finish line: {lower_first(clean(month['finish'], plan))}.")
    if dow == "Monday":
        parts.append("It's Monday, so choose your top three outcomes for the week: one for your career, one for money or property, and one personal.")

    parts.append(f"Your main task today: {lower_first(main)}.")
    wk = day["week"].get("objective")
    if wk:
        parts.append(f"Why it matters: this week's goal is to {lower_first(wk)}")
        parts[-1] += "."
    if focus:
        parts.append(f"It moves this month's {FOCUS_WORD[focus_key]} focus forward: {lower_first(focus)}.")
    year = plan.get("years", {}).get(str(today.year))
    if year:
        parts.append(f"That builds toward this year's target, to {year}, and your five-year goal of {plan.get('five_year')}.")
    sec = clean(day["secondary"], plan)
    build.items = {"date": key, "main": sentence(main), "secondary": sentence(sec),
                   "habit": sentence(clean(day["cue"], plan))}
    if sec:
        parts.append(f"If you have time: {lower_first(sec)}.")
    cue = clean(day["cue"], plan)
    if cue:
        parts.append(f"For your health and spirit: {lower_first(cue)}")
        parts[-1] = parts[-1].rstrip(".") + "."
    parts.append("Calendar and email aren't connected to this briefing yet, so check them yourself. Keep it to one clear win today. You've got this.")
    return " ".join(parts)


def main():
    plan = json.load(open(sys.argv[1], encoding="utf-8"))
    if len(sys.argv) > 2:
        today = date.fromisoformat(sys.argv[2])
    else:
        now_local = datetime.now(TZ)
        # A run after 6 PM builds the next morning's briefing.
        today = (now_local + timedelta(days=1)).date() if now_local.hour >= 18 else now_local.date()
    progress_line = ""
    if os.path.exists("progress_summary.txt"):
        progress_line = open("progress_summary.txt", encoding="utf-8").read().strip()
    text = build(plan, today, progress_line)
    if build.items:
        with open("today_items.json", "w", encoding="utf-8") as f:
            json.dump(build.items, f, ensure_ascii=False)
    now = datetime.now(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.0Z")
    feed = [{
        "uid": f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, 'alexa-briefing-' + today.isoformat())}",
        "updateDate": now,
        "titleText": f"Morning briefing for {today.strftime('%B')} {today.day}",
        "mainText": text[:4500],
        "redirectionUrl": "https://github.com/ablante-fesseha/alexa-briefing",
    }]
    with open("briefing.json", "w", encoding="utf-8") as f:
        json.dump(feed, f, indent=2, ensure_ascii=False)
    print(text)
    print(f"\n({len(text.split())} words)")


if __name__ == "__main__":
    main()
