#!/usr/bin/env python3
"""
SIDEQUEST — Daily Weather & Location Sidequest Web App
Full-stack Flask + SQLite server supporting both Phone & PC over LAN or web hosting.

Features:
- Real live weather + city lookup via Open-Meteo (free, no API key)
- Daily weather-matched sidequests across $0, $10, $25, and $50 budget tiers
- Shared Squad Codes so friends get the same daily quests and compete on a live leaderboard
- Verified photo proof uploads required to earn points (validated with Pillow, deduplicated per day)
- Live Squad Chat with automatic quest completion announcements
"""

from __future__ import annotations

import datetime
import hashlib
import io
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import time
from typing import Dict, List, Optional, Tuple

from flask import Flask, jsonify, render_template, request, send_from_directory
from PIL import Image
import requests


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "sidequest.db"
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__, template_folder=str(BASE_DIR / "templates"))
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024  # 12 MB max upload


# ---------------------------------------------------------------------------
# Curated Real-World Sidequest Library (Weather x Budget Tier: $0, $10, $25, $50)
# ---------------------------------------------------------------------------
QUEST_BANK: Dict[str, Dict[int, List[Tuple[str, str, str]]]] = {
    "sunny": {
        0: [
            ("Golden Hour Architecture", "Walk to a street you have never explored in {city} and photograph the coolest building or doorway in direct sunlight.", "0"),
            ("Park Bench Reset", "Find a sunny public park, sit for 15 minutes phone-down, and snap a photo of the view from your bench.", "0"),
            ("High Ground Viewpoint", "Reach the highest free vantage point nearby (hill, bridge, or rooftop deck) and take a wide skyline shot.", "0"),
            ("Trailhead Detour", "Walk at least 1 mile on a local walking path or nature trail and photograph something unexpected along the way.", "0"),
        ],
        10: [
            ("Iced Drink Tour", "Walk into an independent local cafe (no big chains), order an iced drink under $10, and shoot a photo outside in the sun.", "10"),
            ("Street Snack Hunt", "Find a local bakery, taco stand, or food cart under $10 and photograph your snack on location.", "10"),
            ("Thrift Treasure Challenge", "Walk into a thrift store with $10 max, find the weirdest or coolest item, and snap a photo of your haul outdoors.", "10"),
            ("Market Fresh Pick", "Buy one fresh seasonal fruit, flower, or treat from a local market or corner grocer and photograph it in the sun.", "10"),
        ],
        25: [
            ("Picnic Upgrade", "Pick up picnic food for under $25 and set up an actual outdoor lunch on grass or a park table. Photo proof of the full spread.", "25"),
            ("Outdoor Sketch or Print", "Grab a cheap notebook, film pack, or sketch kit under $25 and spend 30 minutes outdoors creating something.", "25"),
            ("Local Diner Booth", "Visit a classic local diner or burger joint you have never tried (budget $25) and snap a photo of the meal & storefront.", "25"),
            ("Outdoor Activity Drop-In", "Rent a bike/scooter, hit mini-golf, or visit a botanical garden (under $25) and capture proof on site.", "25"),
        ],
        50: [
            ("Micro Day-Trip", "Head to a neighboring town or waterfront within 30 minutes, explore a local spot, and enjoy a meal or activity under $50.", "50"),
            ("Full Patio Feast", "Treat yourself (or split with a friend) to a sunny outdoor patio meal at a top-rated local spot up to $50.", "50"),
            ("Gear & Go Adventure", "Spend up to $50 on an outdoor experience (kayak rental, driving range, museum + lunch, or batting cages) and capture proof.", "50"),
            ("Record / Book Haul", "Visit an independent record shop or bookstore with a $50 cap, pick 1–2 gems, and photograph them in a sunny park.", "50"),
        ],
    },
    "cloudy": {
        0: [
            ("Urban Monochrome Hunt", "Take a crisp photo of an interesting shadow, brick wall, or street sign in {city} under today's overcast light.", "0"),
            ("Library Deep Dive", "Walk into your local public library, pick a random book from an aisle you never visit, and photograph the cover.", "0"),
            ("Bridge & Streetlight Walk", "Walk 20 minutes across a neighborhood you rarely visit and snap a photo of the coolest storefront or mural.", "0"),
            ("Free Gallery Check", "Visit a free local art gallery, historic building, or campus courtyard and photograph your favorite detail.", "0"),
        ],
        10: [
            ("Warm Pastry Stop", "Find a local bakery or coffee shop, grab a warm pastry or hot drink under $10, and snap a photo at the window seat.", "10"),
            ("Used Bookstore Gem", "Browse a used bookstore or thrift shelf, pick a book under $10 purely by its cover, and photograph it.", "10"),
            ("Corner Market Taste Test", "Visit an international market or bodega and try two snacks you have never tasted before (under $10 total).", "10"),
            ("Arcade / Pinball Run", "Find a local pinball machine, claw machine, or retro arcade cabinet and play with a $10 limit. Photo of your score!", "10"),
        ],
        25: [
            ("Noodle / Ramen Quest", "Cloudy weather calls for hot broth: visit a local ramen, pho, or soup spot (under $25) and photograph the bowl.", "25"),
            ("Museum / Exhibit Visit", "Grab a ticket to a local museum, aquarium, or historic exhibit (under $25) and photograph your favorite piece.", "25"),
            ("Board Game / Cafe Session", "Go to a cozy cafe or game lounge, grab food + coffee under $25, and spend an hour off social media.", "25"),
            ("DIY Cook-Off Ingredients", "Spend up to $25 at a local grocer on ingredients for a brand-new recipe you have never cooked, then photograph the plated dish.", "25"),
        ],
        50: [
            ("Bowling / Pool Challenge", "Hit a local bowling alley, pool hall, or indoor climbing gym (budget up to $50) and capture proof of your game.", "50"),
            ("Chef's Choice Dinner", "Go to a neighborhood restaurant you have never tried, ask the server for their #1 dish (under $50), and snap proof.", "50"),
            ("Matinee + Dinner Solo Date", "Catch an afternoon movie at a local theater plus a meal afterward (under $50 total) and photograph your ticket + plate.", "50"),
            ("Local Artisan Upgrade", "Buy one quality handmade item from a local craft shop, plant store, or specialty market (up to $50) and snap it at home.", "50"),
        ],
    },
    "rainy": {
        0: [
            ("Rain-Streaked Window Shot", "Find a great view of the rain in {city} from a covered porch, awning, or window and capture the reflections.", "0"),
            ("20-Minute Desk Reset", "Clear, organize, and upgrade your workspace or room while it rains outside — upload a clean 'after' photo.", "0"),
            ("Indoor Sketch or Build", "Build a paper craft, origami, or hand-drawn sketch using only things you already own. Photo proof required.", "0"),
            ("Pantry Chef Challenge", "Cook a creative snack or meal using ONLY ingredients already in your kitchen. Snap a photo of the finished plate.", "0"),
        ],
        10: [
            ("Rainy Day Hot Cocoa / Tea", "Duck into a cozy local cafe out of the rain for a hot drink under $10 and photograph your mug by the rainy glass.", "10"),
            ("Thrift Puzzle or Game", "Pick up a puzzle, deck of cards, or book under $10 to beat the rain and snap a photo of your setup.", "10"),
            ("Soup & Bread Run", "Grab a hot cup of soup or fresh loaf of bread under $10 from a local spot and snap proof at home.", "10"),
            ("Hardware Store Mini-Fix", "Buy one small part under $10 to finally fix something annoying around your house or desk. Upload the fixed result.", "10"),
        ],
        25: [
            ("Cozy Bookstore + Coffee", "Escape the rain at an indie bookstore & cafe — grab one book + one hot drink (under $25 total) and snap a photo.", "25"),
            ("Indoor Cinema Run", "Catch a rainy-day movie screening with popcorn (under $25) and upload a photo of your ticket stub & snacks.", "25"),
            ("Rainy Comfort Feast", "Pick up or cook a proper rainy-day comfort meal (curry, grilled cheese & tomato soup, or dumplings) under $25.", "25"),
            ("Houseplant Rescue", "Visit a local nursery or plant shop and bring home a new desk plant + pot under $25. Snap it in its new spot.", "25"),
        ],
        50: [
            ("Indoor Activity Pass", "Go indoor rock climbing, go-karting, or visit a science/art museum (under $50) to beat the storm. Photo proof!", "50"),
            ("Rainy Steak / Pasta Night", "Treat yourself to a warm, hearty sit-down meal at a cozy local restaurant (up to $50) and photograph the spread.", "50"),
            ("Hobby Kit Starter", "Pick up a hands-on indoor hobby kit up to $50 (LEGO set, model kit, espresso gear, or art supplies) and show progress.", "50"),
            ("Arcade / Billiards Hangout", "Head to an indoor arcade, bowling alley, or billiards hall with a $50 cap and upload proof of your highest score.", "50"),
        ],
    },
    "snowy": {
        0: [
            ("Snow / Frost Sculptor", "Step out into the cold in {city} and build a mini snowman or frost scene — upload a photo before it melts!", "0"),
            ("Fresh Air Brisk Walk", "Bundle up for a brisk 15-minute walk in the cold air and photograph the crispest winter scene you find.", "0"),
            ("Zero-Dollar Indoor Workout", "Complete a 25-minute bodyweight workout indoors to warm up and snap a post-workout proof pic (timer/mat).", "0"),
            ("Winter Window Mug", "Brew tea or coffee at home, hold it up against a frosty or winter window, and capture the cleanest photo.", "0"),
        ],
        10: [
            ("Steaming Cup Quest", "Brave the cold to grab a steaming local latte, chai, or hot cocoa under $10 — photo outside in the chilly air!", "10"),
            ("Warm Bakery Bagel / Bun", "Pick up fresh warm baked goods under $10 from a local bakery and snap a photo before taking the first bite.", "10"),
            ("Cozy Beanie / Mug Find", "Grab a warm beanie, gloves, or cozy mug under $10 from a local shop and photograph your winter pickup.", "10"),
            ("Hot Broth Cup", "Find a local spot serving hot soup or broth under $10 and photograph your winter warm-up.", "10"),
        ],
        25: [
            ("Winter Ramen / Chili Bowl", "Warm up with a rich bowl of ramen, chili, or hot pot under $25 at a local eatery and snap proof.", "25"),
            ("Ice Skating / Winter Outing", "Grab a local ice-skating pass or winter gear under $25 and capture a photo on site.", "25"),
            ("Fireplace / Cozy Lounge", "Find a cafe or lodge with warm lighting, order food + hot drink under $25, and capture the cozy vibe.", "25"),
            ("Homemade Stew Night", "Buy fresh ingredients (under $25) to simmer a big warm winter pot of stew or pasta — photo of the finished bowl.", "25"),
        ],
        50: [
            ("Sauna / Indoor Pool Pass", "Book a local sauna, cold-plunge, or indoor pool pass (up to $50) to beat the freeze and snap proof at the entrance.", "50"),
            ("Winter Feast Out", "Go all-in on a hearty hot-pot, BBQ, or fondue dinner (up to $50) and capture the steamy table spread.", "50"),
            ("Cold-Weather Gear Upgrade", "Pick up a quality winter essential under $50 (insulated thermos, wool sweater, or lantern) and test it outside.", "50"),
            ("Indoor Adventure Day", "Spend up to $50 at an indoor climbing gym, museum, or bowling alley while it's freezing outside. Photo proof!", "50"),
        ],
    },
}

