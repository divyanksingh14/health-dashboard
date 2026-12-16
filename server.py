#!/usr/bin/env python3
"""Local health dashboard.  Run: python3 server.py   then open http://localhost:8765

Add a data source: drop a file in connectors/ containing
    register("mysource")(fn)      # fn(cfg, days) -> {"days": {"YYYY-MM-DD": {metric: value}}, "workouts": [...]}
then list "mysource" under "sources" in config.json.
Day metrics used: body_battery, stress, readiness, sleep_score, calories, protein, carbs, fat, water_ml, steps
Workout: {"date", "type": run|strength|other, "km", "mins", "name"}
"""
import json, os, glob, random, time, datetime as dt, urllib.request, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json"))) if os.path.exists(os.path.join(HERE, "config.json")) else {}
TODAY, DAYS, REG = dt.date.today(), 98, {}
iso = lambda d: d.isoformat()
clamp = lambda x, lo=0, hi=100: max(lo, min(hi, x))
monday = lambda d: d - dt.timedelta(days=d.weekday())

def register(name):
    def deco(fn): REG[name] = fn; return fn
    return deco

def avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None

# ---------- Training plan: 14-week marathon ----------
WEEK_KM = [30, 33, 36, 30, 40, 44, 48, 38, 52, 56, 46, 38, 28, 0]
LONG_KM = [14, 16, 18, 14, 21, 24, 26, 19, 29, 32, 26, 21, 16, 0]

def plan_start():
    if "plan_start" in CFG: return dt.date.fromisoformat(CFG["plan_start"])
    return monday(TODAY) - dt.timedelta(weeks=11)

def build_plan():
    start, goal = plan_start(), CFG.get("goal_time", "3:59:00")
    h, m, s = map(int, goal.split(":"))
    pace = (h * 3600 + m * 60 + s) / 42.195
    weeks = []
    for w, total in enumerate(WEEK_KM):
        ws, ss = start + dt.timedelta(weeks=w), []
        def add(i, kind, name, km=0, mins=0):
            ss.append({"date": iso(ws + dt.timedelta(days=i)), "kind": kind, "name": name, "km": round(km, 1), "mins": mins})
        if w == 13:
            add(0, "run", "Easy shakeout", 6); add(2, "run", "Easy with strides", 5)
            add(4, "rest", "Rest"); add(6, "run", "Marathon race day", 42.2)
        else:
            rest = (total - LONG_KM[w])
            add(0, "strength", "Pilates", 0, 45)
            add(1, "run", "Easy run", rest * .25); add(2, "run", "Tempo run", rest * .30)
            add(3, "run", "Easy run", rest * .25)
            add(4, "strength", "Light strength" if w >= 11 else "Weightlifting", 0, 40)
            add(5, "run", "Recovery run", rest * .20); add(6, "run", "Long run", LONG_KM[w])
        weeks.append({"week": w + 1, "start": iso(ws), "sessions": ss})
    return {"goal": goal, "pace": pace, "race_date": weeks[-1]["sessions"][-1]["date"], "weeks": weeks}

# ---------- Connectors ----------
@register("demo")
def demo(cfg, days):
    r, plan, tgt = random.Random(7), build_plan(), CFG.get("calorie_target", 2600)
    workouts = []
    for wk in plan["weeks"]:
        for s in wk["sessions"]:
            if dt.date.fromisoformat(s["date"]) >= TODAY or s["kind"] == "rest": continue
            if r.random() < (.92 if s["kind"] == "run" else .8):
                km = s["km"] * r.uniform(.94, 1.04)
                workouts.append({"date": s["date"], "type": s["kind"], "km": round(km, 1), "mins": s["mins"] or int(km * 6), "name": s["name"]})
    km = {}
    for w in workouts: km[w["date"]] = km.get(w["date"], 0) + w["km"]
    out = {}
    for i in range(days):
        d = TODAY - dt.timedelta(days=days - 1 - i)
        load = sum(km.get(iso(d - dt.timedelta(days=j)), 0) for j in range(1, 8))
        today_km = km.get(iso(d), 0)
        cals = tgt * .92 + today_km * 22 + r.gauss(0, 140)
        fat = cals * .27 / 9 + r.gauss(0, 4); pro = 118 + r.gauss(0, 12)
        out[iso(d)] = {"body_battery": round(clamp(92 - load / 2.3 + r.gauss(0, 4))),
                       "stress": round(clamp(24 + load / 3.2 + r.gauss(0, 4))),
                       "sleep_score": round(clamp(80 - load / 8 + r.gauss(0, 5))),
                       "calories": round(cals), "protein": round(pro), "fat": round(fat),
                       "carbs": round((cals - pro * 4 - fat * 9) / 4),
                       "water_ml": round(2100 + today_km * 55 + r.gauss(0, 250)),
                       "steps": round(6200 + today_km * 1300 + r.gauss(0, 900))}
    return {"days": out, "workouts": workouts}

