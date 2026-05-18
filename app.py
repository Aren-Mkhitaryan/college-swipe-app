from flask import Flask, render_template, session, redirect, request, flash
import csv
import sqlite3
import hashlib
import re
from twilio.rest import Client

app = Flask(__name__)
app.secret_key = "collegeapp123"

DB_PATH = "users.db"

# ── Twilio config ─────────────────────────────────────────
TWILIO_SID   = "your_account_sid"
TWILIO_TOKEN = "your_auth_token"
TWILIO_PHONE = "+1xxxxxxxxxx"

QUEUE_SIZE = 500   # colleges shown before "load more" prompt


# ── Database ──────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            username   TEXT UNIQUE NOT NULL,
            phone      TEXT UNIQUE NOT NULL,
            password   TEXT NOT NULL,
            gpa        TEXT,
            act        TEXT,
            sat        TEXT,
            rank       TEXT,
            major      TEXT,
            ecs        TEXT,
            location   TEXT,
            size       TEXT,
            budget     TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS swipes (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            college_name TEXT NOT NULL,
            action       TEXT NOT NULL CHECK(action IN ('like','dislike')),
            swiped_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, college_name),
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS user_filters (
            user_id          INTEGER PRIMARY KEY,
            min_gpa          REAL DEFAULT 2.0,
            max_gpa          REAL DEFAULT 4.5,
            min_sat          INTEGER DEFAULT 800,
            min_act          INTEGER DEFAULT 1,
            max_acceptance   INTEGER DEFAULT 100,
            max_tuition      INTEGER DEFAULT 80000,
            major_keyword    TEXT DEFAULT '',
            ecs              TEXT DEFAULT '',
            location         TEXT DEFAULT '',
            size             TEXT DEFAULT '',
            use_profile      INTEGER DEFAULT 0,
            require_test_data INTEGER DEFAULT 0,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    seed_users = [
        ("alex",   "+10000000001", "password123", "3.9", "34", "1520", "Top 5%",  "Computer Science", "Robotics,Research",      "Northeast",  "Large (15k+)",   "$40k-$60k"),
        ("jordan", "+10000000002", "password123", "3.7", "31", "1400", "Top 10%", "Economics",        "Debate,Student gov.",    "West Coast", "Medium (5-15k)", "$20k-$40k"),
        ("morgan", "+10000000003", "password123", "4.2", "36", "1580", "Top 1%",  "Biology",          "NHS,Volunteering",       "Midwest",    "Large (15k+)",   "$60k+"),
        ("taylor", "+10000000004", "password123", "3.5", "29", "1350", "Top 25%", "Psychology",       "Theater,Art / Design",   "Southeast",  "Small (<5k)",    "Under $20k"),
        ("casey",  "+10000000005", "password123", "3.8", "32", "1460", "Top 10%", "Data Science",     "DECA / FBLA,Internship", "Southwest",  "Medium (5-15k)", "$40k-$60k"),
    ]
    for u in seed_users:
        try:
            conn.execute("""
                INSERT INTO users (username,phone,password,gpa,act,sat,rank,major,ecs,location,size,budget)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (u[0], u[1], hash_password(u[2]), u[3], u[4], u[5], u[6], u[7], u[8], u[9], u[10], u[11]))
        except sqlite3.IntegrityError:
            pass

    conn.commit()
    conn.close()

def hash_password(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

def get_user(user_id):
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return user

def get_filters(user_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM user_filters WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    if row:
        return dict(row)
    return {
        "min_gpa": 2.0, "max_gpa": 4.5,
        "min_sat": 800, "min_act": 1,
        "max_acceptance": 100, "max_tuition": 80000,
        "major_keyword": "", "ecs": "",
        "location": "", "size": "",
        "use_profile": 0, "require_test_data": 0,
    }

def save_filters(user_id, f):
    conn = get_db()
    conn.execute("""
        INSERT INTO user_filters
            (user_id, min_gpa, max_gpa, min_sat, min_act, max_acceptance,
             max_tuition, major_keyword, ecs, location, size, use_profile, require_test_data)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET
            min_gpa=excluded.min_gpa,
            max_gpa=excluded.max_gpa,
            min_sat=excluded.min_sat,
            min_act=excluded.min_act,
            max_acceptance=excluded.max_acceptance,
            max_tuition=excluded.max_tuition,
            major_keyword=excluded.major_keyword,
            ecs=excluded.ecs,
            location=excluded.location,
            size=excluded.size,
            use_profile=excluded.use_profile,
            require_test_data=excluded.require_test_data
    """, (
        user_id, f["min_gpa"], f["max_gpa"], f["min_sat"], f["min_act"],
        f["max_acceptance"], f["max_tuition"], f["major_keyword"], f["ecs"],
        f["location"], f["size"], f["use_profile"], f["require_test_data"]
    ))
    conn.commit()
    conn.close()


# ── Colleges ─────────────────────────────────────────────

def load_colleges():
    colleges = []
    try:
        with open("data/colleges.csv", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                colleges.append(row)
    except FileNotFoundError:
        pass
    return colleges

def college_by_name(name):
    for c in load_colleges():
        if c["name"] == name:
            return c
    return None

def parse_sat(s):
    if not s:
        return None
    m = re.search(r'SAT\s*[~]?(\d{3,4})(?:\s*[-–]\s*(\d{3,4}))?', str(s))
    if m:
        lo = int(m.group(1))
        hi = int(m.group(2)) if m.group(2) else lo
        return (lo + hi) / 2
    return None

def parse_act(s):
    if not s:
        return None
    m = re.search(r'ACT\s*[~]?(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?', str(s))
    if m:
        lo = int(m.group(1))
        hi = int(m.group(2)) if m.group(2) else lo
        return (lo + hi) / 2
    return None


# ── Matching algorithm ────────────────────────────────────

def score_college(college, user, filters):
    """
    Score a college 0-100 for a given user based on:
    - How well the user's stats match the school's averages
    - Major keyword relevance
    - EC strength
    - Filter preferences
    Returns None if the college should be excluded by hard filters.
    """
    score = 50.0  # baseline

    # ── Hard filters (exclude entirely) ──
    try:
        acceptance = float(college.get("acceptance_rate") or 0)
        if acceptance > float(filters.get("max_acceptance") or 100):
            return None
    except:
        pass

    try:
        tuition = float(str(college.get("tuition") or "0").replace(",", ""))
        if tuition > float(filters.get("max_tuition") or 80000):
            return None
    except:
        pass

    college_sat = parse_sat(college.get("avg_act_sat"))
    college_act = parse_act(college.get("avg_act_sat"))

    if filters.get("require_test_data") and not college_sat and not college_act:
        return None

    try:
        college_gpa = float(college.get("avg_gpa") or 0)
        min_gpa = float(filters.get("min_gpa") or 2.0)
        max_gpa = float(filters.get("max_gpa") or 4.5)
        if college_gpa and (college_gpa < min_gpa or college_gpa > max_gpa):
            return None
    except:
        pass

    if college_sat:
        try:
            if college_sat < float(filters.get("min_sat") or 800):
                return None
        except:
            pass

    if college_act:
        try:
            if college_act < float(filters.get("min_act") or 1):
                return None
        except:
            pass

    # Location filter
    if filters.get("location"):
        state_map = {
            "Northeast": ["ME","NH","VT","MA","RI","CT","NY","NJ","PA","DE","MD"],
            "Southeast": ["VA","WV","NC","SC","GA","FL","AL","MS","TN","KY","AR","LA"],
            "Midwest":   ["OH","MI","IN","IL","WI","MN","IA","MO","ND","SD","NE","KS"],
            "Southwest": ["TX","OK","NM","AZ"],
            "West Coast":["CA","OR","WA","AK","HI","NV","ID","MT","WY","CO","UT"],
        }
        region = filters["location"]
        loc    = college.get("location", "")
        states = state_map.get(region, [])
        if states and not any(s in loc for s in states):
            return None

    # ── Soft scoring ──

    # GPA match: closer to user's GPA = higher score
    if user and user["gpa"]:
        try:
            user_gpa    = float(user["gpa"])
            college_gpa = float(college.get("avg_gpa") or 0)
            if college_gpa:
                diff = abs(user_gpa - college_gpa)
                if diff <= 0.2:
                    score += 20
                elif diff <= 0.4:
                    score += 12
                elif diff <= 0.6:
                    score += 5
                elif diff > 1.0:
                    score -= 10
        except:
            pass

    # SAT match
    if user and user["sat"] and college_sat:
        try:
            user_sat = float(user["sat"])
            diff = abs(user_sat - college_sat)
            if diff <= 50:
                score += 15
            elif diff <= 100:
                score += 8
            elif diff <= 200:
                score += 3
            elif diff > 300:
                score -= 8
        except:
            pass

    # ACT match
    if user and user["act"] and college_act:
        try:
            user_act = float(user["act"])
            diff = abs(user_act - college_act)
            if diff <= 2:
                score += 10
            elif diff <= 4:
                score += 5
            elif diff > 6:
                score -= 5
        except:
            pass

    # Major keyword match
    major_kw = filters.get("major_keyword", "")
    if major_kw:
        keywords = [k.strip().lower() for k in major_kw.split(",")]
        desc = (college.get("description") or "").lower()
        name = (college.get("name") or "").lower()
        for kw in keywords:
            if kw and (kw in desc or kw in name):
                score += 15
                break

    # EC strength bonus — more ECs = slight boost (rewarding well-rounded)
    user_ecs = filters.get("ecs", "") or ""
    ec_count = len([e for e in user_ecs.split(",") if e.strip()])
    score += min(ec_count * 1.5, 10)

    return round(score, 2)


def get_queue(user_id, phase=1):
    """
    Return ordered list of colleges for swiping.
    Phase 1: top QUEUE_SIZE matches by score.
    Phase 2: remaining unswiped colleges.
    """
    colleges  = load_colleges()
    filters   = get_filters(user_id)
    user      = get_user(user_id)
    swiped    = get_swiped_names(user_id)

    unswiped = [c for c in colleges if c["name"] not in swiped]

    # Score each college
    scored = []
    for c in unswiped:
        s = score_college(c, user, filters)
        if s is not None:
            scored.append((s, c))

    # Sort by score descending
    scored.sort(key=lambda x: x[0], reverse=True)
    ordered = [c for _, c in scored]

    if phase == 1:
        return ordered[:QUEUE_SIZE]
    else:
        # Phase 2: everything that didn't make the first 500
        return ordered[QUEUE_SIZE:]


# ── Swipe helpers ─────────────────────────────────────────

def record_swipe(user_id, college_name, action):
    conn = get_db()
    conn.execute("""
        INSERT INTO swipes (user_id, college_name, action)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id, college_name)
        DO UPDATE SET action=excluded.action, swiped_at=CURRENT_TIMESTAMP
    """, (user_id, college_name, action))
    conn.commit()
    conn.close()

def get_swiped_names(user_id):
    conn = get_db()
    rows = conn.execute(
        "SELECT college_name FROM swipes WHERE user_id=?", (user_id,)
    ).fetchall()
    conn.close()
    return {r["college_name"] for r in rows}

def get_swipes(user_id, action):
    conn = get_db()
    rows = conn.execute(
        "SELECT college_name FROM swipes WHERE user_id=? AND action=? ORDER BY swiped_at DESC",
        (user_id, action)
    ).fetchall()
    conn.close()
    return [c for c in (college_by_name(r["college_name"]) for r in rows) if c]


# ── SMS ───────────────────────────────────────────────────

def send_sms(to_phone, body):
    try:
        client = Client(TWILIO_SID, TWILIO_TOKEN)
        client.messages.create(body=body, from_=TWILIO_PHONE, to=to_phone)
        return True
    except Exception as e:
        app.logger.error(f"SMS error: {e}")
        return False


# ── Auth ──────────────────────────────────────────────────

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if "user_id" in session:
        return redirect("/")
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        phone    = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        if not username or not phone or not password:
            flash("All fields are required.")
            return redirect("/signup")
        if len(password) < 8:
            flash("Password must be at least 8 characters.")
            return redirect("/signup")
        phone = "".join(filter(lambda c: c.isdigit() or c == "+", phone))
        if not phone.startswith("+"):
            phone = "+1" + phone
        conn = get_db()
        try:
            conn.execute("""
                INSERT INTO users (username,phone,password,gpa,act,sat,rank,major,ecs,location,size,budget)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                username, phone, hash_password(password),
                request.form.get("gpa"),      request.form.get("act"),
                request.form.get("sat"),      request.form.get("rank"),
                request.form.get("major"),    request.form.get("ecs"),
                request.form.get("location"), request.form.get("size"),
                request.form.get("budget"),
            ))
            conn.commit()
            user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            session["user_id"]  = user["id"]
            session["username"] = user["username"]
            return redirect("/")
        except sqlite3.IntegrityError as e:
            print(f"SIGNUP ERROR: {e}")
            flash("Username or phone number already taken.")
            return redirect("/signup")
        except Exception as e:
            print(f"SIGNUP UNEXPECTED ERROR: {e}")
            flash("Something went wrong. Please try again.")
            return redirect("/signup")
        finally:
            conn.close()
    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect("/")
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE username=? AND password=?",
            (username, hash_password(password))
        ).fetchone()
        conn.close()
        if user:
            session["user_id"]  = user["id"]
            session["username"] = user["username"]
            return redirect("/")
        else:
            flash("Invalid username or password.")
            return redirect("/login")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        username    = request.form.get("username", "").strip()
        phone       = request.form.get("phone", "").strip()
        phone_clean = "".join(filter(lambda c: c.isdigit() or c == "+", phone))
        if not phone_clean.startswith("+"):
            phone_clean = "+1" + phone_clean
        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE username=? AND phone=?",
            (username, phone_clean)
        ).fetchone()
        conn.close()
        flash("If that username and number match an account, you'll get a text shortly.", "success")
        if user:
            send_sms(phone_clean,
                f"Hi {username}, this is CollegeSwipe.\n\n"
                f"To reset your password: log in and go to Profile > Account > Edit.\n\n"
                f"If you didn't request this, ignore this message."
            )
        return redirect("/forgot-password")
    return render_template("forgot_password.html")


