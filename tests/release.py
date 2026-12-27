"""Exercise two solutions to 04 in one disposable working copy. The starter runs in smoke.sh."""
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "tracks/incidents/04-stopped-by-a-migration"

# Run the walkthrough itself, without shipping the repair in the starter image.
MIGRATE = '''
def migrate():
    import time

    with psycopg.connect(config.DATABASE_URL, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(1)")
        conn.execute("SET lock_timeout = '150ms'")
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if conn.execute("SELECT 1 FROM migrations WHERE name = %s", (f.name,)).fetchone():
                continue
            while True:
                try:
                    if f.name.startswith(("005_", "006_")):
                        for statement in f.read_text().split("-- separate command"):
                            conn.execute(statement)
                        conn.execute("INSERT INTO migrations (name) VALUES (%s)", (f.name,))
                    else:
                        with conn.transaction():
                            conn.execute(f.read_text())
                            conn.execute("INSERT INTO migrations (name) VALUES (%s)", (f.name,))
                    break
                except psycopg.errors.LockNotAvailable:
                    time.sleep(1)
'''


def repair(project):
    sql = (LAB / "walkthrough.md").read_text().split("-- 003_last_activity.sql")[1].split("```")[0]
    column, rest = sql.split("-- 004_comments_of_2_3.sql")
    trigger, rest = rest.split("-- 005_history.sql", 1)
    history, index = rest.split("-- 006_index.sql", 1)
    migrations = project / "migrations"
    (migrations / "003_last_activity.sql").write_text(column)
    (migrations / "004_comments.sql").write_text(trigger)
    (migrations / "005_history.sql").write_text(history.split("\n", 1)[1].replace("DO $$", "-- separate command\nDO $$"))
    (migrations / "006_index.sql").write_text(index.split("\n", 1)[1].replace("CREATE INDEX", "-- separate command\nCREATE INDEX"))
    db = project / "tag/db.py"
    db.write_text(db.read_text().split("def migrate():")[0] + MIGRATE)


def run(folder):
    project = folder / "release"
    env = {**os.environ, "POLY_HOME": str(folder / "home")}

    def poly(*args, expected=0):
        result = subprocess.run([ROOT / "poly", *args], env=env, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print(result.stdout, flush=True)
        if result.returncode != expected:
            raise RuntimeError(f"poly {args}: expected exit {expected}, got {result.returncode}")
        return result.stdout

    try:
        poly("start", "incidents/04", "--dir", project)
        repair(project)
        poly("check", "--project", project)
        # A faulty read model treats two independent comments with the same text as retries.
        posts = project / "tag/posts.py"
        source = posts.read_text()
        head, body = source.split("def comments(req, post_id):")
        body = body.replace('return 200, {"items": cur.fetchall()}',
                            'rows = {row["text"]: row for row in cur.fetchall()}\n'
                            '        return 200, {"items": list(rows.values())}')
        posts.write_text(head + "def comments(req, post_id):" + body)
        output = poly("check", "--project", project, expected=1)
        if "missing comment " not in output or "✗ 2 rollout" not in output:
            raise RuntimeError("the release must fail specifically on a missing acknowledged comment")
    finally:
        if (project / ".poly/id").exists():
            poly("uninstall", "--project", project, "--yes")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temporary:
        run(Path(temporary))
