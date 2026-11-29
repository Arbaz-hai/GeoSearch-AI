import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4


class ImportJobs:
    """One writer with a durable status record and idempotent per-image indexing."""

    def __init__(self, services, writer):
        self.services, self.writer = services, writer
        self.db = services.settings.index_dir / "imports.sqlite"
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="image-import")
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,source TEXT,state TEXT,total INT,done INT,added INT,duplicates INT,failed INT,errors TEXT)"
            )
            conn.execute(
                "UPDATE jobs SET state='interrupted' WHERE state IN ('queued','running')"
            )

    def create(self, path):
        source = Path(path).expanduser().resolve()
        if not source.exists():
            raise ValueError("That local file or folder does not exist.")
        job = uuid4().hex
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "INSERT INTO jobs VALUES(?,?,'queued',0,0,0,0,0,'[]')",
                (job, str(source)),
            )
        self.pool.submit(self.run, job, source)
        return {"id": job}

    def recent(self):
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY rowid DESC LIMIT 16"
            ).fetchall()
        return [
            {
                **dict(row),
                "source": Path(row["source"]).name,
                "errors": json.loads(row["errors"]),
            }
            for row in rows
        ]

    def retry(self, job):
        with sqlite3.connect(self.db) as conn:
            row = conn.execute(
                "SELECT source FROM jobs WHERE id=? AND state IN ('failed','partial','interrupted')",
                (job,),
            ).fetchone()
        if not row:
            raise ValueError("Only failed or interrupted imports can be retried.")
        return self.create(row[0])

    def run(self, job, source):
        ingest = self.services.ingest
        added = duplicates = failed = done = total = 0
        errors = []

        def save(state):
            with sqlite3.connect(self.db) as conn:
                conn.execute(
                    "UPDATE jobs SET state=?,total=?,done=?,added=?,duplicates=?,failed=?,errors=? WHERE id=?",
                    (
                        state,
                        total,
                        done,
                        added,
                        duplicates,
                        failed,
                        json.dumps(errors),
                        job,
                    ),
                )

        try:
            save("running")
            if source.suffix.lower() == ".zip" and source.is_file():
                source = ingest._extract_zip(source, lambda _: None)
            files = ingest._supported_files(source)
            total = len(files)
            if not total:
                raise ValueError("No supported images were found.")
            save("running")
            for file in files:
                try:
                    with self.writer:
                        result = ingest.ingest_scene(file, trigger_change=False)
                    if result["status"] == "duplicate":
                        duplicates += 1
                    else:
                        added += 1
                except Exception as exc:
                    failed += 1
                    if len(errors) < 12:
                        errors.append(f"{file.name}: {exc}")
                done += 1
                save("running")
            save(
                "partial"
                if failed and failed < total
                else "failed"
                if failed
                else "complete"
            )
        except Exception as exc:
            errors.append(str(exc))
            save("failed")