# ── Profile ───────────────────────────────────────────────

@app.route("/profile")
def profile():
    if "user_id" not in session:
        return redirect("/login")
    return render_template("profile.html", user=get_user(session["user_id"]))

@app.route("/profile/update/account", methods=["POST"])
def update_account():
    if "user_id" not in session:
        return redirect("/login")
    username = request.form.get("username", "").strip()
    phone    = request.form.get("phone", "").strip()
    password = request.form.get("password", "")
    phone = "".join(filter(lambda c: c.isdigit() or c == "+", phone))
    if not phone.startswith("+"):
        phone = "+1" + phone
    conn = get_db()
    try:
        if password:
            conn.execute("UPDATE users SET username=?,phone=?,password=? WHERE id=?",
                         (username, phone, hash_password(password), session["user_id"]))
        else:
            conn.execute("UPDATE users SET username=?,phone=? WHERE id=?",
                         (username, phone, session["user_id"]))
        conn.commit()
        session["username"] = username
        flash("Account updated.", "success")
    except sqlite3.IntegrityError:
        flash("Username or phone already taken.", "error")
    finally:
        conn.close()
    return redirect("/profile")

@app.route("/profile/update/academics", methods=["POST"])
def update_academics():
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    conn.execute("UPDATE users SET gpa=?,act=?,sat=?,rank=?,major=? WHERE id=?",
                 (request.form.get("gpa"), request.form.get("act"),
                  request.form.get("sat"), request.form.get("rank"),
                  request.form.get("major"), session["user_id"]))
    conn.commit()
    conn.close()
    flash("Academics updated.", "success")
    return redirect("/profile")

