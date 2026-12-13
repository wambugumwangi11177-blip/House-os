"""Single web replica. Catch up today's tasks after a restart."""
import asyncio
import logging
import os
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.households import home_codes, open_home
from execution import settings
from execution.accuracy import snapshot
from orchestration import daily

log = logging.getLogger("uvicorn.error")


def backup(day):
    import boto3
    from botocore.config import Config
    s3 = boto3.client("s3", endpoint_url=os.environ["BACKUP_ENDPOINT"], region_name="auto",
                      config=Config(s3={"addressing_style": "virtual"}, signature_version="s3v4",
                                    request_checksum_calculation="when_required"))
    bucket = os.environ["BACKUP_BUCKET"]
    key = f"daily/{day}.dump"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "house.dump"
        env = {"PATH": os.environ["PATH"]}
        subprocess.run(["pg_dump", "-d", os.environ["DATABASE_URL"], "-Fc", "--no-owner", "--no-privileges", "-f", path],
                       check=True, env=env, timeout=600)
        subprocess.run(["pg_restore", "--list", path], check=True, stdout=subprocess.DEVNULL)
        s3.upload_file(str(path), bucket, key)
        if s3.head_object(Bucket=bucket, Key=key)["ContentLength"] != path.stat().st_size:
            raise RuntimeError("Backup size mismatch")
        log.info("Verified database backup %s (%d bytes)", key, path.stat().st_size)


def tick():
    local = datetime.now(ZoneInfo("Africa/Nairobi"))
    day = local.date().isoformat()
    for code in home_codes():
        for name, hour, job in [("forecast", 0, snapshot), ("backup", 0, backup), ("morning", 7, daily.morning), ("evening", 17, daily.evening)]:
            if local.hour < hour or (code and name == "backup"):
                continue
            try:
                with open_home(code) as session:
                    key = "job_" + name
                    if settings.get(session, key) == day:
                        continue
                    job(day if name == "backup" else session)
                    settings.put(session, key, day)
                    session.commit()
                    log.info("Completed %s for %s", name, day)
            except Exception as exc:
                log.error("Job %s failed (%s), retrying in five minutes", name, type(exc).__name__)


async def run():
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception as exc:
            log.error("Scheduler unavailable (%s), retrying in five minutes", type(exc).__name__)
        await asyncio.sleep(300)