@register("garmin")  # pip install garminconnect ; config: {"garmin": {"email": "", "password": ""}}
def garmin(cfg, days):
    from garminconnect import Garmin
    g = Garmin(cfg["email"], cfg["password"]); g.login()
    out = {}
    for i in range(min(days, 60)):
        d = iso(TODAY - dt.timedelta(days=i)); row = {}
        try:
            vals = [v[1] for v in g.get_body_battery(d, d)[0]["bodyBatteryValuesArray"] if v[1] is not None]
            if vals: row["body_battery"] = max(vals)
        except Exception: pass
        try: row["stress"] = g.get_stress_data(d)["avgStressLevel"]
        except Exception: pass
        try: row["readiness"] = g.get_training_readiness(d)[0]["score"]
        except Exception: pass
        try: row["sleep_score"] = g.get_sleep_data(d)["dailySleepDTO"]["sleepScores"]["overall"]["value"]
        except Exception: pass
        if row: out[d] = row
    return {"days": out}

@register("strava")  # config: {"strava": {"client_id", "client_secret", "refresh_token"}}
def strava(cfg, days):
    tok = json.load(urllib.request.urlopen(urllib.request.Request(
        "https://www.strava.com/oauth/token", urllib.parse.urlencode({
            "client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
            "refresh_token": cfg["refresh_token"], "grant_type": "refresh_token"}).encode())))["access_token"]
    after = int(time.time()) - days * 86400
    acts = json.load(urllib.request.urlopen(urllib.request.Request(
        f"https://www.strava.com/api/v3/athlete/activities?per_page=200&after={after}",
        headers={"Authorization": "Bearer " + tok})))
    kind = lambda t: "run" if "Run" in t else "strength" if t in ("WeightTraining", "Workout", "Pilates", "Yoga", "Crossfit") else "other"
    return {"workouts": [{"date": a["start_date_local"][:10], "type": kind(a["sport_type"]), "km": round(a["distance"] / 1000, 1),
                          "mins": round(a["moving_time"] / 60), "name": a["name"]} for a in acts]}

@register("apple_health")  # config: {"apple_health": {"export_path": "/path/to/export.xml"}}
def apple_health(cfg, days):
    import xml.etree.ElementTree as ET
    keys = {"HKQuantityTypeIdentifierDietaryEnergyConsumed": "calories", "HKQuantityTypeIdentifierStepCount": "steps",
            "HKQuantityTypeIdentifierDietaryProtein": "protein", "HKQuantityTypeIdentifierDietaryCarbohydrates": "carbs",
            "HKQuantityTypeIdentifierDietaryFatTotal": "fat", "HKQuantityTypeIdentifierDietaryWater": "water_ml"}
    cutoff, out = iso(TODAY - dt.timedelta(days=days)), {}
    for _, el in ET.iterparse(cfg["export_path"]):
        if el.tag == "Record" and el.get("type") in keys and el.get("startDate")[:10] >= cutoff:
            v = float(el.get("value")); k = keys[el.get("type")]
            if k == "water_ml" and el.get("unit") == "L": v *= 1000
            row = out.setdefault(el.get("startDate")[:10], {}); row[k] = round(row.get(k, 0) + v)
        el.clear()
    return {"days": out}

for f in glob.glob(os.path.join(HERE, "connectors", "*.py")):
    exec(open(f).read(), {"register": register, "CFG": CFG, "TODAY": TODAY})

# ---------- Merge, plan completion, insights ----------
def completion(plan, workouts):
    by = {}
    for w in workouts: by.setdefault(w["date"], []).append(w)
    for wk in plan["weeks"]:
        for s in wk["sessions"]:
            ws = by.get(s["date"], [])
            s["done"] = (any(x["type"] == "run" and x["km"] >= .7 * s["km"] for x in ws) if s["kind"] == "run"
                         else any(x["type"] == "strength" for x in ws) if s["kind"] == "strength" else None)
            s["actual_km"] = round(sum(x["km"] for x in ws if x["type"] == "run"), 1)

