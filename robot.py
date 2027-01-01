import os, json, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta

API_KEY = os.environ.get("API_FOOTBALL_KEY", "")
BASE = "https://v3.football.api-sports.io"
KINSHASA = timezone(timedelta(hours=1))

MARKETS = ["1", "X", "2", "+1,5", "-1,5", "+2,5", "-2,5",
           "+3,5", "-3,5", "BTTS Non", "BTTS Oui"]


def api_get(path, params):
    url = BASE + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"x-apisports-key": API_KEY})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def load_data():
    try:
        with open("data.json", "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, list) else []
    except Exception:
        return []


def save_data(data):
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def result_for(market, score):
    if not score:
        return "wait"
    try:
        a, b = [int(x) for x in score.split("-")]
    except Exception:
        return "wait"
    total = a + b
    checks = {
        "1": a > b, "X": a == b, "2": b > a,
        "+1,5": total > 1, "-1,5": total < 2,
        "+2,5": total > 2, "-2,5": total < 3,
        "+3,5": total > 3, "-3,5": total < 4,
        "BTTS Oui": a > 0 and b > 0,
        "BTTS Non": not (a > 0 and b > 0),
    }
    return "win" if checks.get(market) else "lose"


def parse_odds(odds_response):
    wanted = {}
    try:
        bets = odds_response[0]["bookmakers"][0]["bets"]
    except Exception:
        return wanted
    for bet in bets:
        for v in bet.get("values", []):
            name = str(v.get("value", "")).strip()
            try:
                cote = float(v.get("odd"))
            except Exception:
                continue
            bid = bet.get("id")
            if bid == 1:
                if name == "Home": wanted["1"] = cote
                if name == "Draw": wanted["X"] = cote
                if name == "Away": wanted["2"] = cote
            if bid == 5:
                if name == "Over 1.5": wanted["+1,5"] = cote
                if name == "Under 1.5": wanted["-1,5"] = cote
                if name == "Over 2.5": wanted["+2,5"] = cote
                if name == "Under 2.5": wanted["-2,5"] = cote
                if name == "Over 3.5": wanted["+3,5"] = cote
                if name == "Under 3.5": wanted["-3,5"] = cote
            if bid == 8:
                if name == "Yes": wanted["BTTS Oui"] = cote
                if name == "No": wanted["BTTS Non"] = cote
    return wanted


def main():
    if not API_KEY:
        print("Pas de cle API_FOOTBALL_KEY dans les Secrets GitHub")
        return

    now = datetime.now(KINSHASA)
    today = now.strftime("%Y-%m-%d")
    print(f"Heure Kinshasa : {now}")

    data = load_data()
    by_id = {str(m.get("fixtureId")): m for m in data if m.get("fixtureId")}

    # 1) Matchs du jour
    fixtures = api_get("/fixtures", {
        "date": today,
        "timezone": "Africa/Kinshasa"
    }).get("response", [])
    print(f"{len(fixtures)} matchs aujourd'hui")

    for item in fixtures:
        fixture = item["fixture"]
        fid = str(fixture["id"])
        league = item["league"].get("name", "")
        home = item["teams"]["home"].get("name", "")
        away = item["teams"]["away"].get("name", "")
        match = f"{home} vs {away}"
        date = fixture["date"][:10]
        start_time = fixture["date"][11:16]

        status = fixture.get("status", {}).get("short", "")
        goals = item.get("goals", {})
        score = None
        if status in ("FT", "AET", "PEN"):
            hg, ag = goals.get("home"), goals.get("away")
            if hg is not None and ag is not None:
                score = f"{hg}-{ag}"
        ht = item.get("score", {}).get("halftime", {})
        ht_score = None
        if ht.get("home") is not None and ht.get("away") is not None:
            ht_score = f"{ht['home']}-{ht['away']}"

        if fid in by_id:
            m = by_id[fid]
            if score:
                m["score"] = score
            if ht_score:
                m["htScore"] = ht_score
            if m.get("odds"):
                for mk in MARKETS:
                    if mk in m["odds"]:
                        m["odds"][mk]["result"] = result_for(mk, m.get("score"))
            continue

        # nouveau match -> on prend les cotes
        odds_map = {}
        try:
            odds_resp = api_get("/odds", {"fixture": fid}).get("response", [])
            odds_map = parse_odds(odds_resp)
        except Exception as e:
            print("Odds error", fid, e)

        if not odds_map:
            continue

        odds = {}
        for mk in MARKETS:
            if mk in odds_map:
                odds[mk] = {
                    "cote": odds_map[mk],
                    "result": result_for(mk, score)
                }

        new_match = {
            "fixtureId": fid,
            "match": match,
            "league": league,
            "date": date,
            "startTime": start_time,
            "score": score,
            "htScore": ht_score,
            "odds": odds
        }
        data.append(new_match)
        by_id[fid] = new_match
        print("Ajouté :", match)

    # 2) Résultats des matchs déjà enregistrés mais pas finis
    for m in data:
        if m.get("score"):
            continue
        fid = m.get("fixtureId")
        if not fid:
            continue
        try:
            res = api_get("/fixtures", {"id": fid}).get("response", [])
            if not res:
                continue
            item = res[0]
            status = item["fixture"].get("status", {}).get("short", "")
            if status in ("FT", "AET", "PEN"):
                g = item.get("goals", {})
                if g.get("home") is not None and g.get("away") is not None:
                    m["score"] = f"{g['home']}-{g['away']}"
                ht = item.get("score", {}).get("halftime", {})
                if ht.get("home") is not None and ht.get("away") is not None:
                    m["htScore"] = f"{ht['home']}-{ht['away']}"
                for mk in MARKETS:
                    if mk in m.get("odds", {}):
                        m["odds"][mk]["result"] = result_for(mk, m["score"])
                print("Terminé :", m.get("match"), m["score"])
        except Exception as e:
            print("Result error", fid, e)

    save_data(data)
    print("Sauvegardé :", len(data), "matchs")


if __name__ == "__main__":
    main()
