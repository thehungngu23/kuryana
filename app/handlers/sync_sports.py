import os
import primp
from datetime import datetime, timezone
from fastapi import APIRouter, Response
from typing import Any
from supabase import create_client

router = APIRouter(prefix="/api/cron", tags=["cron"])

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")

supabase = None
if SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY:
    supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)

SPORTS_CONFIG = {
    "football": {"name": "Football", "url": "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard"},
    "basketball": {"name": "Basketball", "url": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"},
    "tennis": {"name": "Tennis", "url": "https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard"},
    "mma": {"name": "UFC/MMA", "url": "https://site.api.espn.com/apis/site/v2/sports/mma/ufc/scoreboard"},
    "f1": {"name": "F1", "url": "https://site.api.espn.com/apis/site/v2/sports/racing/f1/scoreboard"},
    "esports": {"name": "Esports", "url": "https://site.api.espn.com/apis/site/v2/sports/esports/scoreboard"}
}

def fetch_events_primp(sport_key: str):
    cfg = SPORTS_CONFIG.get(sport_key)
    if not cfg:
        return []
    
    client = primp.Client(impersonate="chrome_120", timeout=10.0)
    try:
        resp = client.get(cfg["url"])
        if resp.status_code != 200:
            return []
        data = resp.json()
        events = data.get("events", [])
        matches = []
        for ev in events:
            ev_id = ev.get("id")
            date = ev.get("date", datetime.now(timezone.utc).isoformat())
            status = ev.get("status", {}).get("type", {}).get("name", "STATUS_SCHEDULED")
            competitions = ev.get("competitions", [{}])
            comp = competitions[0] if competitions else {}
            competitors = comp.get("competitors", [])
            
            home_team, away_team = "Home", "Away"
            home_score, away_score = "0", "0"
            for c in competitors:
                team_name = c.get("team", {}).get("displayName", "")
                score = c.get("score", "0")
                if c.get("homeAway") == "home":
                    home_team = team_name
                    home_score = score
                else:
                    away_team = team_name
                    away_score = score

            matches.append({
                "match_id": int(ev_id) if str(ev_id).isdigit() else abs(hash(ev_id)) % 1000000000,
                "league_name": f"{cfg['name']} - Sync",
                "home_team": home_team,
                "away_team": away_team,
                "match_time": date,
                "status": status,
                "score": f"{home_score} - {away_score}",
                "lineups": {"competitors": competitors},
                "odds": comp.get("odds", {}),
                "updated_at": datetime.now(timezone.utc).isoformat()
            })
        return matches
    except Exception as e:
        print(f"Error fetching {sport_key}: {e}")
        return []

@router.get("/sync-sports")
async def sync_sports(response: Response) -> dict[str, Any]:
    results = {}
    total_synced = 0
    all_rows = []

    for sport_key in SPORTS_CONFIG.keys():
        matches = fetch_events_primp(sport_key)
        if matches:
            all_rows.extend(matches)
            results[sport_key] = {"status": "success", "count": len(matches)}
            total_synced += len(matches)
        else:
            results[sport_key] = {"status": "success", "count": 0}

    if supabase and all_rows:
        try:
            supabase.table("football_matches").upsert(all_rows).execute()
            try:
                supabase.table("mw_matches").upsert(all_rows).execute()
            except Exception:
                pass
        except Exception as db_err:
            return {
                "status": "partial_success",
                "synced_count": total_synced,
                "database_error": str(db_err),
                "details": results
            }

    return {
        "status": "success",
        "total_synced": total_synced,
        "details": results,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
