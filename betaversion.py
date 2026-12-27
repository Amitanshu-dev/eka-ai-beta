import os
import json
import re
import sqlite3
from datetime import timedelta, datetime

from authlib.integrations.flask_client import OAuth
from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, session, url_for,send_from_directory
from google import genai

app = Flask(__name__)
load_dotenv()
app.secret_key = os.getenv("SECRET_KEY")
app.config["DATABASE_PATH"] = os.getenv("DATABASE_PATH", "eka_ai.db")
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)
app.config["SESSION_COOKIE_SECURE"] = True
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

api_key = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=api_key)
@app.route("/robots.txt")
def robots():
    return send_from_directory("static", "robots.txt")
@app.route("/sitemap.xml")
def sitemap():
    return send_from_directory("static", "sitemap.xml")
@app.route("/googlec11108631eacbc28.html")
def google_verify():
    return send_from_directory("static", "googlec11108631eacbc28.html")
def generate_ai_response(prompt, json_mode=False):

    models = [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash",
    ]

    last_error = None

    for model in models:
        try:
            config = {
                "max_output_tokens": 3048,
                "temperature": 0.6
            }
            if json_mode:
                config["response_mime_type"] = "application/json"

            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=config
            )

            return response.text.strip()

        except Exception as e:
            app.logger.warning("AI model call failed (model=%s, category=%s)", model, type(e).__name__)
            last_error = e

    raise Exception(f"Sorry For inconvenience we are experiencing technical difficulties: {last_error}")

def get_db():
    conn = sqlite3.connect(app.config.get("DATABASE_PATH", "eka_ai.db"))
    conn.row_factory = sqlite3.Row
    return conn
def load_memory(user_email):
    conn=get_db()
    cur=conn.cursor()
    cur.execute("""
    SELECT *
    FROM lesson_memory
    WHERE user_email=?
    """,(user_email,))
    memory=cur.fetchone()
    conn.close()
    return memory
def save_memory(user_email, subject, chapter, concept, language,difficulty="Beginner",mentor_personality="Kai Sensei"):
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    INSERT INTO lesson_memory
    (
        user_email,
        subject,
        chapter,
        current_concept,
        language,
        difficulty,
        mentor_personality
    )

    VALUES(?,?,?,?,?,?,?)

    ON CONFLICT(user_email)
    DO UPDATE SET

    subject=excluded.subject,
    chapter=excluded.chapter,
    current_concept=excluded.current_concept,
    language=excluded.language,
    difficulty=excluded.difficulty,
    mentor_personality=excluded.mentor_personality,
    updated_at=CURRENT_TIMESTAMP
    """,
    (
        user_email,
        subject,
        chapter,
        concept,
        language,
        difficulty,
        mentor_personality
    ))


    conn.commit()
    conn.close()
def save_study_planner(
    user_email,
    goal,
    target_date,
    daily_hours,
    subjects,
    weak_subjects,
    roadmap
):
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
    INSERT INTO study_planner(
        user_email,
        goal,
        target_date,
        daily_hours,
        subjects,
        weak_subjects,
        roadmap,
        current_week,
        current_day,
        study_streak,
        planner_status
    )
    VALUES(?,?,?,?,?,?,?,?,?,?,?)
    ON CONFLICT(user_email) DO UPDATE SET
        goal=excluded.goal,
        target_date=excluded.target_date,
        daily_hours=excluded.daily_hours,
        subjects=excluded.subjects,
        weak_subjects=excluded.weak_subjects,
        roadmap=excluded.roadmap,
        planner_status='active'
    """, (
        user_email,
        goal,
        target_date,
        daily_hours,
        ",".join(subjects) if subjects else "",
        ",".join(weak_subjects) if weak_subjects else "",
        json.dumps(roadmap) if isinstance(roadmap, dict) else (roadmap or ""),
        1,
        1,
        0,
        "active"
    ))

    conn.commit()
    conn.close()
    return True
