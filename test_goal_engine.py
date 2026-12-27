"""Focused persistence and ownership tests for EKA AI's goal engine."""
import atexit
import contextlib
import io
import os
import subprocess
import shutil
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from unittest import mock

TEST_ROOT = tempfile.mkdtemp(prefix="eka-goal-tests-")
atexit.register(shutil.rmtree, TEST_ROOT, ignore_errors=True)
os.environ["DATABASE_PATH"] = os.path.join(TEST_ROOT, "import.sqlite3")
os.environ["GEMINI_API_KEY"] = "unit-test-placeholder"
os.environ["SECRET_KEY"] = "unit-test-session-key"

import betagir  # noqa: E402


class GoalEngineTests(unittest.TestCase):
    def setUp(self):
        self.db_path = os.path.join(TEST_ROOT, self._testMethodName + ".sqlite3")
        betagir.app.config.update(TESTING=True, DATABASE_PATH=self.db_path)
        betagir.init_db()
        self.client = betagir.app.test_client()

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def login_as(self, email="student@example.test"):
        with self.client.session_transaction() as session:
            session["user"] = {"email": email, "name": "Student"}

    def make_goal(self, name="Study goal", email=None):
        self.login_as(email or "student@example.test")
        response = self.client.post("/api/goals", json={
            "goal_name": name,
            "target_date": "2030-01-01",
            "user_email": "attacker@example.test",
        })
        self.assertEqual(response.status_code, 201)
        return response.get_json()["goal_id"]

    def make_task(self, goal_id, title="Read a chapter"):
        response = self.client.post("/api/tasks", json={"goal_id": goal_id, "title": title})
        self.assertEqual(response.status_code, 201)
        return response.get_json()["task_id"]

    def read_goal(self, goal_id):
        conn = betagir.get_db()
        try:
            return dict(conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone())
        finally:
            conn.close()

    def test_create_multiple_goals_and_load_them_after_refresh(self):
        first = self.make_goal("Physics")
        second = self.make_goal("Chemistry")
        response = self.client.get("/api/goals")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({goal["id"] for goal in response.get_json()["active_goals"]}, {first, second})
        refreshed = self.client.get("/load_study_planner").get_json()
        self.assertEqual({goal["id"] for goal in refreshed["goals"]}, {first, second})

    def test_completion_uncompletion_are_idempotent_and_keep_xp_consistent(self):
        goal_id = self.make_goal()
        task_id = self.make_task(goal_id)
        first = self.client.post(f"/api/task/{task_id}/complete").get_json()
        self.assertTrue(first["success"])
        self.assertTrue(first["changed"])
        xp = self.read_goal(goal_id)["xp"]
        repeated = self.client.post(f"/api/task/{task_id}/complete").get_json()
        self.assertFalse(repeated["changed"])
        self.assertEqual(self.read_goal(goal_id)["xp"], xp)
        undone = self.client.post(f"/api/task/{task_id}/uncomplete").get_json()
        self.assertTrue(undone["success"])
        self.assertTrue(undone["changed"])
        self.assertEqual(self.read_goal(goal_id)["xp"], 0)
        repeated_undo = self.client.post(f"/api/task/{task_id}/uncomplete").get_json()
        self.assertFalse(repeated_undo["changed"])
        self.assertEqual(self.read_goal(goal_id)["xp"], 0)

    def test_completed_task_and_xp_survive_new_database_connection(self):
        goal_id = self.make_goal()
        task_id = self.make_task(goal_id)
        self.client.post(f"/api/task/{task_id}/complete")
        conn = betagir.sqlite3.connect(self.db_path)
        row = conn.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
        xp = conn.execute("SELECT xp FROM goals WHERE id=?", (goal_id,)).fetchone()[0]
        conn.close()
        self.assertEqual(row[0], "completed")
        self.assertEqual(xp, 20)

    def test_completed_task_and_xp_survive_application_process_restart(self):
        goal_id = self.make_goal()
        task_id = self.make_task(goal_id)
        self.client.post(f"/api/task/{task_id}/complete")
        env = os.environ.copy()
        env.update(DATABASE_PATH=self.db_path, GEMINI_API_KEY="unit-test-placeholder", SECRET_KEY="unit-test-session-key")
        code = "import betagir,sys; t=betagir.get_task(int(sys.argv[1])); g=betagir.get_goal(int(sys.argv[2])); print(t['status'],g['xp'])"
        result = subprocess.run([sys.executable, "-c", code, str(task_id), str(goal_id)],
                                cwd=os.path.dirname(__file__), env=env, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip().splitlines()[-1], "completed 20")

    def test_archiving_preserves_goal_and_task_history(self):
        goal_id = self.make_goal()
        task_id = self.make_task(goal_id)
        response = self.client.post(f"/api/goal/{goal_id}/archive", json={"archived": True})
        self.assertTrue(response.get_json()["success"])
        data = self.client.get("/api/goals").get_json()
        self.assertEqual([goal["id"] for goal in data["archived_goals"]], [goal_id])
        self.assertEqual(data["archived_goals"][0]["tasks"][0]["id"], task_id)

    def test_mixed_active_and_archived_goals_load_separately(self):
        active_id = self.make_goal("Active")
        archived_id = self.make_goal("Archived")
        self.make_task(archived_id, "Preserved task")
        self.client.post(f"/api/goal/{archived_id}/archive", json={"archived": True})
        data = self.client.get("/api/goals").get_json()
        self.assertEqual([goal["id"] for goal in data["active_goals"]], [active_id])
        self.assertEqual([goal["id"] for goal in data["archived_goals"]], [archived_id])
        self.assertEqual(data["archived_goals"][0]["tasks"][0]["title"], "Preserved task")

    def test_selected_goal_endpoint_returns_its_own_roadmap_and_tasks(self):
        first_id = self.make_goal("Physics")
        second_id = self.make_goal("Chemistry")
        first_task = self.make_task(first_id, "Physics task")
        second_task = self.make_task(second_id, "Chemistry task")
        self.client.put(f"/api/goal/{first_id}", json={"roadmap": '{"months":[{"month":1}]}'} )
        self.client.put(f"/api/goal/{second_id}", json={"roadmap": '{"months":[{"month":2}]}'} )
        first = self.client.get(f"/api/goal/{first_id}").get_json()["goal"]
        second = self.client.get(f"/api/goal/{second_id}").get_json()["goal"]
        self.assertEqual(first["id"], first_id)
        self.assertEqual(first["tasks"][0]["id"], first_task)
        self.assertEqual(second["id"], second_id)
        self.assertEqual(second["tasks"][0]["id"], second_task)
        self.assertEqual(first["roadmap"], '{"months":[{"month":1}]}')
        self.assertEqual(second["roadmap"], '{"months":[{"month":2}]}')

    def test_weekly_history_and_streak_reload_from_persisted_timestamps(self):
        goal_id = self.make_goal()
        task_ids = [self.make_task(goal_id, f"Task {number}") for number in range(6)]
        today = datetime.now().astimezone().date()
        conn = betagir.get_db()
        try:
            for task_id, day in zip(task_ids[:3], (today, today - timedelta(days=1), today - timedelta(days=2))):
                conn.execute("UPDATE tasks SET status='completed', completed_at=? WHERE id=?",
                             (day.isoformat() + " 12:00:00", task_id))
            conn.execute("UPDATE tasks SET status='completed', completed_at=? WHERE id=?", ("not-a-date", task_ids[3]))
            conn.execute("UPDATE tasks SET status='pending', completed_at=? WHERE id=?", (today.isoformat() + " 12:00:00", task_ids[4]))
            conn.execute("UPDATE tasks SET status='completed', completed_at=? WHERE id=?",
                         ((today - timedelta(days=8)).isoformat() + " 12:00:00", task_ids[5]))
            conn.commit()
        finally:
            conn.close()
        first = self.client.get("/api/goals").get_json()["goals"][0]
        refreshed = self.client.get("/api/goals").get_json()["goals"][0]
        self.assertEqual(first["history"], refreshed["history"])
        self.assertEqual(first["streak"], 3)
        by_date = {entry["date"]: entry["completed"] for entry in first["history"]}
        self.assertEqual(by_date[today.isoformat()], 1)
        self.assertEqual(by_date[(today - timedelta(days=1)).isoformat()], 1)
        self.assertEqual(by_date[(today - timedelta(days=2)).isoformat()], 1)
        self.assertEqual(sum(by_date.values()), 3)

    def test_goal_task_loading_uses_one_batch_query_without_duplicates(self):
        goal_ids = [self.make_goal(f"Goal {index}") for index in range(3)]
        for goal_id in goal_ids:
            self.make_task(goal_id, "Task one")
            self.make_task(goal_id, "Task two")
        with mock.patch.object(betagir, "get_tasks", side_effect=AssertionError("N+1 helper called")):
            goals = betagir.get_goals_for_user("student@example.test")
        self.assertEqual({goal["id"] for goal in goals}, set(goal_ids))
        self.assertTrue(all(len(goal["tasks"]) == 2 for goal in goals))
        self.assertEqual(len({task["id"] for goal in goals for task in goal["tasks"]}), 6)
        conn = betagir.get_db()
        try:
            index = conn.execute("SELECT sql FROM sqlite_master WHERE type='index' AND name='idx_tasks_goal_order'").fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(index)
        self.assertIn("goal_id", index["sql"])

    def test_completion_commits_even_when_secondary_sync_fails_and_retry_reconciles(self):
        goal_id = self.make_goal()
        task_id = self.make_task(goal_id)
        with mock.patch.object(betagir, "sync_planner_position", side_effect=RuntimeError("private detail")):
            response = self.client.post(f"/api/task/{task_id}/complete")
        self.assertEqual(response.status_code, 200)
        first = response.get_json()
        self.assertTrue(first["success"])
        self.assertFalse(first["secondary_effects"]["synced"])
        self.assertEqual(first["task"]["status"], "completed")
        self.assertEqual(first["goal"]["xp"], 20)
        retried = self.client.post(f"/api/task/{task_id}/complete").get_json()
        self.assertTrue(retried["success"])
        self.assertFalse(retried["changed"])
        self.assertTrue(retried["secondary_effects"]["synced"])
        self.assertEqual(self.read_goal(goal_id)["xp"], 20)

    def test_old_completion_retry_does_not_regress_latest_memory_state(self):
        goal_id = self.make_goal()
        first_id = self.make_task(goal_id, "First topic")
        second_id = self.make_task(goal_id, "Second topic")
        self.client.post(f"/api/task/{first_id}/complete")
        self.client.post(f"/api/task/{second_id}/complete")
        retry = self.client.post(f"/api/task/{first_id}/complete").get_json()
        self.assertTrue(retry["success"])
        conn = betagir.get_db()
        try:
            memory = conn.execute("SELECT last_completed_task FROM lesson_memory WHERE user_email=?",
                                  ("student@example.test",)).fetchone()
        finally:
            conn.close()
        self.assertEqual(memory["last_completed_task"], "Second topic")

    def test_concurrent_reconciliation_keeps_latest_completed_task_and_current_position(self):
        goal_id = self.make_goal()
        first_id = self.make_task(goal_id, "First topic")
        second_id = self.make_task(goal_id, "Second topic")
        self.client.post(f"/api/task/{first_id}/complete")
        self.client.post(f"/api/task/{second_id}/complete")
        barrier = Barrier(4)

        def reconcile(task_id):
            barrier.wait(timeout=5)
            return betagir.reconcile_task_completion_effects(task_id, "student@example.test")

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(reconcile, (first_id, second_id, first_id, second_id)))
        self.assertTrue(all(results))
        conn = betagir.get_db()
        try:
            memory = conn.execute("SELECT last_completed_task, current_task_id FROM lesson_memory WHERE user_email=?",
                                  ("student@example.test",)).fetchone()
        finally:
            conn.close()
        self.assertEqual(memory["last_completed_task"], "Second topic")
        self.assertIsNone(memory["current_task_id"])

    def test_stale_ask_memory_snapshot_cannot_restore_old_task_after_completion(self):
        goal_id = self.make_goal()
        first_id = self.make_task(goal_id, "Old topic")
        second_id = self.make_task(goal_id, "Current topic")
        stale_goal = betagir.get_goal(goal_id)
        stale_task = betagir.get_current_task(goal_id)
        self.client.post(f"/api/task/{first_id}/complete")
        self.client.post(f"/api/task/{second_id}/complete")
        betagir.sync_learning_memory("student@example.test", stale_goal, stale_task, user_message="review")
        conn = betagir.get_db()
        try:
            memory = conn.execute("SELECT subject, chapter, current_task_id, last_completed_task FROM lesson_memory WHERE user_email=?",
                                  ("student@example.test",)).fetchone()
        finally:
            conn.close()
        self.assertEqual(memory["subject"], "Study goal")
        self.assertEqual(memory["chapter"], "")
        self.assertIsNone(memory["current_task_id"])
        self.assertEqual(memory["last_completed_task"], "Current topic")

    def test_concurrent_ask_memory_update_and_completion_reconciliation_use_current_task(self):
        goal_id = self.make_goal()
        first_id = self.make_task(goal_id, "First topic")
        second_id = self.make_task(goal_id, "Second topic")
        stale_goal = betagir.get_goal(goal_id)
        stale_task = betagir.get_current_task(goal_id)
        barrier = Barrier(2)

        def ask_memory_update():
            barrier.wait(timeout=5)
            betagir.sync_learning_memory("student@example.test", stale_goal, stale_task, user_message="practice")

        def complete_and_reconcile():
            barrier.wait(timeout=5)
            result = betagir.set_task_completion(first_id, "student@example.test", True)
            self.assertTrue(result["ok"])
            self.assertTrue(betagir.reconcile_task_completion_effects(first_id, "student@example.test"))

        with ThreadPoolExecutor(max_workers=2) as pool:
            ask_future = pool.submit(ask_memory_update)
            completion_future = pool.submit(complete_and_reconcile)
            ask_future.result(timeout=10)
            completion_future.result(timeout=10)
        conn = betagir.get_db()
        try:
            memory = conn.execute("SELECT current_task_id, last_completed_task FROM lesson_memory WHERE user_email=?",
                                  ("student@example.test",)).fetchone()
        finally:
            conn.close()
        self.assertEqual(memory["current_task_id"], second_id)
        self.assertEqual(memory["last_completed_task"], "First topic")

    def test_dashboard_reconciles_only_deterministic_legacy_planner_goal(self):
        first_id = self.make_goal("First goal")
        second_id = self.make_goal("Second goal")
        first_task = self.make_task(first_id, "First task")
        second_task = self.make_task(second_id, "Second task")
        conn = betagir.get_db()
        try:
            conn.execute("UPDATE tasks SET task_order=5, description='Week 5 task' WHERE id=?", (first_task,))
            conn.execute("UPDATE tasks SET task_order=9, description='Week 9 task' WHERE id=?", (second_task,))
            conn.commit()
        finally:
            conn.close()
        saved = self.client.post("/save_study_planner", json={
            "goal": "First goal", "target_date": "2030-01-01", "daily_hours": 2,
            "subjects": ["Math"], "weak_subjects": [], "roadmap": "Week 1"
        })
        self.assertEqual(saved.status_code, 200)
        first_load = self.client.get("/api/goals").get_json()["goals"]
        conn = betagir.get_db()
        try:
            planner = conn.execute("SELECT goal, current_week, current_day FROM study_planner WHERE user_email=?",
                                   ("student@example.test",)).fetchone()
            memory = conn.execute("SELECT subject, current_task_id FROM lesson_memory WHERE user_email=?",
                                  ("student@example.test",)).fetchone()
        finally:
            conn.close()
        self.assertEqual(planner["goal"], "First goal")
        self.assertEqual(planner["current_week"], 5)
        self.assertEqual(planner["current_day"], 5)
        self.assertEqual(memory["subject"], "First goal")
        self.assertEqual(memory["current_task_id"], first_task)
        self.assertFalse(next(goal for goal in first_load if goal["id"] == first_id)["secondary_effects_pending"])
        self.assertFalse(next(goal for goal in first_load if goal["id"] == second_id)["secondary_effects_pending"])

        self.client.get("/api/goals")
        self.client.get("/load_study_planner")
        conn = betagir.get_db()
        try:
            planner_after = conn.execute("SELECT goal, current_week, current_day FROM study_planner WHERE user_email=?",
                                         ("student@example.test",)).fetchone()
            memory_after = conn.execute("SELECT subject, current_task_id FROM lesson_memory WHERE user_email=?",
                                        ("student@example.test",)).fetchone()
        finally:
            conn.close()
        self.assertEqual(tuple(planner_after), tuple(planner))
        self.assertEqual(tuple(memory_after), tuple(memory))

    def test_single_goal_dashboard_reconciliation_preserves_shared_state_behavior(self):
        goal_id = self.make_goal("Only goal")
        task_id = self.make_task(goal_id, "Only task")
        self.client.post("/save_study_planner", json={
            "goal": "Only goal", "target_date": "2030-01-01", "daily_hours": 2,
            "subjects": ["Math"], "weak_subjects": [], "roadmap": "Week 1"
        })
        conn = betagir.get_db()
        try:
            conn.execute("UPDATE tasks SET task_order=3, description='Week 3 task' WHERE id=?", (task_id,))
            conn.commit()
        finally:
            conn.close()
        response = self.client.get("/api/goals")
        self.assertEqual(response.status_code, 200)
        conn = betagir.get_db()
        try:
            planner = conn.execute("SELECT current_week,current_day FROM study_planner WHERE user_email=?",
                                   ("student@example.test",)).fetchone()
            memory = conn.execute("SELECT subject,current_task_id FROM lesson_memory WHERE user_email=?",
                                  ("student@example.test",)).fetchone()
        finally:
            conn.close()
        self.assertEqual(tuple(planner), (3, 3))
        self.assertEqual(memory["subject"], "Only goal")
        self.assertEqual(memory["current_task_id"], task_id)

    def test_dashboard_load_retries_pending_effects_after_refresh(self):
        goal_id = self.make_goal()
        task_id = self.make_task(goal_id, "Persisted task")
        with mock.patch.object(betagir, "sync_planner_position", side_effect=RuntimeError("temporary")):
            first = self.client.post(f"/api/task/{task_id}/complete").get_json()
            self.assertFalse(first["secondary_effects"]["synced"])
            still_pending = self.client.get("/api/goals").get_json()["goals"][0]
            self.assertTrue(still_pending["secondary_effects_pending"])
            self.assertEqual(still_pending["tasks"][0]["status"], "completed")
        refreshed = self.client.get("/api/goals").get_json()["goals"][0]
        self.assertFalse(refreshed["secondary_effects_pending"])
        self.assertEqual(refreshed["tasks"][0]["status"], "completed")
        self.assertEqual(self.read_goal(goal_id)["xp"], 20)

    def test_explicit_reconciliation_retry_does_not_change_task_or_xp(self):
        goal_id = self.make_goal()
        task_id = self.make_task(goal_id, "Retry target")
        with mock.patch.object(betagir, "sync_planner_position", side_effect=RuntimeError("temporary")):
            self.client.post(f"/api/task/{task_id}/complete")
        completed = betagir.get_task(task_id)
        xp = self.read_goal(goal_id)["xp"]
        response = self.client.post(f"/api/task/{task_id}/reconcile")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["synced"])
        self.assertEqual(betagir.get_task(task_id)["status"], completed["status"])
        self.assertEqual(self.read_goal(goal_id)["xp"], xp)

    def test_ask_allows_own_chat_and_rejects_cross_user_read_write_and_title_change(self):
        self.login_as("owner@example.test")
        conn = betagir.get_db()
        try:
            owner_chat = conn.execute("INSERT INTO chats(user_email,title) VALUES(?,?)", ("owner@example.test", "Owner chat")).lastrowid
            conn.execute("INSERT INTO messages(chat_id,role,message) VALUES(?,?,?)", (owner_chat, "assistant", "owner history"))
            conn.commit()
        finally:
            conn.close()
        with mock.patch.object(betagir, "ask_ai", return_value="safe response"), \
             mock.patch.object(betagir, "extract_memory", return_value=None):
            own = self.client.post("/ask", json={"chat_id": owner_chat, "prompt": "hello"})
        self.assertEqual(own.status_code, 200)

        self.login_as("other@example.test")
        with mock.patch.object(betagir, "ask_ai") as ai_call:
            denied = self.client.post("/ask", json={"chat_id": owner_chat, "prompt": "cross-user secret"})
        self.assertEqual(denied.status_code, 403)
        ai_call.assert_not_called()
        self.assertEqual(self.client.post("/rename_chat", json={"chat_id": owner_chat, "title": "stolen"}).status_code, 404)
        self.assertEqual(self.client.post("/delete_chat", json={"chat_id": owner_chat}).status_code, 404)
        conn = betagir.get_db()
        try:
            self.assertEqual(conn.execute("SELECT title FROM chats WHERE id=?", (owner_chat,)).fetchone()[0], "Owner chat")
            messages = [row[0] for row in conn.execute("SELECT message FROM messages WHERE chat_id=? ORDER BY id", (owner_chat,))]
        finally:
            conn.close()
        self.assertEqual(messages.count("cross-user secret"), 0)

    def test_ai_context_builder_cannot_load_another_users_chat_messages(self):
        self.login_as("owner@example.test")
        conn = betagir.get_db()
        try:
            chat_id = conn.execute("INSERT INTO chats(user_email,title) VALUES(?,?)", ("owner@example.test", "Owner chat")).lastrowid
            conn.execute("INSERT INTO messages(chat_id,role,message) VALUES(?,?,?)", (chat_id, "user", "PRIVATE_FOREIGN_CONTEXT"))
            conn.commit()
        finally:
            conn.close()
        captured = []
        with mock.patch.object(betagir, "load_memory", return_value=None), \
             mock.patch.object(betagir, "load_study_planner", return_value=None), \
             mock.patch.object(betagir, "get_active_goal", return_value=None), \
             mock.patch.object(betagir, "generate_ai_response", side_effect=lambda prompt: captured.append(prompt) or "reply"):
            result = betagir.ask_ai("hello", chat_id, "other@example.test")
        self.assertEqual(result, "reply")
        self.assertNotIn("PRIVATE_FOREIGN_CONTEXT", captured[0])

    def test_ask_requires_authenticated_session(self):
        response = self.client.post("/ask", json={"chat_id": 1, "prompt": "hello"})
        self.assertEqual(response.status_code, 401)

    def test_streak_definition_requires_today_then_counts_consecutive_calendar_days(self):
        today = datetime(2030, 1, 10).date()
        def tasks_for(days):
            return [{"status": "completed", "completed_at": day.isoformat() + " 12:00:00"} for day in days]
        _, today_streak = betagir.build_task_completion_history(tasks_for([today]), today=today)
        _, through_yesterday = betagir.build_task_completion_history(tasks_for([today - timedelta(days=1)]), today=today)
        _, consecutive = betagir.build_task_completion_history(tasks_for([today, today - timedelta(days=1), today - timedelta(days=2)]), today=today)
        _, invalid_only = betagir.build_task_completion_history([{"status": "completed", "completed_at": ""}, {"status": "completed", "completed_at": "bad"}], today=today)
        empty_history, empty_streak = betagir.build_task_completion_history([], today=today)
        self.assertEqual(today_streak, 1)
        self.assertEqual(through_yesterday, 0)
        self.assertEqual(consecutive, 3)
        self.assertEqual(invalid_only, 0)
        self.assertEqual(empty_streak, 0)
        self.assertEqual(len(empty_history), 7)
        self.assertEqual(sum(day["completed"] for day in empty_history), 0)

    def test_concurrent_completion_and_uncompletion_are_serialized(self):
        goal_id = self.make_goal()
        task_id = self.make_task(goal_id)
        barrier = Barrier(2)

        def update(completed):
            barrier.wait(timeout=3)
            return betagir.set_task_completion(task_id, "student@example.test", completed)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(update, (True, False)))
        self.assertTrue(all(result["ok"] for result in results), results)
        task = betagir.get_task(task_id)
        goal = self.read_goal(goal_id)
        self.assertIn(task["status"], ("completed", "pending"))
        self.assertEqual(goal["xp"], 20 if task["status"] == "completed" else 0)

    def test_failed_task_commit_rolls_back_task_and_xp(self):
        goal_id = self.make_goal()
        task_id = self.make_task(goal_id)
        real_get_db = betagir.get_db

        class FailedCommit:
            def __init__(self, conn):
                self.conn = conn
            def cursor(self):
                return self.conn.cursor()
            def commit(self):
                raise sqlite3.OperationalError("simulated commit failure")
            def rollback(self):
                return self.conn.rollback()
            def close(self):
                return self.conn.close()

        with mock.patch.object(betagir, "get_db", side_effect=lambda: FailedCommit(real_get_db())):
            result = betagir.set_task_completion(task_id, "student@example.test", True)
        self.assertFalse(result["ok"])
        self.assertEqual(betagir.get_task(task_id)["status"], "pending")
        self.assertEqual(self.read_goal(goal_id)["xp"], 0)

    def test_chat_request_body_is_not_written_to_stdout_or_stderr(self):
        self.login_as("student@example.test")
        sentinel = "PRIVATE_STUDENT_PROMPT_8f3a"
        conn = betagir.get_db()
        try:
            cursor = conn.execute("INSERT INTO chats(user_email, title) VALUES(?, ?)",
                                  ("student@example.test", "Existing test chat"))
            chat_id = cursor.lastrowid
            conn.commit()
        finally:
            conn.close()
        output = io.StringIO()
        with mock.patch.object(betagir, "ask_ai", return_value="A safe answer"), \
             mock.patch.object(betagir, "extract_memory", return_value=None), \
             contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            response = self.client.post("/ask", json={"prompt": sentinel, "chat_id": chat_id})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(sentinel, output.getvalue())

    def test_ai_provider_exception_details_are_not_logged(self):
        sentinel = "PRIVATE_PROVIDER_DETAIL_72bd"
        fake_client = mock.Mock()
        fake_client.models.generate_content.side_effect = RuntimeError(sentinel)
        with mock.patch.object(betagir, "client", fake_client):
            with self.assertRaises(Exception):
                with self.assertLogs(betagir.app.logger, level="WARNING") as captured:
                    betagir.generate_ai_response("safe test prompt")
        self.assertNotIn(sentinel, "\n".join(captured.output))

    def test_session_identity_wins_and_cross_user_access_is_blocked(self):
        goal_id = self.make_goal(email="owner@example.test")
        task_id = self.make_task(goal_id)
        self.login_as("other@example.test")
        self.assertEqual(self.client.get(f"/api/goal/{goal_id}").status_code, 403)
        self.assertEqual(self.client.put(f"/api/goal/{goal_id}", json={"goal_name": "stolen"}).status_code, 403)
        self.assertEqual(self.client.delete(f"/api/goal/{goal_id}").status_code, 403)
        self.assertEqual(self.client.get(f"/api/tasks/{goal_id}").status_code, 403)
        self.assertEqual(self.client.put(f"/api/task/{task_id}", json={"title": "stolen"}).status_code, 403)
        self.assertEqual(self.client.post("/api/tasks", json={"goal_id": goal_id, "title": "stolen"}).status_code, 403)
        self.assertEqual(self.client.post(f"/api/task/{task_id}/complete").status_code, 403)
        self.assertEqual(self.client.post(f"/api/task/{task_id}/uncomplete").status_code, 403)
        self.assertEqual(self.client.post(f"/api/goal/{goal_id}/archive", json={"archived": True}).status_code, 403)
        self.assertEqual(self.client.get(f"/api/study/today/{goal_id}").status_code, 403)
        self.assertEqual(self.client.get(f"/api/study/history/{goal_id}").status_code, 403)
        self.assertEqual(self.client.get(f"/api/study/weekly/{goal_id}").status_code, 403)
        self.assertEqual(self.client.get(f"/api/dashboard/{goal_id}").status_code, 403)
        self.assertEqual(self.client.post("/api/study-session", json={"goal_id": goal_id, "minutes": 5}).status_code, 403)
        self.assertEqual(self.client.post("/api/generate-roadmap", json={"goal_id": goal_id}).status_code, 403)
        self.assertEqual(self.client.get(f"/api/goals/owner@example.test").status_code, 403)
        self.assertEqual(self.client.post("/api/goals", json={
            "goal_name": "not owned", "user_email": "owner@example.test"
        }).status_code, 201)
        created = self.client.get("/api/goals").get_json()["goals"]
        self.assertEqual([goal["user_email"] for goal in created], ["other@example.test"])

    def test_logout_requires_login_for_goal_endpoints(self):
        goal_id = self.make_goal()
        self.client.get("/logout")
        self.assertEqual(self.client.get("/api/goals").status_code, 401)
        self.assertEqual(self.client.post("/api/task/1/complete").status_code, 401)
        self.login_as("student@example.test")
        self.assertEqual(self.client.get(f"/api/goal/{goal_id}").status_code, 200)

    def test_frontend_request_helper_rejects_failed_http_response(self):
        with open(os.path.join(os.path.dirname(__file__), "CHAT.HTML"), encoding="utf-8") as source:
            html = source.read()
        start = html.index("    async function requestJSON(url, options) {")
        end = html.index("\n    function today()", start)
        helper = html[start:end].replace("    async function requestJSON", "async function requestJSON", 1)
        script = ("global.fetch = async () => ({ok:false,status:503,json:async()=>({success:false,message:'offline'})});\n" + helper +
                  "\nrequestJSON('/api/goals', {}).then(()=>process.exit(1)).catch(error=>{if(error.message!=='offline')process.exit(2);});")
        result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        network_script = ("global.fetch = async () => { throw new Error('offline'); };\n" + helper +
                          "\nrequestJSON('/api/goals', {}).then(()=>process.exit(1)).catch(error=>{if(error.message!=='offline')process.exit(2);});")
        network_result = subprocess.run(["node", "-e", network_script], capture_output=True, text=True, check=False)
        self.assertEqual(network_result.returncode, 0, network_result.stderr)

    def test_dashboard_does_not_use_browser_storage_as_goal_authority(self):
        with open(os.path.join(os.path.dirname(__file__), "CHAT.HTML"), encoding="utf-8") as source:
            html = source.read()
        dashboard = html.split('const dashboard = $("plannerDashboard")', 1)[1].split("}());", 1)[0]
        self.assertNotIn("localStorage", dashboard)
        self.assertIn("Retry save", dashboard)
        self.assertIn("/api/goals", dashboard)

    def test_chart_uses_backend_ordered_dates_without_browser_timezone_rebucketing(self):
        with open(os.path.join(os.path.dirname(__file__), "CHAT.HTML"), encoding="utf-8") as source:
            html = source.read()
        chart_function = html.split("function renderChart(goal)", 1)[1].split("function resetWizard", 1)[0]
        self.assertIn("goal.history[index]?.completed", chart_function)
        self.assertNotIn("toISOString", chart_function)

    def test_goal_dashboard_javascript_parses(self):
        with open(os.path.join(os.path.dirname(__file__), "CHAT.HTML"), encoding="utf-8") as source:
            html = source.read()
        marker = '    const $ = (id) => document.getElementById(id);'
        marker_at = html.index(marker)
        start = html.rfind("<script>", 0, marker_at)
        end = html.index("  </script>", marker_at)
        result = subprocess.run(["node", "--check", "-"], input=html[start + len("<script>"):end], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_roadmap_view_uses_selected_owned_goal_and_surfaces_failures(self):
        with open(os.path.join(os.path.dirname(__file__), "CHAT.HTML"), encoding="utf-8") as source:
            html = source.read()
        self.assertIn('dashboard.dataset.selectedGoalId = goal ? goal.id : ""', html)
        self.assertIn('fetch("/api/goal/" + encodeURIComponent(selectedGoalId))', html)
        roadmap_script = html.split('const toItems =', 1)[1].split("</script>", 1)[0]
        self.assertIn("response.ok", roadmap_script)
        self.assertIn("different goal", roadmap_script)
        marker = '    const toItems = (value) =>'
        marker_at = html.index(marker)
        start = html.rfind("<script>", 0, marker_at)
        end = html.index("  </script>", marker_at)
        result = subprocess.run(["node", "--check", "-"], input=html[start + len("<script>"):end], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_roadmap_view_selects_each_goal_and_renders_missing_goal_error(self):
        with open(os.path.join(os.path.dirname(__file__), "CHAT.HTML"), encoding="utf-8") as source:
            html = source.read()
        marker = '    const toItems = (value) =>'
        marker_at = html.index(marker)
        start = html.rfind("<script>", 0, marker_at)
        end = html.index("  </script>", marker_at)
        roadmap_script = html[start + len("<script>"):end]
        harness = r'''
const assert = require("node:assert/strict");
class Element {
  constructor() { this.children = []; this.dataset = {}; this.listeners = {}; this.attributes = {}; this.className = ""; this.textContent = ""; this.classList = { values: new Set(), add: (v) => this.classList.values.add(v), remove: (v) => this.classList.values.delete(v) }; }
  appendChild(child) { this.children.push(child); return child; }
  replaceChildren() { this.children = []; }
  addEventListener(name, fn) { this.listeners[name] = fn; }
  setAttribute(name, value) { this.attributes[name] = value; }
}
const elements = Object.fromEntries(["fullRoadmapPage", "fullRoadmapContent", "fullRoadmapTitle", "plannerDashboard", "viewFullRoadmap", "fullRoadmapBack"].map((id) => [id, new Element()]));
global.document = { getElementById: (id) => elements[id], createElement: () => new Element(), addEventListener: () => {} };
let requested = [];
global.fetch = async (url) => {
  requested.push(url);
  const id = Number(url.split("/").pop());
  return { ok: true, json: async () => ({ success: true, goal: { id, goal_name: "Goal " + id, roadmap: { months: [{ month: id, weeks: [{ week: 1, tasks: [{ title: "Roadmap " + id }] }] }] }, tasks: [{ title: "Task " + id, status: "pending" }] } }) };
};
'''
        assertions = r'''
(async () => {
  for (const id of [41, 42]) {
    elements.plannerDashboard.dataset.selectedGoalId = String(id);
    await elements.viewFullRoadmap.listeners.click();
    assert.equal(requested.at(-1), "/api/goal/" + id);
    assert.equal(elements.fullRoadmapTitle.textContent, "Goal " + id + " · Full Roadmap");
    const rendered = JSON.stringify(elements.fullRoadmapContent.children);
    assert.ok(rendered.includes("Roadmap " + id));
    assert.ok(rendered.includes("Task " + id));
    assert.ok(!rendered.includes("Roadmap " + (id === 41 ? 42 : 41)));
  }
  global.fetch = async () => ({ ok: false, status: 404, json: async () => ({ success: false, message: "missing goal" }) });
  elements.plannerDashboard.dataset.selectedGoalId = "404";
  await elements.viewFullRoadmap.listeners.click();
  assert.ok(JSON.stringify(elements.fullRoadmapContent.children).includes("missing goal"));
  assert.ok(elements.fullRoadmapPage.classList.values.has("is-open"));
})().catch((error) => { console.error(error); process.exit(1); });
'''
        result = subprocess.run(["node", "-e", harness + roadmap_script + assertions], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        shutil.rmtree(TEST_ROOT, ignore_errors=True)