@app.route("/profile/update/ecs", methods=["POST"])
def update_ecs():
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    conn.execute("UPDATE users SET ecs=? WHERE id=?",
                 (request.form.get("ecs"), session["user_id"]))
    conn.commit()
    conn.close()
    flash("Extracurriculars updated.", "success")
    return redirect("/profile")

@app.route("/profile/update/prefs", methods=["POST"])
def update_prefs():
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    conn.execute("UPDATE users SET location=?,size=?,budget=? WHERE id=?",
                 (request.form.get("location"), request.form.get("size"),
                  request.form.get("budget"), session["user_id"]))
    conn.commit()
    conn.close()
    flash("Preferences updated.", "success")
    return redirect("/profile")


# ── Filters ───────────────────────────────────────────────

@app.route("/filters", methods=["GET", "POST"])
def filters():
    if "user_id" not in session:
        return redirect("/login")

    user = get_user(session["user_id"])

    if request.method == "POST":
        f = {
            "min_gpa":          float(request.form.get("min_gpa", 2.0)),
            "max_gpa":          float(request.form.get("max_gpa", 4.5)),
            "min_sat":          int(request.form.get("min_sat", 800)),
            "min_act":          int(request.form.get("min_act", 1)),
            "max_acceptance":   int(request.form.get("max_acceptance", 100)),
            "max_tuition":      int(request.form.get("max_tuition", 80000)),
            "major_keyword":    request.form.get("major_keyword", ""),
            "ecs":              request.form.get("ecs", ""),
            "location":         request.form.get("location", ""),
            "size":             request.form.get("size", ""),
            "use_profile":      1 if request.form.get("use_profile") else 0,
            "require_test_data":1 if request.form.get("require_test_data") else 0,
        }
        save_filters(session["user_id"], f)

        # Reset swipe queue so new filters take effect
        session.pop("index", None)
        session.pop("swipe_phase", None)

        flash("Filters saved. Your swipe queue has been reset.", "success")
        return redirect("/")

    current_filters = get_filters(session["user_id"])
    return render_template("filters.html", filters=current_filters, user=user)