TIER_POINTS = {0: 100, 10: 150, 25: 225, 50: 350}


# ---------------------------------------------------------------------------
# Database Setup (SQLite)
# ---------------------------------------------------------------------------
def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS squads (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS members (
                squad_code TEXT NOT NULL,
                username TEXT NOT NULL,
                username_lower TEXT NOT NULL,
                joined_at REAL NOT NULL,
                PRIMARY KEY (squad_code, username_lower)
            );

            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                squad_code TEXT NOT NULL,
                username TEXT NOT NULL,
                username_lower TEXT NOT NULL,
                quest_id TEXT NOT NULL,
                quest_date TEXT NOT NULL,
                quest_title TEXT NOT NULL,
                budget_tier INTEGER NOT NULL,
                points INTEGER NOT NULL,
                caption TEXT NOT NULL DEFAULT '',
                photo_filename TEXT NOT NULL,
                created_at REAL NOT NULL,
                UNIQUE (squad_code, username_lower, quest_id, quest_date)
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                squad_code TEXT NOT NULL,
                username TEXT NOT NULL,
                message TEXT NOT NULL,
                is_system INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            );
            """
        )


# ---------------------------------------------------------------------------
# Weather & Location Helpers (Open-Meteo — 100% Free, No API Key)
# ---------------------------------------------------------------------------
WMO_LABELS = {
    0: ("Clear Sky", "sunny"),
    1: ("Mainly Clear", "sunny"),
    2: ("Partly Cloudy", "cloudy"),
    3: ("Overcast", "cloudy"),
    45: ("Foggy", "cloudy"),
    48: ("Freezing Fog", "snowy"),
    51: ("Light Drizzle", "rainy"),
    53: ("Drizzle", "rainy"),
    55: ("Heavy Drizzle", "rainy"),
    61: ("Light Rain", "rainy"),
    63: ("Rain", "rainy"),
    65: ("Heavy Rain", "rainy"),
    66: ("Freezing Rain", "snowy"),
    67: ("Freezing Rain", "snowy"),
    71: ("Light Snow", "snowy"),
    73: ("Snow", "snowy"),
    75: ("Heavy Snow", "snowy"),
    77: ("Snow Grains", "snowy"),
    80: ("Rain Showers", "rainy"),
    81: ("Rain Showers", "rainy"),
    82: ("Heavy Showers", "rainy"),
    85: ("Snow Showers", "snowy"),
    86: ("Heavy Snow Showers", "snowy"),
    95: ("Thunderstorm", "rainy"),
    96: ("Thunderstorm & Hail", "rainy"),
    99: ("Severe Storm", "rainy"),
}


def fetch_weather_by_coords(lat: float, lon: float, city_hint: str = "") -> dict:
    label = "Partly Cloudy"
    bucket = "cloudy"
    temp_f = 62
    wind_mph = 5
    city = city_hint.strip()

    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": round(lat, 4),
                "longitude": round(lon, 4),
                "current": "temperature_2m,weather_code,wind_speed_10m",
                "temperature_unit": "fahrenheit",
                "wind_speed_unit": "mph",
            },
            timeout=6,
        )
        if r.status_code == 200:
            cur = r.json().get("current", {})
            temp_f = int(round(float(cur.get("temperature_2m", 62))))
            wind_mph = int(round(float(cur.get("wind_speed_10m", 5))))
            wmo = int(cur.get("weather_code", 2))
            label, bucket = WMO_LABELS.get(wmo, ("Cloudy", "cloudy"))
            if temp_f <= 36 and bucket != "rainy":
                bucket = "snowy"
    except Exception:
        pass

    if not city:
        try:
            rg = requests.get(
                "https://api.bigdatacloud.net/data/reverse-geocode-client",
                params={"latitude": lat, "longitude": lon, "localityLanguage": "en"},
                timeout=4,
            )
            if rg.status_code == 200:
                d = rg.json()
                city = d.get("city") or d.get("locality") or d.get("principalSubdivision") or "Your Area"
        except Exception:
            city = "Your Area"

    return {
        "city": city or "Your Area",
        "lat": round(lat, 4),
        "lon": round(lon, 4),
        "temp_f": temp_f,
        "wind_mph": wind_mph,
        "condition": label,
        "bucket": bucket,
    }


def geocode_city(query: str) -> Optional[Tuple[float, float, str]]:
    try:
        r = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": query.strip(), "count": 1, "language": "en", "format": "json"},
            timeout=6,
        )
        if r.status_code == 200:
            res = r.json().get("results") or []
            if res:
                top = res[0]
                name = top.get("name", query.strip())
                admin = top.get("admin1", "")
                display = f"{name}, {admin}" if admin else name
                return float(top["latitude"]), float(top["longitude"]), display
    except Exception:
        pass
    return None


def ip_fallback_location() -> Tuple[float, float, str]:
    try:
        r = requests.get("https://ipwho.is/", timeout=4)
        if r.status_code == 200:
            d = r.json()
            if d.get("success") and d.get("latitude") is not None:
                city = d.get("city") or d.get("region") or "Your Area"
                return float(d["latitude"]), float(d["longitude"]), city
    except Exception:
        pass
    return 40.7128, -74.0060, "New York"


def build_daily_quests(squad_code: str, weather_bucket: str, city: str) -> List[dict]:
    """Deterministic daily sidequests for $0, $10, $25, and $50 tiers (same for whole squad!)."""
    today = datetime.date.today().isoformat()
    bucket = weather_bucket if weather_bucket in QUEST_BANK else "cloudy"
    quests: List[dict] = []

    for tier in (0, 10, 25, 50):
        pool = QUEST_BANK[bucket][tier]
        seed_bytes = hashlib.sha256(f"{today}:{squad_code}:{bucket}:{tier}".encode()).digest()
        pick_idx = int.from_bytes(seed_bytes[:4], "big") % len(pool)
        title, desc, _price_tag = pool[pick_idx]
        quests.append(
            {
                "id": f"{today}_{bucket}_{tier}_{pick_idx}",
                "date": today,
                "tier": tier,
                "price_label": "$0 FREE" if tier == 0 else f"UP TO ${tier}",
                "points": TIER_POINTS[tier],
                "weather_bucket": bucket.upper(),
                "title": title,
                "description": desc.format(city=city),
            }
        )
    return quests


def clean_code(raw: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (raw or "").upper())[:12]


def clean_username(raw: str) -> str:
    name = re.sub(r"\s+", " ", (raw or "").strip())
    return name[:24]


def generate_squad_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(6))


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/uploads/<path:filename>")
def serve_upload(filename: str):
    return send_from_directory(UPLOAD_DIR, filename)


@app.route("/api/weather", methods=["GET"])
def api_weather():
    lat_s = request.args.get("lat")
    lon_s = request.args.get("lon")
    city_q = (request.args.get("city") or "").strip()

    if city_q:
        geo = geocode_city(city_q)
        if not geo:
            return jsonify({"ok": False, "error": f"Could not find location '{city_q}'."}), 404
        lat, lon, city_name = geo
        return jsonify({"ok": True, "weather": fetch_weather_by_coords(lat, lon, city_name)})

    if lat_s and lon_s:
        try:
            return jsonify({"ok": True, "weather": fetch_weather_by_coords(float(lat_s), float(lon_s))})
        except ValueError:
            pass

    lat, lon, city_name = ip_fallback_location()
    return jsonify({"ok": True, "weather": fetch_weather_by_coords(lat, lon, city_name)})


@app.route("/api/squad/create", methods=["POST"])
def api_squad_create():
    data = request.get_json(silent=True) or {}
    username = clean_username(data.get("username", ""))
    squad_name = clean_username(data.get("squad_name", "")) or "SIDEQUEST SQUAD"
    if len(username) < 2:
        return jsonify({"ok": False, "error": "Enter a display name (at least 2 characters)."}), 400

    now = time.time()
    with get_db() as conn:
        code = generate_squad_code()
        while conn.execute("SELECT 1 FROM squads WHERE code = ?", (code,)).fetchone():
            code = generate_squad_code()
        conn.execute("INSERT INTO squads (code, name, created_at) VALUES (?, ?, ?)", (code, squad_name, now))
        conn.execute(
            "INSERT OR IGNORE INTO members (squad_code, username, username_lower, joined_at) VALUES (?, ?, ?, ?)",
            (code, username, username.lower(), now),
        )
        conn.execute(
            "INSERT INTO chat_messages (squad_code, username, message, is_system, created_at) VALUES (?, ?, ?, 1, ?)",
            (code, "SYSTEM", f"{username} created squad {code}. Share this code with friends!", now),
        )
    return jsonify({"ok": True, "code": code, "squad_name": squad_name, "username": username})


@app.route("/api/squad/join", methods=["POST"])
def api_squad_join():
    data = request.get_json(silent=True) or {}
    username = clean_username(data.get("username", ""))
    code = clean_code(data.get("code", ""))
    if len(username) < 2:
        return jsonify({"ok": False, "error": "Enter a display name (at least 2 characters)."}), 400
    if len(code) < 4:
        return jsonify({"ok": False, "error": "Enter a valid Squad Code."}), 400

    now = time.time()
    with get_db() as conn:
        sq = conn.execute("SELECT code, name FROM squads WHERE code = ?", (code,)).fetchone()
        if not sq:
            return jsonify({"ok": False, "error": f"Squad code '{code}' not found."}), 404
        existing = conn.execute(
            "SELECT 1 FROM members WHERE squad_code = ? AND username_lower = ?",
            (code, username.lower()),
        ).fetchone()
        if not existing:
            conn.execute(
                "INSERT INTO members (squad_code, username, username_lower, joined_at) VALUES (?, ?, ?, ?)",
                (code, username, username.lower(), now),
            )
            conn.execute(
                "INSERT INTO chat_messages (squad_code, username, message, is_system, created_at) VALUES (?, ?, ?, 1, ?)",
                (code, "SYSTEM", f"{username} joined the squad.", now),
            )
        return jsonify({"ok": True, "code": sq["code"], "squad_name": sq["name"], "username": username})


@app.route("/api/squad/<code>/state", methods=["GET"])
def api_squad_state(code: str):
    code = clean_code(code)
    username = clean_username(request.args.get("username", ""))
    bucket = (request.args.get("bucket") or "cloudy").lower()
    city = (request.args.get("city") or "Your Area").strip()[:48]
    today = datetime.date.today().isoformat()

    with get_db() as conn:
        sq = conn.execute("SELECT code, name FROM squads WHERE code = ?", (code,)).fetchone()
        if not sq:
            return jsonify({"ok": False, "error": "Squad not found."}), 404

        quests = build_daily_quests(code, bucket, city)

        done_rows = conn.execute(
            "SELECT quest_id FROM submissions WHERE squad_code = ? AND username_lower = ? AND quest_date = ?",
            (code, username.lower(), today),
        ).fetchall()
        done_ids = {r["quest_id"] for r in done_rows}
        for q in quests:
            q["completed"] = q["id"] in done_ids

        lb_rows = conn.execute(
            """
            SELECT m.username,
                   COALESCE(SUM(s.points), 0) AS total_points,
                   COUNT(s.id) AS quests_done
            FROM members m
            LEFT JOIN submissions s
              ON s.squad_code = m.squad_code AND s.username_lower = m.username_lower
            WHERE m.squad_code = ?
            GROUP BY m.username_lower
            ORDER BY total_points DESC, quests_done DESC, m.joined_at ASC
            """,
            (code,),
        ).fetchall()
        leaderboard = [
            {
                "rank": idx + 1,
                "username": r["username"],
                "points": int(r["total_points"]),
                "quests_done": int(r["quests_done"]),
            }
            for idx, r in enumerate(lb_rows)
        ]

        feed_rows = conn.execute(
            """
            SELECT id, username, quest_title, budget_tier, points, caption, photo_filename, created_at
            FROM submissions
            WHERE squad_code = ?
            ORDER BY id DESC
            LIMIT 30
            """,
            (code,),
        ).fetchall()
        feed = [
            {
                "id": r["id"],
                "username": r["username"],
                "quest_title": r["quest_title"],
                "budget_tier": int(r["budget_tier"]),
                "points": int(r["points"]),
                "caption": r["caption"],
                "photo_url": f"/uploads/{r['photo_filename']}",
                "created_at": r["created_at"],
            }
            for r in feed_rows
        ]

    return jsonify(
        {
            "ok": True,
            "squad": {"code": sq["code"], "name": sq["name"]},
            "date": today,
            "quests": quests,
            "leaderboard": leaderboard,
            "feed": feed,
        }
    )


@app.route("/api/squad/<code>/submit", methods=["POST"])
def api_submit_proof(code: str):
    code = clean_code(code)
    username = clean_username(request.form.get("username", ""))
    quest_id = (request.form.get("quest_id") or "").strip()
    quest_title = (request.form.get("quest_title") or "").strip()[:100]
    caption = (request.form.get("caption") or "").strip()[:200]

    try:
        budget_tier = int(request.form.get("budget_tier", "0"))
    except ValueError:
        budget_tier = 0
    if budget_tier not in TIER_POINTS:
        return jsonify({"ok": False, "error": "Invalid budget tier."}), 400
    points = TIER_POINTS[budget_tier]

    if len(username) < 2 or not quest_id or not quest_title:
        return jsonify({"ok": False, "error": "Missing submission details."}), 400

    photo = request.files.get("photo")
    if photo is None or not photo.filename:
        return jsonify({"ok": False, "error": "A photo proof upload is required to claim points."}), 400

    raw_bytes = photo.read()
    if not raw_bytes:
        return jsonify({"ok": False, "error": "Uploaded image is empty."}), 400

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    try:
        im = Image.open(io.BytesIO(raw_bytes))
        im.verify()
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        im.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        fname = f"{code}_{int(time.time())}_{secrets.token_hex(4)}.jpg"
        im.save(UPLOAD_DIR / fname, format="JPEG", quality=84, optimize=True)
    except Exception:
        return jsonify({"ok": False, "error": "File must be a valid JPG, PNG, or WEBP photo."}), 400

    today = datetime.date.today().isoformat()
    now = time.time()

    with get_db() as conn:
        sq = conn.execute("SELECT 1 FROM squads WHERE code = ?", (code,)).fetchone()
        if not sq:
            (UPLOAD_DIR / fname).unlink(missing_ok=True)
            return jsonify({"ok": False, "error": "Squad not found."}), 404

        conn.execute(
            "INSERT OR IGNORE INTO members (squad_code, username, username_lower, joined_at) VALUES (?, ?, ?, ?)",
            (code, username, username.lower(), now),
        )
        try:
            conn.execute(
                """
                INSERT INTO submissions
                    (squad_code, username, username_lower, quest_id, quest_date, quest_title, budget_tier, points, caption, photo_filename, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    code,
                    username,
                    username.lower(),
                    quest_id,
                    today,
                    quest_title,
                    budget_tier,
                    points,
                    caption,
                    fname,
                    now,
                ),
            )
        except sqlite3.IntegrityError:
            (UPLOAD_DIR / fname).unlink(missing_ok=True)
            return jsonify({"ok": False, "error": "You already submitted photo proof for this quest today!"}), 409

        price_str = "$0" if budget_tier == 0 else f"${budget_tier}"
        conn.execute(
            "INSERT INTO chat_messages (squad_code, username, message, is_system, created_at) VALUES (?, ?, ?, 1, ?)",
            (code, "SYSTEM", f"{username} completed '{quest_title}' ({price_str}) with photo proof (+{points} PTS)!", now),
        )

    return jsonify({"ok": True, "points_awarded": points, "photo_url": f"/uploads/{fname}"})


