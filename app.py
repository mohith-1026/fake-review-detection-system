import csv
import io
import json
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus
import requests
from bs4 import BeautifulSoup
from flask import Flask, Response, g, jsonify, redirect, render_template, request, session, url_for
from flask_socketio import SocketIO, join_room
from werkzeug.security import check_password_hash, generate_password_hash

from cache_store import cache_backend_label, clear_all_cached, get_cached
from job_queue import JobStatus, analysis_queue, job_to_dict

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "reviewpulse-dev-secret")
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "reviews.db"


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_: object) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                url TEXT NOT NULL,
                overall TEXT NOT NULL,
                fake_count INTEGER NOT NULL,
                real_count INTEGER NOT NULL,
                total_reviews INTEGER NOT NULL,
                product_name TEXT,
                platform TEXT,
                image_url TEXT,
                review_samples TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS watchlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                url TEXT NOT NULL,
                label TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(user_id, url),
                FOREIGN KEY(user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                risk_threshold INTEGER NOT NULL DEFAULT 35,
                auto_save INTEGER NOT NULL DEFAULT 1,
                compact_ui INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            """
        )


def ensure_report_columns() -> None:
    columns = {row[1] for row in get_db().execute("PRAGMA table_info(reports)").fetchall()}
    for col, ddl in [
        ("product_name", "ALTER TABLE reports ADD COLUMN product_name TEXT"),
        ("platform", "ALTER TABLE reports ADD COLUMN platform TEXT"),
        ("image_url", "ALTER TABLE reports ADD COLUMN image_url TEXT"),
        ("review_samples", "ALTER TABLE reports ADD COLUMN review_samples TEXT"),
    ]:
        if col not in columns:
            get_db().execute(ddl)
    get_db().commit()


with app.app_context():
    init_db()
    ensure_report_columns()


def require_login():
    return session.get("user_id")


def get_user_reports(user_id: int, limit: int = 40):
    rows = get_db().execute(
        "SELECT id, url, overall, fake_count, real_count, total_reviews, product_name, platform, image_url, review_samples, created_at FROM reports WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    reports = []
    for row in rows:
        item = dict(row)
        review_samples = item.get("review_samples") or "[]"
        try:
            item["reviews"] = json.loads(review_samples)
        except (TypeError, json.JSONDecodeError):
            item["reviews"] = []
        total = item.get("total_reviews") or 0
        fake = item.get("fake_count") or 0
        item["risk_score"] = round((fake / total) * 100, 1) if total else None
        reports.append(item)
    return reports


SIMILAR_STOPWORDS = {
    "the", "and", "with", "for", "men", "women", "kids", "club", "long",
    "lasting", "personal", "care", "from", "this", "that", "pack", "combo",
    "buy", "ml", "oz", "new",
}


def product_keywords(text: str) -> list[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(token) > 2 and token not in SIMILAR_STOPWORDS
    ]


def infer_category(text: str) -> str:
    lowered = (text or "").lower()
    for term in [
        "perfume", "fragrance", "eau de parfum", "deo", "shoe", "sneaker", "shirt",
        "tshirt", "watch", "phone", "laptop", "headphone", "earbuds", "bag",
    ]:
        if term in lowered:
            return term
    return "product"


def platform_search_url(platform: str, query: str) -> str:
    if platform == "Amazon":
        return f"https://www.amazon.in/s?k={quote_plus(query)}"
    if platform == "Flipkart":
        return f"https://www.flipkart.com/search?q={quote_plus(query)}"
    if platform == "Myntra":
        slug = re.sub(r"[^a-z0-9]+", "-", query.lower()).strip("-")
        return f"https://www.myntra.com/{slug}"
    if platform == "eBay":
        return f"https://www.ebay.com/sch/i.html?_nkw={quote_plus(query)}"
    return f"https://www.google.com/search?q={quote_plus(query)}"


def fetch_marketplace_products(platform: str, query: str, limit: int = 3) -> list[dict]:
    products = []

    try:
        if platform != "Amazon":
            return products

        search_url = f"https://www.amazon.in/s?k={quote_plus(query)}"

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0 Safari/537.36"
            ),
            "Accept-Language": "en-IN,en-US;q=0.9,en;q=0.8",
        }

        response = requests.get(
            search_url,
            headers=headers,
            timeout=10,
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        for card in soup.select("div[data-component-type='s-search-result']"):
            asin = card.get("data-asin", "").strip()

            title_tag = card.select_one("h2 span")
            image_tag = card.select_one("img.s-image")
            link_tag = card.select_one("h2 a")

            if not asin or not title_tag or not image_tag:
                continue

            title = title_tag.get_text(" ", strip=True)
            image_url = image_tag.get("src", "")

            if link_tag and link_tag.get("href"):
                href = link_tag.get("href")

                if href.startswith("http"):
                    product_url = href
                else:
                    product_url = requests.compat.urljoin(
                        "https://www.amazon.in",
                        href,
                    )
            else:
                product_url = f"https://www.amazon.in/dp/{asin}"

            if not title or not image_url:
                continue

            products.append({
                "kind": "marketplace",
                "title": title,
                "subtitle": "Amazon product",
                "reason": "Similar product found on Amazon.",
                "url": product_url,
                "image_url": image_url,
                "badge": "Suggested",
                "score": 0,
            })

            if len(products) >= limit:
                break

    except Exception as exc:
        print(f"Similar product fetch failed: {exc}")

    return products





def build_similar_products(seed: dict | None, reports: list[dict]) -> list[dict]:
    if not seed:
        return []

    title = seed.get("product_name") or seed.get("url") or "Product"
    platform = seed.get("platform") or "Marketplace"
    tokens = product_keywords(title)
    category = infer_category(title)

    brand = next(
        (
            part
            for part in re.findall(r"[A-Za-z0-9]+", title)
            if len(part) > 2
        ),
        "Brand",
    )

    suggestions: list[dict] = []
    seen_keys: set[str] = set()

    # Products already present in scan history
    for report in reports:
        if report.get("id") == seed.get("id"):
            continue

        candidate_title = (
            report.get("product_name")
            or report.get("url")
            or ""
        )

        candidate_tokens = set(product_keywords(candidate_title))
        overlap = len(set(tokens) & candidate_tokens)

        score = overlap

        if report.get("platform") == platform:
            score += 2

        if category != "product" and category in candidate_title.lower():
            score += 2

        if score <= 0:
            continue

        key = f"history:{report.get('id')}"

        if key in seen_keys:
            continue

        seen_keys.add(key)

        suggestions.append({
            "kind": "history",
            "title": candidate_title,
            "subtitle": (
                f"{report.get('platform') or 'Unknown'} · "
                f"risk {report.get('risk_score') if report.get('risk_score') is not None else 'n/a'}%"
            ),
            "reason": "Found in your scan history with matching keywords and platform.",
            "url": report.get("url"),
            "image_url": report.get("image_url") or "",
            "badge": "From history",
            "score": score,
        })

    suggestions.sort(
        key=lambda item: item.get("score", 0),
        reverse=True,
    )

    suggestions = suggestions[:3]

    # Build marketplace search queries
    queries: list[tuple[str, str]] = []

    descriptors = [
        token
        for token in tokens
        if token not in {brand.lower(), category.lower()}
    ][:3]

    if category != "product":
        queries.append((
            f"{brand} {category}",
            "Same brand and category.",
        ))

        if descriptors:
            queries.append((
                f"{brand} {category} {' '.join(descriptors[:2])}",
                "Closest match by product keywords.",
            ))

            queries.append((
                f"{category} {' '.join(descriptors[:2])}",
                "Alternative options in the same category.",
            ))
        else:
            queries.append((
                f"{category} best sellers",
                "Marketplace alternatives in the same category.",
            ))

    else:
        queries.append((
            title,
            "Closest marketplace search based on the analyzed title.",
        ))

        if descriptors:
            queries.append((
                " ".join(descriptors[:3]),
                "Keyword-based alternatives.",
            ))

    # Fetch real marketplace products
    for query, reason in queries:
        key = f"search:{query.lower()}"

        if key in seen_keys:
            continue

        seen_keys.add(key)

        marketplace_products = fetch_marketplace_products(
            platform,
            query,
            limit=3,
        )

        if marketplace_products:
            for product in marketplace_products:
                product["reason"] = reason

                product_key = (
                    product.get("url")
                    or product.get("title")
                )

                if product_key in seen_keys:
                    continue

                seen_keys.add(product_key)
                suggestions.append(product)

        else:
            # Fallback if Amazon search cannot be fetched
            suggestions.append({
                "kind": "search",
                "title": query.title(),
                "subtitle": f"{platform} search shortcut",
                "reason": reason,
                "url": platform_search_url(platform, query),
                "image_url": "",
                "badge": "Suggested",
                "score": 0,
            })

    return suggestions[:6]


def get_user_stats(user_id: int) -> dict:
    row = get_db().execute(
        """
        SELECT
          COUNT(*) AS scan_count,
          COALESCE(SUM(fake_count), 0) AS fake_total,
          COALESCE(SUM(real_count), 0) AS real_total,
          COALESCE(SUM(total_reviews), 0) AS review_total
        FROM reports WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    scan_count = row["scan_count"] or 0
    fake_total = row["fake_total"] or 0
    real_total = row["real_total"] or 0
    review_total = row["review_total"] or 0
    avg_risk = round((fake_total / review_total) * 100, 1) if review_total else 0
    platforms = get_db().execute(
        """
        SELECT COALESCE(platform, 'Unknown') AS platform,
               COUNT(*) AS scans,
               COALESCE(SUM(fake_count), 0) AS fake,
               COALESCE(SUM(real_count), 0) AS real
        FROM reports WHERE user_id = ?
        GROUP BY COALESCE(platform, 'Unknown')
        ORDER BY scans DESC
        """,
        (user_id,),
    ).fetchall()
    watch_count = get_db().execute(
        "SELECT COUNT(*) AS c FROM watchlist WHERE user_id = ?", (user_id,)
    ).fetchone()["c"]
    return {
        "scan_count": scan_count,
        "fake_total": fake_total,
        "real_total": real_total,
        "review_total": review_total,
        "avg_risk": avg_risk,
        "watch_count": watch_count,
        "platforms": [dict(p) for p in platforms],
        "cache_backend": cache_backend_label(),
    }


def get_watchlist(user_id: int):
    rows = get_db().execute(
        "SELECT id, url, label, created_at FROM watchlist WHERE user_id = ? ORDER BY id DESC LIMIT 20",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_settings(user_id: int) -> dict:
    row = get_db().execute(
        "SELECT risk_threshold, auto_save, compact_ui FROM user_settings WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        return {"risk_threshold": 35, "auto_save": True, "compact_ui": True}
    return {
        "risk_threshold": row["risk_threshold"],
        "auto_save": bool(row["auto_save"]),
        "compact_ui": bool(row["compact_ui"]),
    }


def save_report(user_id: int, url: str, result: dict) -> None:
    review_samples = json.dumps(result.get("results", []))
    conn = sqlite3.connect(DATABASE_PATH)
    try:
        conn.execute(
            "INSERT INTO reports (user_id, url, overall, fake_count, real_count, total_reviews, product_name, platform, image_url, review_samples, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                url,
                result.get("overall", "Unknown"),
                result.get("fake_count", 0) or 0,
                result.get("real_count", 0) or 0,
                result.get("total_reviews", 0) or 0,
                result.get("product_name", "Product"),
                result.get("platform", "Unknown platform"),
                result.get("image_url", "") or "",
                review_samples,
                datetime.utcnow().isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _on_job_progress(job_id: str, event: str, payload: dict) -> None:
    socketio.emit(
        "analysis_progress",
        {"job_id": job_id, "event": event, **(payload or {})},
        room=job_id,
    )
    if event == "complete" and payload and payload.get("result"):
        job = analysis_queue.get(job_id)
        if job is not None:
            try:
                save_report(job.user_id, job.url, payload["result"])
                payload["result"]["saved"] = True
            except Exception:
                pass
            socketio.emit(
                "analysis_complete",
                {"job_id": job_id, "result": payload["result"]},
                room=job_id,
            )
    elif event == "failed":
        socketio.emit(
            "analysis_failed",
            {"job_id": job_id, "error": (payload or {}).get("error", "Analysis failed")},
            room=job_id,
        )


analysis_queue.on_progress(_on_job_progress)


def inject_shell(extra: dict | None = None):
    uid = session.get("user_id")
    base = {
        "is_logged_in": bool(uid),
        "user": session.get("user"),
        "error": None,
        "sidebar_stats": get_user_stats(uid) if uid else None,
        "sidebar_watch": get_watchlist(uid) if uid else [],
        "user_settings": get_settings(uid) if uid else None,
    }
    if extra:
        base.update(extra)
    return base


@socketio.on("join_job")
def on_join_job(data):
    job_id = (data or {}).get("job_id")
    if not job_id:
        return
    join_room(job_id)
    job = analysis_queue.get(job_id)
    if job is None:
        return
    socketio.emit("analysis_progress", {"job_id": job_id, "event": "joined", "message": "Subscribed to live job updates.", "logs": job.logs})
    if job.status == JobStatus.SUCCEEDED and job.result is not None:
        socketio.emit("analysis_complete", {"job_id": job_id, "result": job.result})
    elif job.status == JobStatus.FAILED:
        socketio.emit("analysis_failed", {"job_id": job_id, "error": job.error or "Analysis failed"})


@app.route("/")
def index():
    if require_login():
        return redirect(url_for("dashboard"))
    return render_template("login.html", is_logged_in=False, user=None, reports=[], error=None)


@app.route("/login")
def login_page():
    if require_login():
        return redirect(url_for("dashboard"))
    return render_template("login.html", is_logged_in=False, user=None, reports=[], error=None)


@app.route("/register")
def register_page():
    if require_login():
        return redirect(url_for("dashboard"))
    return render_template("register.html", is_logged_in=False, user=None, reports=[], error=None)


@app.route("/dashboard")
def dashboard():
    if not require_login():
        return redirect(url_for("login_page"))
    uid = session["user_id"]
    return render_template(
        "dashboard.html",
        **inject_shell({
            "reports": get_user_reports(uid, 12),
            "watchlist": get_watchlist(uid),
            "cache_backend": cache_backend_label(),
            "stats": get_user_stats(uid),
        }),
    )


@app.route("/analytics")
def analytics():
    if not require_login():
        return redirect(url_for("login_page"))
    uid = session["user_id"]
    stats = get_user_stats(uid)
    return render_template(
        "analytics.html",
        **inject_shell({"reports": get_user_reports(uid), "stats": stats}),
    )


@app.route("/history")
def history():
    if not require_login():
        return redirect(url_for("login_page"))
    uid = session["user_id"]
    return render_template(
        "history.html",
        **inject_shell({"reports": get_user_reports(uid)}),
    )


@app.route("/compare")
@app.route("/similar-products")
def compare():
    if not require_login():
        return redirect(url_for("login_page"))
    uid = session["user_id"]
    reports = get_user_reports(uid, 40)
    seed_id = request.args.get("seed", type=int) or request.args.get("left", type=int)
    seed = next((r for r in reports if r["id"] == seed_id), reports[0] if reports else None)
    return render_template(
        "compare.html",
        **inject_shell({
            "reports": reports,
            "seed": seed,
            "similar_products": build_similar_products(seed, reports),
        }),
    )


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if not require_login():
        return redirect(url_for("login_page"))
    uid = session["user_id"]
    message = None
    if request.method == "POST":
        action = request.form.get("action") or (request.get_json(silent=True) or {}).get("action")
        if action == "clear_cache":
            n = clear_all_cached()
            message = f"Cleared {n} cached analysis result(s)."
        elif action == "save":
            threshold = int(request.form.get("risk_threshold", 35))
            threshold = max(5, min(90, threshold))
            auto_save = 1 if request.form.get("auto_save") == "on" else 0
            compact_ui = 1 if request.form.get("compact_ui") == "on" else 0
            get_db().execute(
                """
                INSERT INTO user_settings (user_id, risk_threshold, auto_save, compact_ui, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                  risk_threshold=excluded.risk_threshold,
                  auto_save=excluded.auto_save,
                  compact_ui=excluded.compact_ui,
                  updated_at=excluded.updated_at
                """,
                (uid, threshold, auto_save, compact_ui, datetime.utcnow().isoformat()),
            )
            get_db().commit()
            message = "Settings saved."
        elif action == "delete_report":
            rid = request.form.get("report_id", type=int)
            if rid:
                get_db().execute("DELETE FROM reports WHERE id = ? AND user_id = ?", (rid, uid))
                get_db().commit()
                message = "Report deleted."
    return render_template(
        "settings.html",
        **inject_shell({
            "settings": get_settings(uid),
            "stats": get_user_stats(uid),
            "message": message,
            "reports": get_user_reports(uid, 20),
        }),
    )


@app.route("/watchlist", methods=["POST"])
def watchlist_add():
    if not require_login():
        return jsonify({"error": "Unauthorized"}), 403
    payload = request.get_json(silent=True) or {}
    url = (payload.get("url") or request.form.get("url") or "").strip()
    label = (payload.get("label") or request.form.get("label") or "").strip()[:80]
    if not url:
        return jsonify({"error": "URL required"}), 400
    try:
        get_db().execute(
            "INSERT OR IGNORE INTO watchlist (user_id, url, label, created_at) VALUES (?, ?, ?, ?)",
            (session["user_id"], url, label or url[:60], datetime.utcnow().isoformat()),
        )
        get_db().commit()
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify({"success": True, "watchlist": get_watchlist(session["user_id"])})


@app.route("/watchlist/<int:item_id>", methods=["DELETE", "POST"])
def watchlist_remove(item_id: int):
    if not require_login():
        return jsonify({"error": "Unauthorized"}), 403
    if request.method == "POST" and request.form.get("_method") != "DELETE":
        # allow form POST with _method=DELETE
        if (request.get_json(silent=True) or {}).get("_method") != "DELETE" and request.args.get("method") != "delete":
            pass
    get_db().execute(
        "DELETE FROM watchlist WHERE id = ? AND user_id = ?",
        (item_id, session["user_id"]),
    )
    get_db().commit()
    if request.is_json or request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"success": True, "watchlist": get_watchlist(session["user_id"])})
    return redirect(url_for("dashboard"))


@app.route("/export/reports.<fmt>")
def export_reports(fmt: str):
    if not require_login():
        return redirect(url_for("login_page"))
    reports = get_user_reports(session["user_id"], 200)
    if fmt == "json":
        payload = [{k: v for k, v in r.items() if k != "reviews"} | {"sample_count": len(r.get("reviews") or [])} for r in reports]
        return Response(
            json.dumps(payload, indent=2),
            mimetype="application/json",
            headers={"Content-Disposition": "attachment; filename=fake-review-reports.json"},
        )
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "product_name", "platform", "url", "overall", "fake_count", "real_count", "total_reviews", "risk_score", "created_at"])
        for r in reports:
            writer.writerow([
                r.get("id"), r.get("product_name"), r.get("platform"), r.get("url"),
                r.get("overall"), r.get("fake_count"), r.get("real_count"), r.get("total_reviews"),
                r.get("risk_score"), r.get("created_at"),
            ])
        return Response(
            buf.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=fake-review-reports.csv"},
        )
    return jsonify({"error": "Use .csv or .json"}), 400


