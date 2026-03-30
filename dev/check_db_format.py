import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sqlalchemy
from database import engine

with engine.connect() as conn:
    for q in [
        "SHOW VARIABLES LIKE 'innodb_file_format'",
        "SHOW VARIABLES LIKE 'innodb_default_row_format'",
        "SHOW VARIABLES LIKE 'innodb_file_per_table'",
        "SHOW VARIABLES LIKE 'innodb_strict_mode'",
        "SELECT ROW_FORMAT FROM information_schema.TABLES WHERE TABLE_NAME='annotations'",
    ]:
        try:
            rows = list(conn.execute(sqlalchemy.text(q)))
            print(q)
            for r in rows:
                print("  ", r)
        except Exception as e:
            print(q, "->", e)