# ── Swipe ─────────────────────────────────────────────────

def current_queue(user_id):
    phase = session.get("swipe_phase", 1)
    return get_queue(user_id, phase), phase


@app.route("/")
def index():
    if "user_id" not in session:
        return redirect("/login")

    user_id = session["user_id"]
    queue, phase = current_queue(user_id)

    if not queue:
        if phase == 1:
            # Finished phase 1 — check if phase 2 has anything
            phase2 = get_queue(user_id, 2)
            if phase2:
                return render_template("index.html",
                    college=None, i=0, colleges=[], done=False,
                    prompt_phase2=True, phase2_count=len(phase2))
            else:
                return render_template("index.html",
                    college=None, i=0, colleges=[], done=True, prompt_phase2=False)
        else:
            return render_template("index.html",
                college=None, i=0, colleges=[], done=True, prompt_phase2=False)

    i = session.get("index", 0) % len(queue)
    session["index"] = i
    return render_template("index.html",
        college=queue[i], i=i, colleges=queue,
        done=False, prompt_phase2=False, phase=phase)


@app.route("/load-more")
def load_more():
    """User agreed to see remaining colleges — switch to phase 2."""
    if "user_id" not in session:
        return redirect("/login")
    session["swipe_phase"] = 2
    session["index"] = 0
    return redirect("/")