def _get_auth_payload():
    payload = request.get_json(silent=True)
    if isinstance(payload, dict):
        return payload
    return {
        "username": request.form.get("username", "").strip(),
        "password": request.form.get("password", ""),
    }


@app.route("/login", methods=["POST"])
def login():
    payload = _get_auth_payload()
    username = payload.get("username", "").strip()
    password = payload.get("password", "")
    if not username or not password:
        if request.is_json:
            return jsonify({"success": False, "message": "Enter your username and password."}), 400
        return render_template("login.html", is_logged_in=False, user=None, reports=[], error="Enter your username and password."), 400

    row = get_db().execute("SELECT id, username, password_hash FROM users WHERE username = ?", (username,)).fetchone()
    if row is None or not check_password_hash(row["password_hash"], password):
        if request.is_json:
            return jsonify({"success": False, "message": "Incorrect username or password."}), 401
        return render_template("login.html", is_logged_in=False, user=None, reports=[], error="Incorrect username or password."), 401

    session["user_id"] = row["id"]
    session["user"] = row["username"]
    if request.is_json:
        return jsonify({"success": True, "message": "Signed in successfully.", "redirect": url_for("dashboard")})
    return redirect(url_for("dashboard"))


@app.route("/register", methods=["POST"])
def register():
    payload = _get_auth_payload()
    username = payload.get("username", "").strip()
    password = payload.get("password", "")
    if not username or not password:
        if request.is_json:
            return jsonify({"success": False, "message": "Choose a username and password."}), 400
        return render_template("register.html", is_logged_in=False, user=None, reports=[], error="Choose a username and password."), 400

    existing = get_db().execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    if existing is not None:
        if request.is_json:
            return jsonify({"success": False, "message": "That username is already taken."}), 409
        return render_template("register.html", is_logged_in=False, user=None, reports=[], error="That username is already taken."), 409

    password_hash = generate_password_hash(password)
    get_db().execute(
        "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
        (username, password_hash, datetime.utcnow().isoformat()),
    )
    get_db().commit()
    row = get_db().execute("SELECT id, username FROM users WHERE username = ?", (username,)).fetchone()
    session["user_id"] = row["id"]
    session["user"] = row["username"]
    if request.is_json:
        return jsonify({"success": True, "message": "Account created. You are signed in.", "redirect": url_for("dashboard")})
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_page"))


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "systems": "operational",
        "cache": cache_backend_label(),
    })


