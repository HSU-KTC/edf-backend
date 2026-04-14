import argparse
import logging
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import SessionLocal, EDFFile
from edf_utils import extract_edf_metadata
from minio_client import get_minio_client

logger = logging.getLogger(__name__)


def backfill_recording_dates(
    db: Session,
    minio_client: Any,
    metadata_extractor: Callable[[bytes], Dict[str, Any]] = extract_edf_metadata,
    batch_size: int = 200,
    limit: Optional[int] = None,
    dry_run: bool = False,
) -> Dict[str, int]:
    stats = {
        "scanned": 0,
        "skipped_has_value": 0,
        "updated": 0,
        "missing_file": 0,
        "parse_failed": 0,
        "errors": 0,
    }

    query = db.query(EDFFile).order_by(EDFFile.id.asc())
    if limit is not None:
        query = query.limit(limit)

    pending_in_batch = 0

    for record in query.yield_per(max(batch_size, 1)):
        stats["scanned"] += 1

        if record.recording_date is not None:
            stats["skipped_has_value"] += 1
            continue

        try:
            file_content = minio_client.download_file(record.minio_object_name)
        except Exception as exc:
            stats["missing_file"] += 1
            logger.warning(
                "[backfill] file read failed; id=%s object=%s error=%s",
                record.id,
                record.minio_object_name,
                exc,
            )
            continue

        try:
            metadata = metadata_extractor(file_content)
            recording_date = metadata.get("recording_date")
            recording_start_at = metadata.get("recording_start_at")

            if metadata.get("parse_warning"):
                logger.warning(
                    "[backfill] parse warning; id=%s warning=%s",
                    record.id,
                    metadata["parse_warning"],
                )

            if recording_date is None:
                stats["parse_failed"] += 1
                continue

            if not dry_run:
                record.recording_date = recording_date
                record.recording_start_at = recording_start_at
                pending_in_batch += 1

                if pending_in_batch >= max(batch_size, 1):
                    db.commit()
                    pending_in_batch = 0

            stats["updated"] += 1

        except Exception as exc:
            stats["errors"] += 1
            db.rollback()
            logger.exception("[backfill] unexpected error; id=%s error=%s", record.id, exc)
            continue

    if not dry_run and pending_in_batch > 0:
        db.commit()

    logger.info(
        "[backfill] done scanned=%s skipped_has_value=%s updated=%s missing_file=%s parse_failed=%s errors=%s",
        stats["scanned"],
        stats["skipped_has_value"],
        stats["updated"],
        stats["missing_file"],
        stats["parse_failed"],
        stats["errors"],
    )

    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill EDF recording_date from MinIO EDF headers")
    parser.add_argument("--batch-size", type=int, default=200, help="commit batch size")
    parser.add_argument("--limit", type=int, default=None, help="max rows to scan")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="calculate stats without DB update",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="logging level",
    )
    args = parser.parse_args()

    logging.basicConfig(level=getattr(logging, args.log_level))

    db = SessionLocal()
    try:
        minio_client = get_minio_client()
        stats = backfill_recording_dates(
            db=db,
            minio_client=minio_client,
            batch_size=args.batch_size,
            limit=args.limit,
            dry_run=args.dry_run,
        )
        print(stats)
    finally:
        db.close()


if __name__ == "__main__":
    main()