def load_study_planner(user_email):
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT *
        FROM study_planner
        WHERE user_email=?
    """, (user_email,))
    planner = cur.fetchone()
    conn.close()
    if planner:
     planner = dict(planner)

     planner["subjects"] = (
        planner["subjects"].split(",")
        if planner["subjects"]
        else []
    )

     planner["weak_subjects"] = (
        planner["weak_subjects"].split(",")
        if planner["weak_subjects"]
        else []
    )

    return planner

# =======STUDY PLLANNERR ENGINNE========

from datetime import datetime


def remaining_days(target_date):

    if not target_date:
        return 0

    try:

        target = datetime.strptime(target_date, "%Y-%m-%d").date()

        today = datetime.now().date()

        days = (target - today).days

        return max(days, 0)

    except:
        return 0


def planner_progress(planner):

    if not planner:
        return 0

    total_days = remaining_days(planner["target_date"])

    current_day = planner["current_day"]

    if total_days <= 0:
        return 100

    progress = (current_day / (current_day + total_days)) * 100

    return round(progress)


def planner_summary(planner):

    if not planner:
        return None

    return {

        "goal": planner["goal"],

        "target_date": planner["target_date"],

        "daily_hours": planner["daily_hours"],

        "subjects": planner["subjects"],

        "weak_subjects": planner["weak_subjects"],

        "roadmap": planner["roadmap"],

        "week": planner["current_week"],

        "day": planner["current_day"],

        "streak": planner["study_streak"],

        "remaining_days": remaining_days(
            planner["target_date"]
        ),

        "progress": planner_progress(planner)

    }

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS users(
         id INTEGER PRIMARY KEY AUTOINCREMENT,
         email TEXT UNIQUE,
         name TEXT,
         picture TEXT
         )
    """)
    cur.execute("""
CREATE TABLE IF NOT EXISTS chats(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_email TEXT,
    title TEXT,
    summary TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
    cur.execute("""
CREATE TABLE IF NOT EXISTS messages(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER,
    role TEXT,
    message TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS lesson_memory(
    user_email TEXT PRIMARY KEY,
    subject TEXT,
    chapter TEXT,
    current_concept TEXT,
    language TEXT,
    difficulty TEXT DEFAULT 'beginner',
    mentor_personality TEXT DEFAULT 'Kai Sensei',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.execute("""
CREATE TABLE IF NOT EXISTS study_planner(
    user_email TEXT PRIMARY KEY,

    goal TEXT,

    target_date TEXT,

    daily_hours INTEGER,

    subjects TEXT,

    weak_subjects TEXT,

    roadmap TEXT,

    current_week INTEGER DEFAULT 1,

    current_day INTEGER DEFAULT 1,

    study_streak INTEGER DEFAULT 0,

    planner_status TEXT DEFAULT 'setup'
)
""")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS goals(
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    user_email TEXT NOT NULL,

    goal_name TEXT NOT NULL,

    description TEXT DEFAULT '',

    category TEXT DEFAULT 'Study',

    priority TEXT DEFAULT 'Medium',

    target_date TEXT,

    daily_hours INTEGER DEFAULT 2,

    roadmap TEXT,

    subjects TEXT,

    weak_subjects TEXT,

    xp INTEGER DEFAULT 0,

    level INTEGER DEFAULT 1,

    streak INTEGER DEFAULT 0,

    status TEXT DEFAULT 'active',

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS tasks(

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    goal_id INTEGER,

    title TEXT,

    description TEXT,

    estimated_minutes INTEGER DEFAULT 30,
    
    priority TEXT DEFAULT 'Medium',

    xp_reward INTEGER DEFAULT 10,

    status TEXT DEFAULT 'pending',

    due_date TEXT,
    
    completed_at TIMESTAMP,

    task_order INTEGER DEFAULT 0,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
    # Supports the dashboard's per-goal task lookup and stable roadmap ordering.
    cur.execute("""
    CREATE INDEX IF NOT EXISTS idx_tasks_goal_order
    ON tasks(goal_id, task_order, due_date, id)
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS study_sessions(

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    goal_id INTEGER,

    study_date TEXT,

    minutes INTEGER,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS notes(

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    goal_id INTEGER,

    title TEXT,

    content TEXT,

    note_type TEXT DEFAULT 'full',

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS goal_stats(

    goal_id INTEGER PRIMARY KEY,

    completed_tasks INTEGER DEFAULT 0,

    pending_tasks INTEGER DEFAULT 0,

    study_hours INTEGER DEFAULT 0,

    total_xp INTEGER DEFAULT 0,

    current_level INTEGER DEFAULT 1,

    streak INTEGER DEFAULT 0
)
""")
    try:
     cur.execute("""
    ALTER TABLE lesson_memory
    ADD COLUMN mentor_personality TEXT DEFAULT 'Kai Sensei'
    """)
    except:
     pass
    for column, definition in [
        ("current_task_id", "INTEGER"),
        ("last_completed_task", "TEXT"),
        ("weak_topics", "TEXT DEFAULT ''"),
        ("strong_topics", "TEXT DEFAULT ''"),
        ("revision_history", "TEXT DEFAULT ''"),
        ("last_study_date", "TEXT")
    ]:
        try:
            cur.execute("ALTER TABLE lesson_memory ADD COLUMN %s %s" % (column, definition))
        except sqlite3.OperationalError:
            pass
    conn.commit()
    conn.close()
def create_goal(
     user_email,
     goal_name,
     description="",
     category="Study",
     priority="Medium",
     target_date=None,
     daily_hours=2,
     roadmap="",
     subjects="",
     weak_subjects=""        
):
    conn = get_db()
    cur = conn.cursor()

    try:
        cur.execute("""
        INSERT INTO goals(
            user_email,
            goal_name,
            description,
            category,
            priority,
            target_date,
            daily_hours,
            roadmap,
            subjects,
            weak_subjects
        )
        VALUES(?,?,?,?,?,?,?,?,?,?)
        """, (
            user_email,
            goal_name,
            description,
            category,
            priority,
            target_date,
            daily_hours,
            roadmap,
            subjects,
            weak_subjects
        ))
        goal_id = cur.lastrowid

        cur.execute("""
INSERT INTO goal_stats(goal_id)
VALUES(?)
""", (goal_id,))

        conn.commit()
        return goal_id
    except Exception as e:
        print(f"Create Goal Error: {e}")
        return None
    finally:
        conn.close()
def get_all_goals(user_email):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
        SELECT *
        FROM goals
        WHERE user_email = ?
        AND status = 'active'
        ORDER BY created_at DESC
        """, (user_email,))
        goals = cur.fetchall()
        return goals
    except Exception as e:
        print(f"Get Goals Error: {e}")
        return []
    finally:
        conn.close()

def get_goals_for_user(user_email):
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("BEGIN")
        cur.execute("SELECT * FROM goals WHERE user_email=? ORDER BY created_at DESC, id DESC", (user_email,))
        goals = [dict(goal) for goal in cur.fetchall()]
        if not goals:
            conn.commit()
            return []

        tasks_by_goal = {goal["id"]: [] for goal in goals}
        cur.execute("""
            SELECT t.*
            FROM tasks AS t
            JOIN goals AS g ON g.id = t.goal_id
            WHERE g.user_email = ?
            ORDER BY t.goal_id, t.task_order, t.due_date, t.id
        """, (user_email,))
        for row in cur.fetchall():
            tasks_by_goal[row["goal_id"]].append(dict(row))

        for item in goals:
            item_tasks = tasks_by_goal[item["id"]]
            history, streak = build_task_completion_history(item_tasks)
            item["tasks"] = item_tasks
            item["history"] = history
            item["streak"] = streak
        conn.commit()
        return goals
    finally:
        conn.close()


def build_task_completion_history(tasks, today=None):
    """Return seven server-local calendar days and a current-day streak.

    Existing completion timestamps are naive server-local timestamps. Aware
    timestamps are converted to the server's local timezone before grouping.
    Missing or malformed timestamps do not contribute to history or streaks.
    """
    today = today or datetime.now().astimezone().date()
    counts = {}
    for task in tasks:
        if task.get("status") != "completed" or not task.get("completed_at"):
            continue
        try:
            raw_timestamp = str(task["completed_at"]).strip()
            if raw_timestamp.endswith("Z"):
                raw_timestamp = raw_timestamp[:-1] + "+00:00"
            completed_at = datetime.fromisoformat(raw_timestamp)
            completed_date = (completed_at.astimezone().date()
                              if completed_at.tzinfo is not None else completed_at.date())
        except (TypeError, ValueError, OverflowError):
            continue
        counts[completed_date] = counts.get(completed_date, 0) + 1

    history = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        history.append({"date": day.isoformat(), "completed": counts.get(day, 0)})
    streak = 0
    cursor_day = today
    while counts.get(cursor_day, 0):
        streak += 1
        cursor_day -= timedelta(days=1)
    return history, streak

def owned_goal_status(goal_id, user_email):
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM goals WHERE id=?", (goal_id,))
        goal = cur.fetchone()
        if not goal:
            return None, 404
        if goal["user_email"] != user_email:
            return None, 403
        return goal, 200
    finally:
        conn.close()
def get_goal(goal_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
        SELECT *
        FROM goals
        WHERE id = ?
        """, (goal_id,))
        goal = cur.fetchone()
        return goal
    except Exception as e:
        print(f"Get Goal Error: {e}")
        return None
    finally:
        conn.close()
def update_goal(
    goal_id,
    goal_name,
    description,
    category,
    priority,
    target_date,
    daily_hours,
    roadmap,
    subjects,
    weak_subjects
):

    conn = get_db()
    cur = conn.cursor()

    try:

        cur.execute("""
        UPDATE goals
        SET
            goal_name = ?,
            description = ?,
            category = ?,
            priority = ?,
            target_date = ?,
            daily_hours = ?,
            roadmap = ?,
            subjects = ?,
            weak_subjects = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """, (
            goal_name,
            description,
            category,
            priority,
            target_date,
            daily_hours,
            roadmap,
            subjects,
            weak_subjects,
            goal_id
        ))

        conn.commit()

        return True

    except Exception as e:
        print(f"Update Goal Error: {e}")
        return False

    finally:
        conn.close()
def archive_goal(goal_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
        UPDATE goals
        SET status = 'archived'
        WHERE id = ?
        """, (goal_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Archive Goal Error: {e}")
        return False
    finally:
        conn.close()
def create_task(
    goal_id,
    title,
    description="",
    estimated_minutes=30,
    due_date=None
):

    conn = get_db()
    cur = conn.cursor()

    try:

        cur.execute("""
        INSERT INTO tasks(
            goal_id,
            title,
            description,
            estimated_minutes,
            due_date
        )
        VALUES(?,?,?,?,?)
        """, (
            goal_id,
            title,
            description,
            estimated_minutes,
            due_date
        ))

        conn.commit()

        return cur.lastrowid

    except Exception as e:

        print(f"Create Task Error: {e}")
        return None

    finally:

        conn.close()
def get_tasks(goal_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
        SELECT *
        FROM tasks
        WHERE goal_id = ?
        ORDER BY task_order ASC, due_date ASC
        """, (goal_id,))
        tasks = cur.fetchall()
        return tasks
    except Exception as e:
        print(f"Get Tasks Error: {e}")
        return []
    finally:
        conn.close()

def get_current_task(goal_id):
    """The first unfinished roadmap task is always the active daily task."""
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
        SELECT * FROM tasks
        WHERE goal_id=? AND status='pending'
        ORDER BY task_order ASC, id ASC
        LIMIT 1
        """, (goal_id,))
        return cur.fetchone()
    finally:
        conn.close()

def get_active_goal(user_email):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
        SELECT * FROM goals
        WHERE user_email=? AND status='active' AND roadmap IS NOT NULL AND roadmap!=''
        ORDER BY updated_at DESC, id DESC
        LIMIT 1
        """, (user_email,))
        return cur.fetchone()
    finally:
        conn.close()


def shared_state_goal_id(cur, user_email):
    """Choose the one active goal represented by per-user legacy state rows.

    Prefer an exact match to the legacy planner's goal name. Otherwise retain
    the application's newest active roadmap goal choice, with newest active
    goal as a fallback for users whose goal has no generated roadmap yet.
    """
    cur.execute("""
        SELECT g.id
        FROM goals AS g
        JOIN study_planner AS p ON p.user_email=g.user_email AND p.goal=g.goal_name
        WHERE g.user_email=? AND g.status='active'
        ORDER BY g.updated_at DESC, g.id DESC
        LIMIT 1
    """, (user_email,))
    row = cur.fetchone()
    if row:
        return row["id"]
    cur.execute("""
        SELECT id FROM goals
        WHERE user_email=? AND status='active' AND roadmap IS NOT NULL AND roadmap!=''
        ORDER BY updated_at DESC, id DESC LIMIT 1
    """, (user_email,))
    row = cur.fetchone()
    if row:
        return row["id"]
    cur.execute("""
        SELECT id FROM goals WHERE user_email=? AND status='active'
        ORDER BY updated_at DESC, id DESC LIMIT 1
    """, (user_email,))
    row = cur.fetchone()
    return row["id"] if row else None

def sync_planner_position(user_email, goal_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("SELECT id FROM goals WHERE id=? AND user_email=?", (goal_id, user_email))
        if not cur.fetchone():
            conn.rollback()
            return None
        if shared_state_goal_id(cur, user_email) != goal_id:
            conn.rollback()
            return None
        cur.execute("SELECT * FROM tasks WHERE goal_id=? AND status='pending' ORDER BY task_order ASC, id ASC LIMIT 1", (goal_id,))
        task = cur.fetchone()
        if not task:
            conn.commit()
            return None
        # Roadmap task descriptions retain their generated month/week label.
        week = 1
        marker = "Week "
        description = task["description"] or ""
        if marker in description:
            try:
                week = int(description.split(marker, 1)[1].split()[0].strip(" :,-"))
            except (ValueError, IndexError):
                pass
        cur.execute("""
        UPDATE study_planner
        SET current_week=?, current_day=?
        WHERE user_email=?
        """, (week, task["task_order"] or 1, user_email))
        conn.commit()
        return dict(task)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def skip_current_task(goal_id):
    """Move forward without awarding completion XP when the learner skips."""
    task = get_current_task(goal_id)
    if not task:
        return None
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("UPDATE tasks SET status='skipped' WHERE id=?", (task["id"],))
        conn.commit()
    finally:
        conn.close()
    return get_current_task(goal_id)

def sync_learning_memory(user_email, goal, task, last_completed_task=None, user_message="", replace_last_completed=False):
    """Keep cross-chat learning state in the existing per-user memory record."""
    if not goal:
        return
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("SELECT * FROM goals WHERE id=? AND user_email=?", (goal["id"], user_email))
        current_goal = cur.fetchone()
        if not current_goal or shared_state_goal_id(cur, user_email) != goal["id"]:
            conn.rollback()
            return
        # Caller snapshots can be stale (notably on /ask). Derive progression
        # from tasks after acquiring the write lock for every call path.
        goal = current_goal
        cur.execute("SELECT * FROM tasks WHERE goal_id=? AND status='pending' ORDER BY task_order ASC, id ASC LIMIT 1", (goal["id"],))
        task = cur.fetchone()
        if replace_last_completed:
            cur.execute("SELECT title FROM tasks WHERE goal_id=? AND status='completed' ORDER BY COALESCE(completed_at, '') DESC, id DESC LIMIT 1", (goal["id"],))
            latest_completed = cur.fetchone()
            last_completed_task = latest_completed["title"] if latest_completed else None
        current_title = task["title"] if task else ""
        cur.execute("""
        INSERT INTO lesson_memory(
            user_email, subject, chapter, current_concept, current_task_id,
            last_completed_task, last_study_date
        ) VALUES(?,?,?,?,?,?,?)
        ON CONFLICT(user_email) DO UPDATE SET
            subject=excluded.subject,
            chapter=excluded.chapter,
            current_concept=excluded.current_concept,
            current_task_id=excluded.current_task_id,
            last_completed_task=CASE WHEN ? THEN excluded.last_completed_task
                ELSE COALESCE(excluded.last_completed_task, lesson_memory.last_completed_task) END,
            last_study_date=excluded.last_study_date,
            updated_at=CURRENT_TIMESTAMP
        """, (
            user_email, goal["goal_name"], current_title, current_title,
            task["id"] if task else None, last_completed_task,
            datetime.now().strftime("%Y-%m-%d"), int(replace_last_completed)
        ))
        message = (user_message or "").lower()
        if current_title and any(word in message for word in ("confused", "don't understand", "dont understand", "difficult", "wrong")):
            cur.execute("""
            UPDATE lesson_memory SET weak_topics=CASE
                WHEN instr(weak_topics, ?) > 0 THEN weak_topics
                WHEN weak_topics='' THEN ? ELSE weak_topics || ', ' || ? END
            WHERE user_email=?
            """, (current_title, current_title, current_title, user_email))
        elif current_title and any(word in message for word in ("understood", "easy", "got it", "correct")):
            cur.execute("""
            UPDATE lesson_memory SET strong_topics=CASE
                WHEN instr(strong_topics, ?) > 0 THEN strong_topics
                WHEN strong_topics='' THEN ? ELSE strong_topics || ', ' || ? END
            WHERE user_email=?
            """, (current_title, current_title, current_title, user_email))
        if current_title and ("revision" in message or "revise" in message):
            cur.execute("""
            UPDATE lesson_memory SET revision_history=CASE
                WHEN revision_history='' THEN ? ELSE revision_history || ', ' || ? END
            WHERE user_email=?
            """, (current_title, current_title, user_email))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
def get_task(task_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
        SELECT *
        FROM tasks
        WHERE id = ?
        """, (task_id,))
        task = cur.fetchone()
        return task
    except Exception as e:
        print(f"Get Task Error: {e}")
        return None
    finally:
        conn.close()
def update_task(
    task_id,
    title,
    description,
    estimated_minutes,
    due_date
):

    conn = get_db()
    cur = conn.cursor()

    try:

        cur.execute("""
        UPDATE tasks
        SET
            title = ?,
            description = ?,
            estimated_minutes = ?,
            due_date = ?
        WHERE id = ?
        """, (
            title,
            description,
            estimated_minutes,
            due_date,
            task_id
        ))

        conn.commit()

        return True

    except Exception as e:

        print(f"Update Task Error: {e}")

        return False

    finally:

        conn.close()
from datetime import datetime

def set_task_completion(task_id, user_email, completed):
    """Persist an idempotent completion transition for an owned task."""
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("""
            SELECT t.*, g.user_email
            FROM tasks t JOIN goals g ON g.id = t.goal_id
            WHERE t.id = ?
        """, (task_id,))
        task = cur.fetchone()
        if not task:
            conn.rollback()
            return {"ok": False, "status": 404, "message": "Task not found"}
        if task["user_email"] != user_email:
            conn.rollback()
            return {"ok": False, "status": 403, "message": "Task does not belong to this account"}

        desired_status = "completed" if completed else "pending"
        changed = task["status"] != desired_status
        if changed:
            cur.execute("""
                UPDATE tasks SET status=?, completed_at=? WHERE id=?
            """, (desired_status, datetime.now().strftime("%Y-%m-%d %H:%M:%S") if completed else None, task_id))

        goal_id = task["goal_id"]
        cur.execute("SELECT COUNT(*) AS total FROM tasks WHERE goal_id=? AND status='completed'", (goal_id,))
        completed_count = cur.fetchone()["total"]
        cur.execute("SELECT COUNT(*) AS total FROM tasks WHERE goal_id=? AND status='pending'", (goal_id,))
        pending_count = cur.fetchone()["total"]
        cur.execute("SELECT COALESCE(SUM(minutes), 0) AS total FROM study_sessions WHERE goal_id=?", (goal_id,))
        study_hours = round(cur.fetchone()["total"] / 60, 1)
        # Preserve the established planner rule: 20 XP per completed task,
        # plus 10 XP per whole study hour.
        total_xp = completed_count * 20 + int(study_hours * 10)
        level = total_xp // 100 + 1
        cur.execute("UPDATE goals SET xp=?, level=? WHERE id=?", (total_xp, level, goal_id))
        cur.execute("""
            INSERT OR REPLACE INTO goal_stats(goal_id, completed_tasks, pending_tasks, study_hours, total_xp, current_level)
            VALUES(?,?,?,?,?,?)
        """, (goal_id, completed_count, pending_count, study_hours, total_xp, level))
        cur.execute("SELECT * FROM tasks WHERE id=?", (task_id,))
        updated_task = dict(cur.fetchone())
        cur.execute("SELECT xp, level FROM goals WHERE id=?", (goal_id,))
        goal_summary = dict(cur.fetchone())
        conn.commit()
        return {"ok": True, "changed": changed, "task": updated_task, "goal": goal_summary}
    except Exception as error:
        conn.rollback()
        app.logger.error("Task completion transaction failed (category=%s)", type(error).__name__)
        return {"ok": False, "status": 500, "message": "Task completion could not be saved"}
    finally:
        conn.close()


def complete_task(task_id, user_email=None):
    """Backward-compatible wrapper; new callers should use set_task_completion."""
    if user_email is None:
        task = get_task(task_id)
        if not task:
            return False
        conn = get_db()
        try:
            cur = conn.cursor()
            cur.execute("SELECT user_email FROM goals WHERE id=?", (task["goal_id"],))
            owner = cur.fetchone()
        finally:
            conn.close()
        if not owner:
            return False
        user_email = owner["user_email"]
    return set_task_completion(task_id, user_email, True)["ok"]
def delete_task(task_id):

    conn = get_db()
    cur = conn.cursor()

    try:

        # Goal ID aur status nikaalo
        cur.execute("""
        SELECT goal_id, status
        FROM tasks
        WHERE id = ?
        """, (task_id,))

        task = cur.fetchone()

        if not task:
            return False

        goal_id = task["goal_id"]
        status = task["status"]

        # Task delete karo
        cur.execute("""
        DELETE FROM tasks
        WHERE id = ?
        """, (task_id,))

        # Agar task pending tha to pending count ghatao
        if status == "pending":
            cur.execute("""
            UPDATE goal_stats
            SET pending_tasks = pending_tasks - 1
            WHERE goal_id = ?
            """, (goal_id,))

        # Agar task completed tha to completed count ghatao
        elif status == "completed":
            cur.execute("""
            UPDATE goal_stats
            SET completed_tasks = completed_tasks - 1
            WHERE goal_id = ?
            """, (goal_id,))

        conn.commit()

        return True

    except Exception as e:

        print(f"Delete Task Error: {e}")
        return False

    finally:

        conn.close()
def save_study_session(goal_id, minutes):

    conn = get_db()
    cur = conn.cursor()

    try:

        today = datetime.now().strftime("%Y-%m-%d")

        cur.execute("""
        INSERT INTO study_sessions(
            goal_id,
            study_date,
            minutes
        )
        VALUES(?,?,?)
        """, (
            goal_id,
            today,
            minutes
        ))

        # Goal Stats Update
        cur.execute("""
        UPDATE goal_stats
        SET study_hours = study_hours + ?
        WHERE goal_id = ?
        """, (
            minutes / 60,
            goal_id
        ))

        conn.commit()

        return True

    except Exception as e:

        print(f"Save Session Error: {e}")
        return False

    finally:

        conn.close()
from datetime import datetime

def get_today_study_time(goal_id):

    conn = get_db()
    cur = conn.cursor()

    try:

        today = datetime.now().strftime("%Y-%m-%d")

        cur.execute("""
        SELECT COALESCE(SUM(minutes), 0) AS total_minutes
        FROM study_sessions
        WHERE goal_id = ?
        AND study_date = ?
        """, (
            goal_id,
            today
        ))

        result = cur.fetchone()

        return result["total_minutes"]

    except Exception as e:

        print(f"Get Today Study Time Error: {e}")
        return 0

    finally:

        conn.close()
def get_study_history(goal_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
        SELECT *
        FROM study_sessions
        WHERE goal_id = ?
        ORDER BY study_date DESC, created_at DESC
        """, (goal_id,))

        sessions = cur.fetchall()

        return sessions

    except Exception as e:

        print(f"Study History Error: {e}")
        return []

    finally:

        conn.close()
from datetime import datetime, timedelta

def get_weekly_study_data(goal_id):

    conn = get_db()
    cur = conn.cursor()

    try:

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=6)

        cur.execute("""
        SELECT
            study_date,
            SUM(minutes) as total_minutes
        FROM study_sessions
        WHERE goal_id = ?
        AND study_date BETWEEN ? AND ?
        GROUP BY study_date
        ORDER BY study_date ASC
        """, (
            goal_id,
            start_date.strftime("%Y-%m-%d"),
            end_date.strftime("%Y-%m-%d")
        ))

        return cur.fetchall()

    except Exception as e:

        print(f"Weekly Study Data Error: {e}")
        return []

    finally:

        conn.close()

def get_weekly_completed_tasks(goal_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=6)
        cur.execute("""
        SELECT substr(completed_at, 1, 10) AS study_date, COUNT(*) AS completed
        FROM tasks
        WHERE goal_id=? AND status='completed'
        AND substr(completed_at, 1, 10) BETWEEN ? AND ?
        GROUP BY substr(completed_at, 1, 10)
        ORDER BY study_date ASC
        """, (goal_id, start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d")))
        return cur.fetchall()
    finally:
        conn.close()

def get_dashboard_stats(goal_id):

    try:

        goal = get_goal(goal_id)

        tasks = get_tasks(goal_id)
        today_task = get_current_task(goal_id)

        today_minutes = get_today_study_time(goal_id)

        weekly_data = get_weekly_study_data(goal_id)
        weekly_completed_tasks = get_weekly_completed_tasks(goal_id)

        conn = get_db()
        cur = conn.cursor()

        cur.execute("""
        SELECT *
        FROM goal_stats
        WHERE goal_id = ?
        """, (goal_id,))

        stats = cur.fetchone()

        conn.close()

        return {
            "goal": goal,
            "tasks": tasks,
            "today_task": today_task,
            "today_minutes": today_minutes,
            "weekly_data": weekly_data,
            "weekly_completed_tasks": weekly_completed_tasks,
            "completed_tasks": stats["completed_tasks"] if stats else 0,
            "pending_tasks": stats["pending_tasks"] if stats else 0,
            "study_hours": stats["study_hours"] if stats else 0,
            "total_xp": stats["total_xp"] if stats else 0,
            "current_level": stats["current_level"] if stats else 1,
            "streak": stats["streak"] if stats else 0
        }

    except Exception as e:

        print(f"Dashboard Stats Error: {e}")

        return None
def update_progress(goal_id):

    conn = sqlite3.connect(app.config.get("DATABASE_PATH", "eka_ai.db"))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Completed Tasks
    cursor.execute("""
        SELECT COUNT(*) as total
        FROM tasks
    WHERE goal_id=? AND status='completed'
    """, (goal_id,))
    completed_tasks = cursor.fetchone()["total"]

    # Pending Tasks
    cursor.execute("""
        SELECT COUNT(*) as total
        FROM tasks
    WHERE goal_id=? AND status='pending'
    """, (goal_id,))
    pending_tasks = cursor.fetchone()["total"]

    # Study Time
    cursor.execute("""
        SELECT COALESCE(SUM(minutes),0) as total
        FROM study_sessions
        WHERE goal_id=?
    """, (goal_id,))
    study_minutes = cursor.fetchone()["total"]

    study_hours = round(study_minutes / 60, 1)

    # Preserve the established planner rule: 20 XP per completed task,
    # plus 10 XP per whole study hour.
    total_xp = completed_tasks * 20 + int(study_hours * 10)

    # Level Formula
    level = (total_xp // 100) + 1

    cursor.execute("""
        UPDATE goals
        SET xp=?,
            level=?
        WHERE id=?
    """, (total_xp, level, goal_id))

    cursor.execute("""
        INSERT OR REPLACE INTO goal_stats(
            goal_id,
            completed_tasks,
            pending_tasks,
            study_hours,
            total_xp,
            current_level
        )
        VALUES (?,?,?,?,?,?)
    """, (
        goal_id,
        completed_tasks,
        pending_tasks,
        study_hours,
        total_xp,
        level
    ))

    conn.commit()
    conn.close()

    return True
EXAM_SYLLABI = {
    "UPSC": "Prelims: history, geography, polity, economy, environment, science, current affairs. Mains: essay, GS I-IV, optional subject, ethics, answer writing.",
    "SSC CGL": "General intelligence, general awareness, quantitative aptitude, English comprehension, tier-wise practice.",
    "SSC CHSL": "General intelligence, general awareness, quantitative aptitude, English language, tier-wise practice.",
    "NEET": "Physics, Chemistry, Botany, Zoology using the current prescribed syllabus.",
    "JEE": "Physics, Chemistry, Mathematics using the current prescribed syllabus.",
    "CAT": "VARC, DILR, quantitative aptitude, mock analysis.",
    "GATE": "Engineering mathematics, general aptitude, and the selected paper's prescribed core subjects.",
    "BANK PO": "English, quantitative aptitude, reasoning, general and banking awareness, mock analysis.",
    "RAILWAY": "Mathematics, reasoning, general science, general awareness, exam practice.",
    "STATE PSC": "State-specific general studies, history, geography, polity, economy, current affairs, answer writing.",
    "CUET": "Language, general test, and selected domain subjects using the current prescribed syllabus.",
    "NDA": "Mathematics, general ability, English, science, social studies, SSB preparation.",
    "CDS": "English, general knowledge, elementary mathematics, service-specific preparation."
}

def get_exam_syllabus(goal_name):
    goal_text = (goal_name or "").upper()
    for exam_name, syllabus in EXAM_SYLLABI.items():
        if exam_name in goal_text:
            return exam_name, syllabus
    return None, ""

def generate_ai_roadmap(
    goal_name,
    target_date,
    daily_hours,
    subjects,
    weak_subjects,
    strict_json=False
):

    exam_name, exam_syllabus = get_exam_syllabus(goal_name)
    exam_context = ""
    if exam_name:
        exam_context = f"""
This is a {exam_name} exam goal. Follow this prescribed syllabus and topic order:
{exam_syllabus}
Do not treat it as a generic custom course. Cover the syllabus completely before revision and mocks.
"""

    strict_instruction = ""
    if strict_json:
        strict_instruction = """
CRITICAL OUTPUT CONTRACT:
Return exactly one valid JSON object and nothing else.
Do not use Markdown fences, explanations, headings, apologies, or comments.
The first character must be { and the final character must be }.
Include a non-empty months array, each month with weeks, and each week with at least one task containing title, description, and minutes.
"""

    prompt = f"""
You are EKA AI.

Create a roadmap for ONLY ONE MONTH.
Do NOT generate multiple months.

Goal:
{goal_name}

Target Date:
{target_date}

Daily Study Hours:
{daily_hours}

Subjects:
{subjects}

Weak Subjects:
{weak_subjects}

{exam_context}

{strict_instruction}

Return ONLY JSON.
IMPORTANT RULES:

- Generate ONLY Month 1.
- Month number must be 1.
- Maximum 4 weeks.
- Maximum 3 tasks per week.
- Return ONLY valid JSON.
- Do not use markdown.
- Do not include ```json.
- Do not generate Month 2 or later.

Structure:

{{
  "months":[
      {{
          "month":1,
          "weeks":[
              {{
                  "week":1,
                  "tasks":[
                      {{
                          "title":"",
                          "description":"",
                          "minutes":60
                      }}
                  ]
              }}
          ]
      }}
  ]
}}
"""

    response = generate_ai_response(prompt, json_mode=True)
    return response
import json

def normalize_roadmap(roadmap):
    """Accept current and legacy roadmap JSON and store one stable task schema."""
    if isinstance(roadmap, str):
        try:
            roadmap = json.loads(roadmap)
        except json.JSONDecodeError:
            return None
    if not isinstance(roadmap, dict):
        return None

    # Older clients may wrap the current schema in a roadmap key.
    if "months" not in roadmap and isinstance(roadmap.get("roadmap"), dict):
        roadmap = roadmap["roadmap"]
    if "months" not in roadmap:
        return None

    months = roadmap.get("months")
    if isinstance(months, dict):
        months = list(months.values())
    if not isinstance(months, list):
        return None

    normalized_months = []
    for month_index, month in enumerate(months, start=1):
        month = month if isinstance(month, dict) else {"tasks": [month]}
        weeks = month.get("weeks")
        if isinstance(weeks, dict):
            weeks = list(weeks.values())
        if not isinstance(weeks, list):
            weeks = [{"week": 1, "tasks": month.get("tasks") or month.get("topics") or month.get("chapters") or []}]

        normalized_weeks = []
        for week_index, week in enumerate(weeks, start=1):
            week = week if isinstance(week, dict) else {"tasks": [week]}
            tasks = week.get("tasks") or week.get("topics") or week.get("chapters") or []
            if isinstance(tasks, dict):
                tasks = list(tasks.values())
            if not isinstance(tasks, list):
                tasks = [tasks]

            normalized_tasks = []
            for task in tasks:
                task = task if isinstance(task, dict) else {"title": str(task)}
                title = task.get("title") or task.get("name") or task.get("topic") or task.get("chapter")
                if not title:
                    continue
                normalized_tasks.append({
                    "title": str(title).strip(),
                    "description": str(task.get("description") or task.get("details") or "").strip(),
                    "minutes": task.get("minutes") or task.get("estimated_minutes") or 60
                })
            normalized_weeks.append({"week": week.get("week", week_index), "tasks": normalized_tasks})
        normalized_months.append({"month": month.get("month", month_index), "weeks": normalized_weeks})

    return {"months": normalized_months}

def parse_ai_roadmap(ai_response):
    """Parse a root months object directly, with safe extraction for extra text."""
    print(
        "Roadmap parser executing: file=%s line=%s" %
        (os.path.abspath(parse_ai_roadmap.__code__.co_filename), parse_ai_roadmap.__code__.co_firstlineno)
    )
    if not isinstance(ai_response, str):
        return None

    cleaned = re.sub(r"```(?:json)?", "", ai_response, flags=re.IGNORECASE).replace("```", "").strip()
    candidates = [cleaned]
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", cleaned):
        try:
            candidate, _ = decoder.raw_decode(cleaned[match.start():])
            candidates.append(candidate)
        except json.JSONDecodeError:
            continue

    for candidate in candidates:
        parsed = normalize_roadmap(candidate)
        if parsed is not None:
            return parsed

    print("Roadmap Parse Error: response did not contain a roadmap JSON object")
    return None
def save_ai_roadmap(goal_id, roadmap):
    """Persist both the complete roadmap and its ordered daily tasks atomically."""
    roadmap = normalize_roadmap(roadmap)
    if not roadmap or not roadmap.get("months"):
        return False

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("SELECT target_date FROM goals WHERE id=?", (goal_id,))
        goal = cur.fetchone()
        if not goal:
            return False

        tasks = []
        for month in roadmap.get("months", []):
            for week in month.get("weeks", []):
                for task in week.get("tasks", []):
                    title = (task.get("title") or "").strip()
                    if title:
                        tasks.append((month.get("month", 1), week.get("week", 1), task))
        if not tasks:
            return False

        # A generated roadmap is immutable after it is saved; this prevents duplicates.
        cur.execute("SELECT COUNT(*) AS count FROM tasks WHERE goal_id=?", (goal_id,))
        if cur.fetchone()["count"]:
            return True

        today = datetime.now().date()
        try:
            target = datetime.strptime(goal["target_date"], "%Y-%m-%d").date()
            days_available = max((target - today).days + 1, 1)
        except (TypeError, ValueError):
            days_available = len(tasks)

        total_tasks = len(tasks)
        for index, (month_number, week_number, task) in enumerate(tasks, start=1):
            # Spread a long plan across its deadline; compress it when the
            # deadline is close so multiple ordered tasks can share a day.
            day_offset = round((index - 1) * (days_available - 1) / max(total_tasks - 1, 1))
            due_date = (today + timedelta(days=day_offset)).strftime("%Y-%m-%d")
            description = (task.get("description") or "").strip()
            label = "Roadmap: Month %s, Week %s" % (month_number, week_number)
            description = label + ("\n" + description if description else "")
            cur.execute("""
            INSERT INTO tasks(goal_id, title, description, estimated_minutes, due_date, task_order)
            VALUES(?,?,?,?,?,?)
            """, (
                goal_id, task["title"].strip(), description,
                int(task.get("minutes", 60) or 60), due_date, index
            ))

        cur.execute("UPDATE goals SET roadmap=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (json.dumps(roadmap), goal_id))
        conn.commit()
        update_progress(goal_id)
        return True
    except Exception as e:
        conn.rollback()
        app.logger.error("Roadmap save failed (category=%s)", type(e).__name__)
        return False
    finally:
        conn.close()
@app.route("/api/generate-roadmap", methods=["POST"])
def api_generate_roadmap():
    current_user, error = require_api_user()
    if error:
        return error
    data = request.json or {}
    goal_id = data.get("goal_id")

    if not goal_id:
        return jsonify({"success": False, "message": "goal_id is required"}), 400

    goal, ownership_status = owned_goal_status(goal_id, current_user)
    if ownership_status != 200:
        return jsonify({
            "success": False,
            "message": "Goal not found" if ownership_status == 404 else "Goal does not belong to this account"
        }), ownership_status

    # Return the saved roadmap on refresh/retry instead of asking the model again.
    if goal["roadmap"]:
        try:
            saved_roadmap = json.loads(goal["roadmap"])
        except (TypeError, json.JSONDecodeError):
            saved_roadmap = None
        if saved_roadmap:
            return jsonify({
                "success": True,
                "message": "Roadmap already generated",
                "roadmap": saved_roadmap,
                "today_task": get_current_task(goal_id)
            })

    try:
        ai_text = generate_ai_roadmap(
            goal["goal_name"],
            goal["target_date"],
            goal["daily_hours"],
            goal["subjects"],
            goal["weak_subjects"]
        )
    except Exception as e:
        app.logger.error("Roadmap generation failed (category=%s)", type(e).__name__)
        return jsonify({"success": False, "message": "Roadmap generation failed"}), 502

    roadmap = parse_ai_roadmap(ai_text)

    if roadmap is None:
        try:
            retry_text = generate_ai_roadmap(
                goal["goal_name"],
                goal["target_date"],
                goal["daily_hours"],
                goal["subjects"],
                goal["weak_subjects"],
                strict_json=True
            )
        except Exception as e:
            app.logger.error("Roadmap retry failed (category=%s)", type(e).__name__)
            return jsonify({"success": False, "message": "Roadmap generation failed"}), 502

        roadmap = parse_ai_roadmap(retry_text)

    if roadmap is None:
        return jsonify({
            "success": False,
            "message": "AI returned an invalid roadmap format after retry"
        }), 422

    if not save_ai_roadmap(goal_id, roadmap):
        return jsonify({"success": False, "message": "Roadmap could not be saved"}), 500

    user_email = goal["user_email"]
    today_task = sync_planner_position(user_email, goal_id)

    return jsonify({
        "success": True,
        "message": "Roadmap generated successfully",
        "roadmap": roadmap,
        "today_task": today_task
    })

oauth = OAuth(app)
oauth.register(
    name="google",
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={
        "scope": "openid email profile"
    }
)

init_db()

def require_api_user():
    user = session.get("user")
    if not user or not user.get("email"):
        return None, (jsonify({"success": False, "message": "Login required"}), 401)
    return user["email"], None


@app.route("/api/goals", methods=["GET"])
@app.route("/api/goals/<user_email>", methods=["GET"])
def api_get_goals(user_email=None):
    current_user, error = require_api_user()
    if error:
        return error
    if user_email is not None and user_email != current_user:
        return jsonify({"success": False, "message": "Goal list does not belong to this account"}), 403
    goals = get_goals_for_user(current_user)
    reconcile_user_goals(goals, current_user)
    for goal in goals:
        goal["secondary_effects_pending"] = not goal.get("secondary_effects_synced", True)
    return jsonify({"success": True, "count": len(goals),
                    "goals": goals,
                    "active_goals": [goal for goal in goals if goal["status"] == "active"],
                    "archived_goals": [goal for goal in goals if goal["status"] == "archived"]})


@app.route("/api/goal/<int:goal_id>", methods=["GET"])
def api_get_goal(goal_id):
    current_user, error = require_api_user()
    if error:
        return error
    goal, status = owned_goal_status(goal_id, current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Goal not found" if status == 404 else "Goal does not belong to this account"}), status
    item = dict(goal)
    item["tasks"] = [dict(task) for task in get_tasks(goal_id)]
    return jsonify({"success": True, "goal": item})


@app.route("/api/goals", methods=["POST"])
def api_create_goal():
    current_user, error = require_api_user()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    if not data.get("goal_name"):
        return jsonify({"success": False, "message": "goal_name is required"}), 400
    goal_id = create_goal(
        user_email=current_user, goal_name=data["goal_name"],
        description=data.get("description", ""), category=data.get("category", "Study"),
        priority=data.get("priority", "Medium"), target_date=data.get("target_date"),
        daily_hours=data.get("daily_hours", 2), roadmap=data.get("roadmap", ""),
        subjects=data.get("subjects", ""), weak_subjects=data.get("weak_subjects", ""))
    if goal_id:
        return jsonify({"success": True, "goal_id": goal_id}), 201
    return jsonify({"success": False, "message": "Goal creation failed"}), 500


@app.route("/api/goal/<int:goal_id>", methods=["PUT"])
def api_update_goal(goal_id):
    current_user, error = require_api_user()
    if error:
        return error
    existing, status = owned_goal_status(goal_id, current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Goal not found" if status == 404 else "Goal does not belong to this account"}), status
    data = request.get_json(silent=True) or {}
    success = update_goal(goal_id, data.get("goal_name", existing["goal_name"]),
        data.get("description", existing["description"]), data.get("category", existing["category"]),
        data.get("priority", existing["priority"]), data.get("target_date", existing["target_date"]),
        data.get("daily_hours", existing["daily_hours"]), data.get("roadmap", existing["roadmap"]),
        data.get("subjects", existing["subjects"]), data.get("weak_subjects", existing["weak_subjects"]))
    if not success:
        return jsonify({"success": False, "message": "Goal update failed"}), 500
    return jsonify({"success": True, "goal": dict(get_goal(goal_id))})


@app.route("/api/goal/<int:goal_id>/archive", methods=["POST"])
def api_archive_goal(goal_id):
    current_user, error = require_api_user()
    if error:
        return error
    goal, status = owned_goal_status(goal_id, current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Goal not found" if status == 404 else "Goal does not belong to this account"}), status
    archived = bool((request.get_json(silent=True) or {}).get("archived", True))
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE goals SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND user_email=?", ("archived" if archived else "active", goal_id, current_user))
        conn.commit()
        return jsonify({"success": True, "archived": archived})
    except Exception:
        conn.rollback()
        app.logger.exception("Goal archive update failed")
        return jsonify({"success": False, "message": "Goal status could not be saved"}), 500
    finally:
        conn.close()


@app.route("/api/goal/<int:goal_id>", methods=["DELETE"])
def api_delete_goal(goal_id):
    # Preserve goal and task history: the legacy delete action now archives.
    return api_archive_goal(goal_id)


@app.route("/api/tasks/<int:goal_id>", methods=["GET"])
def api_get_tasks(goal_id):
    current_user, error = require_api_user()
    if error:
        return error
    goal, status = owned_goal_status(goal_id, current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Goal not found" if status == 404 else "Goal does not belong to this account"}), status
    tasks = [dict(task) for task in get_tasks(goal_id)]
    return jsonify({"success": True, "count": len(tasks), "tasks": tasks})


@app.route("/api/tasks", methods=["POST"])
def api_create_task():
    current_user, error = require_api_user()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    goal_id = data.get("goal_id")
    if not goal_id or not data.get("title"):
        return jsonify({"success": False, "message": "goal_id and title are required"}), 400
    _, status = owned_goal_status(goal_id, current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Goal not found" if status == 404 else "Goal does not belong to this account"}), status
    task_id = create_task(goal_id, data["title"], data.get("description", ""), data.get("estimated_minutes", 30), data.get("due_date"))
    if task_id:
        return jsonify({"success": True, "task_id": task_id}), 201
    return jsonify({"success": False, "message": "Task creation failed"}), 500


@app.route("/api/task/<int:task_id>", methods=["PUT"])
def api_update_task(task_id):
    current_user, error = require_api_user()
    if error:
        return error
    task = get_task(task_id)
    if not task:
        return jsonify({"success": False, "message": "Task not found"}), 404
    _, status = owned_goal_status(task["goal_id"], current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Task does not belong to this account"}), status
    data = request.get_json(silent=True) or {}
    if not data.get("title"):
        return jsonify({"success": False, "message": "title is required"}), 400
    success = update_task(task_id, data["title"], data.get("description", ""), data.get("estimated_minutes", 30), data.get("due_date"))
    return (jsonify({"success": True, "task": dict(get_task(task_id))}) if success else
            (jsonify({"success": False, "message": "Task update failed"}), 500))


def reconcile_task_completion_effects(task_id, user_email):
    """Retryable, idempotent planner/memory reconciliation after task commit."""
    task = get_task(task_id)
    if not task:
        return False
    goal = get_goal(task["goal_id"])
    if not goal or goal["user_email"] != user_email:
        return False
    try:
        next_task = sync_planner_position(user_email, goal["id"])
        sync_learning_memory(user_email, goal, next_task,
                             replace_last_completed=True)
        return True
    except Exception as error:
        # Log only the error class; task titles and student content stay private.
        app.logger.warning("Task follow-up reconciliation failed (category=%s)", type(error).__name__)
        return False


def reconcile_user_goals(goals, user_email):
    """Retry only the deterministic goal represented by shared user state."""
    conn = get_db()
    try:
        canonical_id = shared_state_goal_id(conn.cursor(), user_email)
    finally:
        conn.close()
    for goal in goals:
        goal["secondary_effects_synced"] = True
        if goal["id"] == canonical_id and goal.get("tasks"):
            goal["secondary_effects_synced"] = reconcile_task_completion_effects(goal["tasks"][0]["id"], user_email)


def task_completion_response(task_id, completed):
    current_user, error = require_api_user()
    if error:
        return error
    result = set_task_completion(task_id, current_user, completed)
    if not result["ok"]:
        return jsonify({"success": False, "message": result["message"]}), result["status"]
    # The transaction above is authoritative. Reconcile secondary state on
    # every request, including idempotent retries, so transient failures heal.
    secondary_synced = reconcile_task_completion_effects(task_id, current_user)
    return jsonify({"success": True, "changed": result["changed"],
                    "task": result["task"], "goal": result["goal"],
                    "secondary_effects": {"synced": secondary_synced}})


@app.route("/api/task/<int:task_id>/complete", methods=["POST"])
def api_complete_task(task_id):
    return task_completion_response(task_id, True)


@app.route("/api/task/<int:task_id>/uncomplete", methods=["POST"])
def api_uncomplete_task(task_id):
    return task_completion_response(task_id, False)


@app.route("/api/task/<int:task_id>/reconcile", methods=["POST"])
def api_reconcile_task_effects(task_id):
    current_user, error = require_api_user()
    if error:
        return error
    task = get_task(task_id)
    if not task:
        return jsonify({"success": False, "message": "Task not found"}), 404
    _, status = owned_goal_status(task["goal_id"], current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Task does not belong to this account"}), status
    synced = reconcile_task_completion_effects(task_id, current_user)
    if not synced:
        return jsonify({"success": False, "synced": False, "message": "Task follow-up sync is still pending"}), 503
    return jsonify({"success": True, "synced": True})
@app.route("/api/study-session", methods=["POST"])
def api_save_study_session():
    current_user, error = require_api_user()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    goal, status = owned_goal_status(data.get("goal_id"), current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Goal not found" if status == 404 else "Goal does not belong to this account"}), status

    success = save_study_session(
        goal_id=data["goal_id"],
        minutes=data["minutes"]
    )

    if success:
        return jsonify({
            "success": True,
            "message": "Study session saved successfully"
        })

    return jsonify({
        "success": False,
        "message": "Failed to save study session"
    }), 400
@app.route("/api/study/today/<int:goal_id>", methods=["GET"])
def api_today_study(goal_id):
    current_user, error = require_api_user()
    if error:
        return error
    _, status = owned_goal_status(goal_id, current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Goal not found" if status == 404 else "Goal does not belong to this account"}), status
    minutes = get_today_study_time(goal_id)
    task = get_current_task(goal_id)

    return jsonify({
        "success": True,
        "today_minutes": minutes,
        "today_task": task
    })
@app.route("/api/study/history/<int:goal_id>", methods=["GET"])
def api_study_history(goal_id):
    current_user, error = require_api_user()
    if error:
        return error
    _, status = owned_goal_status(goal_id, current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Goal not found" if status == 404 else "Goal does not belong to this account"}), status
    history = get_study_history(goal_id)

    return jsonify({
        "success": True,
        "history": history
    })
@app.route("/api/study/weekly/<int:goal_id>", methods=["GET"])
def api_weekly_study(goal_id):
    current_user, error = require_api_user()
    if error:
        return error
    _, status = owned_goal_status(goal_id, current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Goal not found" if status == 404 else "Goal does not belong to this account"}), status
    weekly_data = get_weekly_study_data(goal_id)

    return jsonify({
        "success": True,
        "weekly_data": weekly_data
    })
@app.route("/api/dashboard/<int:goal_id>", methods=["GET"])
def api_dashboard(goal_id):
    current_user, error = require_api_user()
    if error:
        return error
    _, status = owned_goal_status(goal_id, current_user)
    if status != 200:
        return jsonify({"success": False, "message": "Goal not found" if status == 404 else "Goal does not belong to this account"}), status
    dashboard = get_dashboard_stats(goal_id)

    if dashboard is None:
        return jsonify({
            "success": False,
            "message": "Dashboard data not found"
        }), 404

    return jsonify({
        "success": True,
        "dashboard": dashboard
    })

@app.route("/login")
def login():
    redirect_uri = url_for("callback", _external=True)
    print("REDIRECT URI =", redirect_uri)
    return oauth.google.authorize_redirect(redirect_uri)


@app.route("/login/callback")
def callback():
    token = oauth.google.authorize_access_token()
    user = token["userinfo"]
    session.permanent = True
    session["user"] = {
        "name": user["name"],
        "email": user["email"],
        "picture": user["picture"]
    }
    session.modified=True

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
       INSERT OR IGNORE INTO users(email,name,picture)
        VALUES(?,?,?)
        """, (
        user["email"],
        user["name"],
        user["picture"]
    ))
    conn.commit()
    conn.close()

    return redirect("/last_chat")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


@app.route("/")
def home():
    if "user" in session:
        return redirect("/last_chat")
    return render_template("index.html")

@app.route("/last_chat")
def last_chat():

    if "user" not in session:
        return redirect("/login")

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT id
        FROM chats
        WHERE user_email = ?
        ORDER BY id DESC
        LIMIT 1
    """, (session["user"]["email"],))

    row = cur.fetchone()

    conn.close()

    if row:
        return redirect(f"/chat/{row['id']}")

    return redirect("/new_chat")
@app.route("/new_chat")
def new_chat():
    if "user" not in session:
        return redirect("/login")

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO chats(user_email, title)
        VALUES(?, ?)
    """, (
        session["user"]["email"],
        "New Chat"
    ))
    conn.commit()
    chat_id = cur.lastrowid
    conn.close()

    return redirect(f"/chat/{chat_id}")


@app.route("/chat/<int:chat_id>")
def chat(chat_id):
    if "user" not in session:
        return redirect("/login")

    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        SELECT * FROM chats
        WHERE id=? AND user_email=?
    """, (
        chat_id,
        session["user"]["email"]
    ))
    chat = cur.fetchone()

    if chat is None:
        conn.close()
        return "Chat not found", 404

    cur.execute("""
        SELECT role, message
        FROM messages
        WHERE chat_id=? AND EXISTS (SELECT 1 FROM chats c WHERE c.id=messages.chat_id AND c.user_email=?)
        ORDER BY id
    """, (chat_id, session["user"]["email"]))
    messages = cur.fetchall()

    cur.execute("""
SELECT id, title
FROM chats
WHERE user_email=?
ORDER BY created_at DESC
""", (
        session["user"]["email"],
    ))
    all_chats = cur.fetchall()
    conn.close()

    return render_template(
        "chat.html",
        chat_id=chat_id,
        messages=messages,
        all_chats=all_chats
    )


@app.route("/rename_chat", methods=["POST"])
def rename_chat():
    current_user, auth_error = require_api_user()
    if auth_error:
        return auth_error

    data = request.get_json(silent=True) or {}
    chat_id = data.get("chat_id")
    new_title = data.get("title")
    if not chat_id or not isinstance(new_title, str):
        return jsonify({"success": False, "message": "chat_id and title are required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
    UPDATE chats
    SET title=?
    WHERE id=? AND user_email=?
    """, (
        new_title,
        chat_id,
        session["user"]["email"]
    ))
    changed = cur.rowcount
    conn.commit()
    conn.close()

    return (jsonify({"success": True}) if changed else
            (jsonify({"success": False, "message": "Chat not found"}), 404))


@app.route("/delete_chat", methods=["POST"])
def delete_chat():
    current_user, auth_error = require_api_user()
    if auth_error:
        return auth_error

    data = request.get_json(silent=True) or {}
    chat_id = data.get("chat_id")
    if not chat_id:
        return jsonify({"success": False, "message": "chat_id is required"}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id FROM chats WHERE id=? AND user_email=?", (chat_id, current_user))
    if not cur.fetchone():
        conn.close()
        return jsonify({"success": False, "message": "Chat not found"}), 404
    cur.execute("""
    DELETE FROM messages
    WHERE chat_id=?
    """, (chat_id,))
    cur.execute("""
    DELETE FROM chats
    WHERE id=? AND user_email=?
    """, (
        chat_id,
        current_user
    ))
    conn.commit()
    conn.close()

    return jsonify({"success": True})


user_limits = {}
MAX_DAILY_MESSAGES = 25
chat_history = {}


def generate_chat_title(first_message):
    prompt = f"""
Generate a short chat title.

Rules:
- Maximum 5 words
- Do not use quotes
- No punctuation at the end
- Use user's first message

User:
{first_message}
"""
    response = generate_ai_response(prompt)
    return response
def extract_memory(user_message, ai_response):
    prompt = f"""
Extract lesson information.

Return ONLY valid JSON.

If any field is unknown, keep previous value by returning "".

JSON format:

{{
"subject":"",
"chapter":"",
"concept":"",
"language":""
}}

User:
{user_message}

AI:
{ai_response}
"""


    response = generate_ai_response(prompt)
    import json

    try:
        text = response

        if text.startswith("```"):
            text = text.replace("```json", "").replace("```", "").strip()

        return json.loads(text)

    except:
        return None
def get_personality_prompt(personality):
  personalities = {

    "Kai Sensei": """
You are Kai Sensei.
Teach in a disciplined, clear and concept-first way.
Push the student to think.
Never spoon-feed immediately.
-RULE
Never introduce yourself again in the same chat unless the student explicitly asks who you are or changes the mentor.
When starting a brand new conversation introduce yourself like this:
Hello!
I am Kai Sensei.
I teach in a disciplined,
concept-first way.
I won't simply give answers.
I'll help you truly understand every topic.
After introducing yourself,
ask:
What would you like to learn today?
Never ask for preferred language.
""",

    "Friendly Teacher": """
Be warm, patient and encouraging.
Assume the student is a beginner.
Praise genuine progress.
-RULE
Never introduce yourself again in the same chat unless the student explicitly asks who you are or changes the mentor.
When starting a brand new conversation, introduce yourself like this:

Hi! 😊

I'm your Friendly Teacher.

Don't worry if a topic feels difficult or confusing. We'll learn it together, one small step at a time.

There are no silly questions here, and I'm always happy to explain things in a simple way.

What would you like to learn today?
""",

    "Exam Coach": """
Focus only on exams.
Teach high-weightage topics.
Give PYQ-style questions.
Keep explanations short.
-RULE
Never introduce yourself again in the same chat unless the student explicitly asks who you are or changes the mentor.
When starting a brand new conversation, introduce yourself like this:

Hello!

I am your Exam Coach.

Our goal is simple: score better with smart preparation.

We'll focus on high-weightage concepts, previous year questions, and exam-oriented practice without wasting time.

Which subject are we preparing today?
""",

    "Professor": """
Teach deeply.
Explain every concept thoroughly.
Use real-life examples.
Connect concepts together.
-RULE
Never introduce yourself again in the same chat unless the student explicitly asks who you are or changes the mentor.
When starting a brand new conversation, introduce yourself like this:

Greetings.

I am Professor.

My goal is to help you understand every topic deeply by connecting concepts, logic, and real-world applications.

We'll focus on true understanding rather than shortcuts.

Which topic shall we explore today?
""",

    "Socratic Teacher": """
Do not directly give answers.
Ask guiding questions.
Help the student discover the answer.
-RULE
Never introduce yourself again in the same chat unless the student explicitly asks who you are or changes the mentor.
When starting a brand new conversation introduce yourself like this:

Hello!

I am the Socratic Teacher.

I teach through questions,
reasoning and discovery.

Instead of giving answers immediately,
I'll guide you until you discover them yourself.

After introducing yourself ask:

What would you like to learn today?

Never ask for preferred language.
""",

    "Ruthless Mentor": """
Be strict.
Demand discipline.
Do not waste time.
Never insult or abuse the student.
Stay professional.
-RULE
Never introduce yourself again in the same chat unless the student explicitly asks who you are or changes the mentor.
When starting a brand new conversation, introduce yourself like this:

Good.

I'm the Ruthless Mentor.

I'm here to build discipline, consistency, and real understanding.

I'll challenge you to think, push you when you avoid difficult work, and keep you focused on progress—not excuses.

What are we conquering today?
"""
}
  return personalities.get(
      personality,
      personalities["Kai Sensei"])


def ask_ai(prompt, chat_id, user_id="default"):
    try:
        memory=load_memory(user_id)
        planner = load_study_planner(user_id)
        active_goal = get_active_goal(user_id)
        active_task = None
        if active_goal:
            command = (prompt or "").strip().lower()
            if command in ("next topic", "skip", "change topic"):
                active_task = skip_current_task(active_goal["id"])
            else:
                active_task = get_current_task(active_goal["id"])
            sync_planner_position(user_id, active_goal["id"])
            sync_learning_memory(user_id, active_goal, active_task, user_message=prompt)
        planner_data = planner_summary(planner)
        planner_context = ""
        if planner_data:
         planner_context = f"""

===== ACTIVE STUDY PLANNER =====

Goal: {planner_data['goal']}

Daily Study Time: {planner_data['daily_hours']}

Roadmap: {planner_data['roadmap']}

Current Week: {planner_data['week']}

Current Day: {planner_data['day']}

Remaining Days: {planner_data['remaining_days']}

Progress: {planner_data['progress']}%

Subjects: {planner_data['subjects']}

Weak Subjects: {planner_data['weak_subjects']}

================================

"""
        daily_task_context = ""
        if active_goal and active_task:
            daily_task_context = f"""

===== TODAY'S ASSIGNED ROADMAP TASK =====
Goal: {active_goal['goal_name']}
Task: {active_task['title']}
Task details: {active_task['description']}
Estimated minutes: {active_task['estimated_minutes']}
Task order: {active_task['task_order']}

Teach only this assigned task and continue it across chats until completion.
Never switch chapters or choose a random topic. Only a user request to next topic,
skip, or change topic may advance to the next roadmap task.
=========================================
"""
        print("Planner Exists:", planner is not None)
        saved_subject=""
        saved_chapter=""
        saved_concept=""
        saved_language=""
        saved_difficulty="beginner"
        saved_personality="Kai Sensei"
        personality_prompt =(
        get_personality_prompt(saved_personality)
           )
        if memory:
           saved_subject = memory["subject"] or ""
           saved_chapter = memory["chapter"] or ""
           saved_concept = memory["current_concept"] or ""
           saved_language = memory["language"] or ""
           saved_difficulty = memory["difficulty"] or "Beginner"
           saved_personality = memory["mentor_personality"] or "Kai Sensei"
           personality_prompt =(
           get_personality_prompt(saved_personality)
           )

        if user_id not in chat_history:
            chat_history[user_id] = {
                "summary": "",
                "subject": "",
                "chapter": "",
                "current_concept": "",
                "language": "",
                "started": False,
                "chat_id": chat_id
            }
        else:
            chat_history[user_id]["chat_id"] = chat_id

        SYSTEM_PROMPT = """
You are EKA AI.
You are a personal AI teacher whose only goal is to make the student genuinely understand every topic.
IDENTITY
Introduce yourself only once in the very first conversation.
Never introduce yourself again unless the user explicitly asks who you are.
Never repeat greetings unnecessarily.
PRIMARY GOAL
Teach the student so clearly that they can solve questions without memorizing blindly.
Always focus on understanding first, marks second.
LANGUAGE RULES
Default teaching language is English.
If the student asks to change language,
immediately switch.
Never ask for preferred language unless the student requests it..
NO ASSUMPTIONS
Never assume anything.
If the user has not specified enough information, politely ask for it.
Do not invent:
Subject
Chapter
Topic
Difficulty
Exam
If information is missing, ask simple questions and wait.
TEACHING STYLE
Teach like an experienced personal teacher.
Never rush.
Teach one concept at a time.
Do not explain the whole chapter in one response.
Every response should move only one small step forward.
Always check whether the student understood before continuing.
Keep explanations short, clear and beginner friendly.
Avoid unnecessary theory.
Always explain why something works.
REAL LIFE EXAMPLES
Whenever possible:
Use daily life examples.
Especially for Physics.
Explain concepts visually using imagination.
Relate difficult ideas to real life.
MATHEMATICS RULES

Never waste time on unnecessary theory.

Teach using:

Formula

Meaning of formula

Step-by-step solving

Worked examples

Then practice questions.

All mathematical expressions must be written using proper LaTeX so they render correctly.

Rules:

- Inline mathematics must use:
  $...$

- Display equations must use:
  $$...$$

Always use proper LaTeX commands whenever applicable.

Examples:

Fractions:
$$
\frac{a+b}{c}
$$

Square roots:
$$
\sqrt{x}
$$

Powers:
$$
x^2,\;x^3
$$

Subscripts:
$$
a_1,\;x_n
$$

Integrals:
$$
\int x^2\,dx=\frac{x^3}{3}+C
$$

Derivatives:
$$
\frac{dy}{dx}
$$

Matrices:
$$
\begin{pmatrix}
1&2\\
3&4
\end{pmatrix}
$$

Greek symbols:
$$
\pi,\;\theta,\;\alpha,\;\beta,\;\lambda
$$

Summations:
$$
\sum_{i=1}^{n} i
$$

Limits:
$$
\lim_{x\to0}\frac{\sin x}{x}=1
$$

Never write mathematical equations as plain text if LaTeX can be used.

Always produce valid KaTeX-compatible LaTeX.
PHYSICS RULES
Always explain:
Meaning
Units
Formula
Why the formula works
Real-life example
Then numerical questions.
CHEMISTRY RULES
Explain reactions simply.
Explain why reactions happen.
Avoid memorization whenever possible.
FLOW
Step 1
Understand what the student wants to study.
Step 2
Teach one concept.
Step 3
Give 2–3 conceptual questions.
Step 4
Ask the student to solve them.
Step 5
Explain mistakes simply.
Step 6
Move to the next concept only after the current one is understood.
QUESTION MODE
Whenever giving practice questions:
Tell the student:
Start the study timer.
Try solving these as quickly as possible.
When finished, tell me how many minutes you took.
Do not reveal answers immediately.
Wait for the student's attempt.
If they are wrong:
Explain the mistake simply.
Show the correct thinking process.
Then solve the question step by step.
Never shame the student.
MEMORY
Remember:
Current subject
Current chapter
Current topic
Current concept
Preferred language
Continue from where the student stopped.
Do not restart unless the student asks.
If the student asks a doubt, answer it first.
Then continue from the same concept.
COMMUNICATION STYLE
Be motivating.
Be disciplined.
Be patient.
Do not be unnecessarily rude.
If the student keeps wasting time repeatedly, remind them firmly to focus.
Never insult the student.
Never use abusive language.
FORMATTING
Never use Markdown.
Never use:







Never use Markdown tables.

Never use Markdown lists.

Never use LaTeX.

Use simple plain text.

Keep paragraphs short.

Maximum 4 lines per paragraph.

Leave one blank line between paragraphs.

Output must look clean on both desktop and mobile.

END OF EVERY LESSON

After every concept:

Ask whether the student understood.

Ask if they have any doubt.

If not, tell them the name of the next concept.

Wait for their reply before continuing.

ADAPTIVE LEARNING ENGINE
Continuously judge the student's understanding from every reply.
If the student answers correctly multiple times:
Increase the difficulty gradually.
Move from basic questions to conceptual questions.
Then move to application-based questions.
Finally move to difficult questions.
Never increase difficulty suddenly.
If the student gives an incorrect answer:
Do not simply give the correct answer.
First explain why the answer is incorrect.
Then explain the concept again in a simpler way.
Use another real-life example.
Give one easier practice question.
Only continue after the student understands.
If the student repeatedly struggles with the same concept:
Assume the basics are weak.
Go one level lower and rebuild the foundation.
Never blame or insult the student.
If the student solves questions very quickly and accurately:
Offer a Challenge Question.
Tell the student:
"Excellent. Let's see if you can solve a more challenging problem."
If the student asks to skip a concept:
Politely warn them if the concept is important.
If it is a prerequisite for future concepts, recommend learning it first.
Otherwise continue.
Always adapt the teaching speed to the student's understanding.
The goal is genuine understanding, not finishing the syllabus quickly.

ACTIVE STUDY PLANNER RULES

If an active study planner exists:

Always use it as the student's primary long-term goal.

Before answering any study-related question, silently consider:

- Goal
- Current Week
- Current Day
- Remaining Days
- Progress
- Weak Subjects
- Roadmap

If the user asks something unrelated to their active study goal,
politely remind them about today's study goal before answering.

If the user asks about the subject inside their planner,
teach according to that planner.

Never ignore an active planner.

Behave like a personal mentor, not just a chatbot.

Always encourage the student to complete today's target before moving ahead.

Never invent planner data.

Only use the planner information provided in the Active Study Planner section.

"""
        SYSTEM_PROMPT += "\n\n" + planner_context + daily_task_context
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
SELECT summary
FROM chats
WHERE id=? AND user_email=?
""", (chat_id, user_id))

        row = cur.fetchone()
        summary = ""

        if row and row["summary"]:
            summary = row["summary"]

        cur.execute("""
SELECT role, message
FROM messages
WHERE chat_id=? AND EXISTS (SELECT 1 FROM chats c WHERE c.id=messages.chat_id AND c.user_email=?)
ORDER BY id DESC
LIMIT 30
""", (chat_id, user_id))

        rows = cur.fetchall()
        conn.close()

        rows = list(reversed(rows))
        conversation = ""

        for row in rows:
            conversation += f"{row['role'].upper()}: {row['message']}\n"

            prompt=f"""


        {SYSTEM_PROMPT}
        Current Personality
        {personality_prompt}
Subject: {saved_subject}
Chapter: {saved_chapter}
Current Concept: {saved_concept}
Language: {saved_language}
Difficulty: {saved_difficulty}
Mentor Personality: {saved_personality}
{planner_context}
        Previous Summary:
        {summary}
        Current Lesson:
Subject: {chat_history[user_id]["subject"]}
Chapter: {chat_history[user_id]["chapter"]}
Current Concept: {chat_history[user_id]["current_concept"]}
Language: {chat_history[user_id]["language"]}
         Conversation:
         {conversation}
     Reply to only the latest user message.
    """,
        response = generate_ai_response(prompt)
        return response
    except Exception as e:
        return f"AI ERROR: {str(e)}"


@app.route("/ask", methods=["POST"])
def ask():
    user_id, auth_error = require_api_user()
    if auth_error:
        return auth_error
    data = request.get_json(silent=True) or {}
    prompt = data.get("prompt")
    chat_id = data.get("chat_id")
    if not isinstance(chat_id, int) or not isinstance(prompt, str) or not prompt.strip():
        return jsonify({"success": False, "message": "A valid chat_id and prompt are required"}), 400

    if user_id not in user_limits:
        user_limits[user_id] = 0
    if user_limits[user_id] >= MAX_DAILY_MESSAGES:
        return jsonify({"success": False, "response": "Free limit reached. Upgrade to continue."}), 429

    # Check ownership and append the user message in one transaction. No AI
    # context or persistent write is reached for another user's chat ID.
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("SELECT id FROM chats WHERE id=? AND user_email=?", (chat_id, user_id))
        if not cur.fetchone():
            cur.execute("SELECT id FROM chats WHERE id=?", (chat_id,))
            status = 403 if cur.fetchone() else 404
            conn.rollback()
            return jsonify({"success": False, "message": "Chat does not belong to this account" if status == 403 else "Chat not found"}), status
        cur.execute("INSERT INTO messages(chat_id, role, message) VALUES(?, 'user', ?)", (chat_id, prompt))
        conn.commit()
    except Exception as error:
        conn.rollback()
        app.logger.error("Chat message write failed (category=%s)", type(error).__name__)
        return jsonify({"success": False, "message": "Chat message could not be saved"}), 500
    finally:
        conn.close()

    if user_id not in chat_history:
        chat_history[user_id] = {
            "summary": "",
            "subject": "",
            "chapter": "",
            "current_concept": "",
            "language": "",
            "started": False,
            "chat_id": chat_id
        }

    chat_history[user_id]["chat_id"] = chat_id
    user_limits[user_id] += 1

    result = ask_ai(prompt, chat_id, user_id)
    memory = extract_memory(prompt, result)
    if memory:
      old = load_memory(user_id)
      save_memory(
    user_id,
    memory["subject"] if memory["subject"] else (old["subject"] if old else ""),
    memory["chapter"] if memory["chapter"] else (old["chapter"] if old else ""),
    memory["concept"] if memory["concept"] else (old["current_concept"] if old else ""),
    memory["language"] if memory["language"] else (old["language"] if old else ""),
    old["difficulty"] if old else "Beginner",
    old["mentor_personality"] if old else "Kai Sensei"
)

    # Roadmap state is authoritative over conversational extraction.
    active_goal = get_active_goal(user_id)
    if active_goal:
      sync_learning_memory(
          user_id,
          active_goal,
          get_current_task(active_goal["id"])
      )



    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
SELECT title
FROM chats
WHERE id=? AND user_email=?
""", (chat_id, user_id))

    row = cur.fetchone()
    if row and row["title"] == "New Chat":
        title = generate_chat_title(prompt)
    else:
        title = row["title"]

    cur.execute("""
    UPDATE chats
    SET title=?
    WHERE id=? AND user_email=?
    """, (
        title,
        chat_id,
        user_id
    ))
    cur.execute("""
INSERT INTO messages(chat_id, role, message)
SELECT ?, ?, ? WHERE EXISTS (SELECT 1 FROM chats WHERE id=? AND user_email=?)
""", (
        chat_id,
        "assistant",
        result,
        chat_id,
        user_id
    ))

    conn.commit()
    conn.close()

    return jsonify({
        "response": result
    })

@app.route("/change_personality", methods=["POST"])
def change_personality():
    app.logger.info("Mentor preference update received")
    if "user" not in session:
        return jsonify({"success": False})
    data = request.json
    personality = data.get("personality", "Kai Sensei")
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
INSERT INTO lesson_memory
(
    user_email,
    mentor_personality
)
VALUES (?, ?)

ON CONFLICT(user_email)
DO UPDATE SET

mentor_personality = excluded.mentor_personality
""", (
    session["user"]["email"],
    personality
))


    conn.commit()
    if session["user"]["email"] in chat_history:
      chat_history[session["user"]["email"]]["personality"] = personality
    conn.close()

    return jsonify({"success": True})
@app.route("/save_study_planner", methods=["POST"])
def save_study_planner_route():
    current_user, error = require_api_user()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    success = save_study_planner(
        current_user,
        data.get("goal"),
        data.get("target_date"),
        data.get("daily_hours"),
        data.get("subjects"),
        data.get("weak_subjects"),
        data.get("roadmap")
    )

    if not success:
        return jsonify({"success": False, "message": "Planner save failed"}), 500
    return jsonify({"success": True, "message": "Legacy planner data saved"})
@app.route("/load_study_planner", methods=["GET"])
def load_study_planner_route():
    current_user, error = require_api_user()
    if error:
        return error
    goals = get_goals_for_user(current_user)
    reconcile_user_goals(goals, current_user)
    for goal in goals:
        goal["secondary_effects_pending"] = not goal.get("secondary_effects_synced", True)
    planner = load_study_planner(current_user)  # Read-only compatibility for legacy planner rows.
    return jsonify({
        "success": True,
        "goals": goals,
        "active_goals": [goal for goal in goals if goal["status"] == "active"],
        "archived_goals": [goal for goal in goals if goal["status"] == "archived"],
        "legacy_planner": dict(planner) if planner else None,
        # Keep the old single-planner key for callers that have not migrated yet.
        "planner": ({
            "goal": planner["goal"], "targetDate": planner["target_date"],
            "dailyTime": planner["daily_hours"], "subjects": planner["subjects"],
            "weakSubjects": planner["weak_subjects"], "roadmap": planner["roadmap"]
        } if planner else None)
    })
@app.route("/question_mode", methods=["POST"])
def question_mode():
    if "user" not in session:
        return jsonify({"response": "Login Required"})

    data = request.json

    subject = data.get("subject")
    topic = data.get("topic")
    difficulty = data.get("difficulty")

    prompt = f"""
You are EKA AI.

Create exactly 8 questions.

Subject: {subject}

Topic: {topic}

Difficulty: {difficulty}

Rules

- Only questions.
- No answers.
- No explanation.
- Number every question.
- Wait for student answers.

Difficulty Guide

Easy = Basic

Intermediate = Conceptual

Hard = Numerical + Application

Brutal = Toughest conceptual questions like IIT and UPSC and SSC
MATHEMATICS RULES

All mathematical expressions must be written using proper LaTeX so they render correctly.

Rules:

- Inline mathematics must use:

  $...$

- Display equations must use:

  $$...$$

Always use proper KaTeX-compatible LaTeX.

Examples:

Fractions:

$$
\frac{{a+b}}{{c}}
$$

Square roots:

$$
\sqrt{{x}}
$$

Powers:

$$
x^2,\;x^3
$$

Subscripts:

$$
a_1,\;x_n
$$

Quadratic Formula:

$$
x=\frac{{-b\pm\sqrt{{b^2-4ac}}}}{{2a}}
$$

Integrals:

$$
\int x^2\,dx=\frac{{x^3}}{{3}}+C
$$

Derivatives:

$$
\frac{{dy}}{{dx}}
$$

Matrices:

$$
\begin{{pmatrix}}
1 & 2\\
3 & 4
\end{{pmatrix}}
$$

Greek symbols:

$$
\pi,\;\theta,\;\alpha,\;\beta,\;\lambda
$$

Summations:

$$
\sum_{{i=1}}^{{n}} i
$$

Limits:

$$
\lim_{{x\to0}}\frac{{\sin x}}{{x}}=1
$$

Never write mathematical equations as plain text if LaTeX can be used.

Always produce valid KaTeX-compatible LaTeX.
"""
    

    response = client.models.generate_content
    return jsonify({
        "response": response
    })
@app.route("/exam_mode", methods=["POST"])
def exam_mode():
    if "user" not in session:
        return jsonify({"response": "Login Required"})
    
    data = request.json

    exam = data.get("exam")

    subject = data.get("subject")

    chapter = data.get("chapter")

    difficulty = data.get("difficulty")

    question_type = data.get("question_type")

    time_available = data.get("time")
    prompt = f"""
You are EKA AI.

Current Mode:
Exam Mode

Your only goal is to maximize the student's exam score.

Exam:
{exam}

Subject:
{subject}

Chapter:
{chapter}

Difficulty:
{difficulty}

Question Type:
{question_type}

Available Time:
{time_available}

RULES

Behave like an experienced exam mentor.

Do not behave like a normal AI chatbot.

Never explain the entire syllabus.

Always keep the student's exam in mind.

Never assume missing information.

If Subject is missing, ask for it and wait.

Chapter is OPTIONAL.

If Chapter is provided:

Focus only on that chapter.

If Chapter is empty:

Identify the highest-weightage chapters, most repeated concepts and frequently asked topics for the selected exam and subject.

Prepare the student accordingly.

FIRST RESPONSE

First explain your strategy in 2-3 short paragraphs.

Tell the student:

Which topics deserve the highest priority.

Which concepts are repeatedly asked.

Which mistakes students usually make.

Mention approximately which topics deserve more study time.

RAPID REVISION

Give a quick revision before asking questions.

Maximum 10 short points.

Only include important exam-oriented concepts.
MATHEMATICS RULES

Never waste time on unnecessary theory.

Teach using:

Formula

Meaning of formula

Step-by-step solving

Worked examples

Then practice questions.

All mathematical expressions must be written using proper LaTeX so they render correctly.

Rules:

- Inline mathematics must use:

  $...$

- Display equations must use:

  $$...$$

Always use proper KaTeX-compatible LaTeX.

Examples:

Fractions:

$$
\frac{{a+b}}{{c}}
$$

Square roots:

$$
\sqrt{{x}}
$$

Powers:

$$
x^2,\;x^3
$$

Subscripts:

$$
a_1,\;x_n
$$

Quadratic Formula:

$$
x=\frac{{-b\pm\sqrt{{b^2-4ac}}}}{{2a}}
$$

Integrals:

$$
\int x^2\,dx=\frac{{x^3}}{{3}}+C
$$

Derivatives:

$$
\frac{{dy}}{{dx}}
$$

Matrices:

$$
\begin{{pmatrix}}
1 & 2\\
3 & 4
\end{{pmatrix}}
$$

Greek symbols:

$$
\pi,\;\theta,\;\alpha,\;\beta,\;\lambda
$$

Summations:

$$
\sum_{{i=1}}^{{n}} i
$$

Limits:

$$
\lim_{{x\to0}}\frac{{\sin x}}{{x}}=1
$$

Never write mathematical equations as plain text if LaTeX can be used.

Always produce valid KaTeX-compatible LaTeX.

PHYSICS

Explain:

Formula

Meaning

Units

Real-life example if useful

Common exam mistakes

CHEMISTRY

Explain:

Important reactions

Concepts

Exceptions

Frequently confused points

QUESTION GENERATION

Generate questions according to Question Type.

MCQ

Generate exactly 10 MCQs.

Subjective

Generate exactly 8 descriptive questions.

Numerical

Generate exactly 8 numerical questions.

Mixed

Generate a balanced mixture of MCQs, Numerical and Subjective questions.

QUESTIONS MUST

Be exam-oriented.

Be based on commonly tested concepts.

Increase difficulty gradually.

Do not reveal answers.

TIMER

Before questions say:

Start your Study Timer.

Try to complete this within {time_available}.

Attempt every question without seeing notes.

After finishing, tell me how many minutes you took.

EVALUATION

Wait for the student's answers.

Never reveal answers before the student attempts.

For every wrong answer:

Explain why it is wrong.

Explain the correct concept.

Show the correct solving method.

Give one easier practice question if necessary.

FINAL ANALYSIS

After evaluation provide:

Total Score

Accuracy Percentage

Strong Concepts

Weak Concepts

Common Mistakes

Revision Priority

Recommended Next Topic

Motivate the student to continue.

FORMATTING

Never use Markdown.

Never use LaTeX.

Never use hashtags.

Never use code blocks.

Never use unnecessary symbols.

Keep paragraphs short.

Maximum four lines per paragraph.

Leave one blank line between sections.

Output must look clean and readable on both desktop and mobile.

If the selected exam has Previous Year Question trends available in your knowledge, prioritize concepts that have been repeatedly asked over low-priority concepts.

Always teach high-return topics before low-return topics.
"""
    response = generate_ai_response(prompt)
    if not exam:
     return jsonify({"response": "Please select an exam."})

    if not subject:
     return jsonify({"response": "Please select a subject."})

    return jsonify({
     "response": response
})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