@app.route("/next")
def next_college():
    if "user_id" not in session:
        return redirect("/login")
    queue, _ = current_queue(session["user_id"])
    if queue:
        session["index"] = (session.get("index", 0) + 1) % len(queue)
    return redirect("/")


@app.route("/previous")
def previous_college():
    if "user_id" not in session:
        return redirect("/login")
    queue, _ = current_queue(session["user_id"])
    if queue:
        session["index"] = (session.get("index", 0) - 1) % len(queue)
    return redirect("/")


@app.route("/like")
def like_college():
    if "user_id" not in session:
        return redirect("/login")
    queue, _ = current_queue(session["user_id"])
    if queue:
        i = session.get("index", 0) % len(queue)
        record_swipe(session["user_id"], queue[i]["name"], "like")
        session["index"] = i % max(len(queue) - 1, 1)
    return redirect("/")


@app.route("/dislike")
def dislike_college():
    if "user_id" not in session:
        return redirect("/login")
    queue, _ = current_queue(session["user_id"])
    if queue:
        i = session.get("index", 0) % len(queue)
        record_swipe(session["user_id"], queue[i]["name"], "dislike")
        session["index"] = i % max(len(queue) - 1, 1)
    return redirect("/")


@app.route("/liked")
def liked():
    if "user_id" not in session:
        return redirect("/login")
    return render_template("liked.html", liked_colleges=get_swipes(session["user_id"], "like"))


@app.route("/disliked")
def disliked():
    if "user_id" not in session:
        return redirect("/login")
    return render_template("disliked.html", disliked_colleges=get_swipes(session["user_id"], "dislike"))


# ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    app.run(debug=True)