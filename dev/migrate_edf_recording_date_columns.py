import sqlalchemy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import settings
from database import engine


def _column_data_type(conn, table_name: str, column_name: str):
    query = sqlalchemy.text(
        """
        SELECT DATA_TYPE
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = :schema_name
          AND TABLE_NAME = :table_name
          AND COLUMN_NAME = :column_name
        """
    )
    return conn.execute(
        query,
        {
            "schema_name": settings.DB_NAME,
            "table_name": table_name,
            "column_name": column_name,
        },
    ).scalar()


def _index_exists(conn, table_name: str, index_name: str) -> bool:
    query = sqlalchemy.text(
        """
        SELECT 1
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = :schema_name
          AND TABLE_NAME = :table_name
          AND INDEX_NAME = :index_name
        LIMIT 1
        """
    )
    row = conn.execute(
        query,
        {
            "schema_name": settings.DB_NAME,
            "table_name": table_name,
            "index_name": index_name,
        },
    ).first()
    return row is not None


def main() -> None:
    conn = engine.connect()
    try:
        conn.execute(sqlalchemy.text("SET SESSION innodb_strict_mode=OFF"))

        data_type = _column_data_type(conn, "edf_files", "recording_date")
        if data_type is None:
            conn.execute(
                sqlalchemy.text(
                    "ALTER TABLE edf_files ADD COLUMN recording_date DATE NULL"
                )
            )
            print("recording_date column added as DATE")
        elif data_type.lower() != "date":
            conn.execute(
                sqlalchemy.text(
                    "ALTER TABLE edf_files ADD COLUMN IF NOT EXISTS recording_date_new DATE NULL"
                )
            )
            conn.execute(
                sqlalchemy.text(
                    """
                    UPDATE edf_files
                    SET recording_date_new = COALESCE(
                        STR_TO_DATE(recording_date, '%Y-%m-%d'),
                        STR_TO_DATE(recording_date, '%Y/%m/%d'),
                        STR_TO_DATE(recording_date, '%d.%m.%Y'),
                        STR_TO_DATE(recording_date, '%d.%m.%y')
                    )
                    WHERE recording_date IS NOT NULL
                      AND recording_date <> ''
                    """
                )
            )
            conn.execute(sqlalchemy.text("ALTER TABLE edf_files DROP COLUMN recording_date"))
            conn.execute(
                sqlalchemy.text(
                    "ALTER TABLE edf_files CHANGE COLUMN recording_date_new recording_date DATE NULL"
                )
            )
            print("recording_date column converted to DATE")

        conn.execute(
            sqlalchemy.text(
                "ALTER TABLE edf_files ADD COLUMN IF NOT EXISTS recording_start_at DATETIME NULL"
            )
        )

        if not _index_exists(conn, "edf_files", "idx_edf_files_recording_date"):
            conn.execute(
                sqlalchemy.text(
                    "CREATE INDEX idx_edf_files_recording_date ON edf_files (recording_date)"
                )
            )

        conn.commit()
        conn.execute(sqlalchemy.text("SET SESSION innodb_strict_mode=ON"))
        conn.commit()
        print("done: recording_date/date + recording_start_at/datetime ensured")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