@app.route("/api/stats")
def api_stats():
    if not require_login():
        return jsonify({"error": "Unauthorized"}), 403
    return jsonify(get_user_stats(session["user_id"]))


@app.route("/analyze", methods=["POST"])
def analyze():
    if not require_login():
        return jsonify({"error": "Please log in to analyze review reports."}), 403

    payload = request.get_json(silent=True) or {}
    url = (payload.get("url") or request.form.get("url") or "").strip()
    if not url:
        return jsonify({"error": "Please provide a product URL."}), 400

    cached = get_cached(url)
    job = analysis_queue.enqueue(url, session["user_id"])
    return jsonify({
        "job_id": job.id,
        "status": "queued",
        "cached": cached is not None,
        "message": "Analysis queued. Subscribe to WebSocket updates for live progress.",
        "ws": {"join_event": "join_job", "room": job.id},
    }), 202


@app.route("/jobs/<job_id>")
def job_status(job_id: str):
    if not require_login():
        return jsonify({"error": "Unauthorized"}), 403
    job = analysis_queue.get(job_id)
    if job is None:
        return jsonify({"error": "Job not found"}), 404
    if job.user_id != session["user_id"]:
        return jsonify({"error": "Forbidden"}), 403
    return jsonify(job_to_dict(job))


if __name__ == "__main__":
    socketio.run(app, debug=True, host="0.0.0.0", port=5000, allow_unsafe_werkzeug=True)