def rules(rows, plan):
    last, a, b = rows[-1], rows[-7:], rows[-14:-7]
    m = lambda rs, k: avg([r.get(k) for r in rs])
    idx = (TODAY - plan_start()).days // 7
    peak, out = m(rows[-42:-14], "readiness"), []
    r = last.get("readiness")
    if r is None: head = "No readiness data yet. Connect a source in config.json."
    elif idx >= 11 and peak and r > peak: head = f"Your taper worked. Readiness hit {r}%."
    elif peak and r >= peak: head = f"Readiness is {r}%, above your recent average."
    else: head = f"Readiness is {r}%."
    for k, label in (("readiness", "Readiness"), ("body_battery", "Body Battery"), ("stress", "Stress")):
        x, y = m(a, k), m(b, k)
        if x is None or y is None: continue
        d = x - y
        out.append(f"{label} is steady at {x:.0f}." if abs(d) < 1.5 else f"{label} {'rose' if d > 0 else 'fell'} {abs(d):.0f} points to {x:.0f} versus the previous week.")
    past = [s for wk in plan["weeks"] for s in wk["sessions"] if s["kind"] != "rest" and iso(TODAY - dt.timedelta(days=7)) <= s["date"] < iso(TODAY)]
    if past: out.append(f"Completed {sum(1 for s in past if s['done'])} of {len(past)} planned sessions in the last 7 days.")
    c, p, w = m(a, "calories"), m(a, "protein"), m(a, "water_ml")
    if c: out.append(f"Calories average {c:.0f} against a {CFG.get('calorie_target', 2600)} target; protein {p:.0f} g; water {w / 1000:.1f} L per day.")
    return {"headline": head, "bullets": out}

CACHE = {"t": 0}
def load(force=False):
    if not force and time.time() - CACHE["t"] < 900: return CACHE["data"]
    days, workouts, status = {}, [], {}
    for name in CFG.get("sources", ["demo"]):
        try:
            res = REG[name](CFG.get(name, {}), DAYS)
            for d, v in res.get("days", {}).items(): days.setdefault(d, {}).update(v)
            workouts += res.get("workouts", []); status[name] = "ok"
        except Exception as e: status[name] = f"error: {e}"
    rows = []
    for i in range(DAYS):
        d = iso(TODAY - dt.timedelta(days=DAYS - 1 - i)); row = {"date": d, **days.get(d, {})}
        if "readiness" not in row and "body_battery" in row and "stress" in row:
            row["readiness"] = round(.6 * row["body_battery"] + .4 * (100 - row["stress"]))
        rows.append(row)
    plan = build_plan(); completion(plan, workouts)
    CACHE.update(t=time.time(), data={"today": iso(TODAY), "days": rows, "plan": plan, "workouts": workouts, "sources": status,
        "targets": {"calories": CFG.get("calorie_target", 2600), "water_ml": CFG.get("water_target_ml", 3000)},
        "insights": rules(rows, plan)})
    return CACHE["data"]

def ai_insights(data):
    key = os.environ.get("ANTHROPIC_API_KEY") or CFG.get("anthropic_api_key")
    if not key: return None
    brief = {"last_14_days": data["days"][-14:], "plan_goal": data["plan"]["goal"], "race_date": data["plan"]["race_date"],
             "recent_sessions": [s for wk in data["plan"]["weeks"] for s in wk["sessions"] if s["kind"] != "rest" and iso(TODAY - dt.timedelta(days=14)) <= s["date"] < iso(TODAY)],
             "targets": data["targets"]}
    body = {"model": CFG.get("model", "claude-sonnet-5-5"), "max_tokens": 500, "messages": [{"role": "user", "content":
        "You are a concise running coach and health-data analyst. From this JSON, write 3 short insight bullets (plain text, start each with '- ') "
        "on trends in readiness, recovery, training and fueling. Be specific with numbers. No medical diagnosis.\n" + json.dumps(brief)}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", json.dumps(body).encode(),
        {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=40))["content"][0]["text"]

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, body, ctype="application/json"):
        self.send_response(200); self.send_header("Content-Type", ctype); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        if p == "/": self.send(open(os.path.join(HERE, "index.html"), "rb").read(), "text/html; charset=utf-8")
        elif p == "/api/data": self.send(json.dumps(load()).encode())
        elif p == "/api/refresh": self.send(json.dumps(load(True)).encode())
        elif p == "/api/insights":
            try: txt = ai_insights(load())
            except Exception as e: txt = None
            self.send(json.dumps({"ai": txt}).encode())
        else: self.send_error(404)

if __name__ == "__main__":
    print("Dashboard running at http://localhost:8765"); ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