@app.route("/api/squad/<code>/chat", methods=["GET", "POST"])
def api_chat(code: str):
    code = clean_code(code)
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM squads WHERE code = ?", (code,)).fetchone():
            return jsonify({"ok": False, "error": "Squad not found."}), 404

        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            username = clean_username(data.get("username", ""))
            msg = (data.get("message") or "").strip()[:400]
            if len(username) < 2 or not msg:
                return jsonify({"ok": False, "error": "Message cannot be empty."}), 400
            now = time.time()
            cur = conn.execute(
                "INSERT INTO chat_messages (squad_code, username, message, is_system, created_at) VALUES (?, ?, ?, 0, ?)",
                (code, username, msg, now),
            )
            return jsonify(
                {
                    "ok": True,
                    "message": {
                        "id": cur.lastrowid,
                        "username": username,
                        "message": msg,
                        "is_system": False,
                        "created_at": now,
                    },
                }
            )

        after_id = int(request.args.get("after", "0") or "0")
        rows = conn.execute(
            """
            SELECT id, username, message, is_system, created_at
            FROM chat_messages
            WHERE squad_code = ? AND id > ?
            ORDER BY id ASC
            LIMIT 80
            """,
            (code, after_id),
        ).fetchall()
        msgs = [
            {
                "id": r["id"],
                "username": r["username"],
                "message": r["message"],
                "is_system": bool(r["is_system"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
        return jsonify({"ok": True, "messages": msgs})


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


init_db()

if __name__ == "__main__":
    init_db()
    lan_ip = get_lan_ip()
    print("=" * 56)
    print("  SIDEQUEST SERVER RUNNING")
    print(f"  PC URL    : http://localhost:8080")
    print(f"  Phone URL : http://{lan_ip}:8080  (same Wi-Fi)")
    print("=" * 56)
    app.run(host="0.0.0.0", port=8080, debug=False, threaded=True)
