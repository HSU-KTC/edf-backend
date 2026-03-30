import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import SessionLocal, Annotation

fields = [
    "surname", "first_name", "begin_time", "end_time",
    "ahi_per_hour", "rdi_per_hour", "odi_per_hour",
    "findings_ahi", "findings_min_spo2",
    "apnea_count", "hypopnea_count", "desaturations_count", "plmi_per_hour",
]

db = SessionLocal()
try:
    rows = db.query(Annotation).order_by(Annotation.id.desc()).limit(20).all()
    for a in rows:
        vals = {k: getattr(a, k, None) for k in fields}
        filled = sum(1 for v in vals.values() if v not in (None, ""))
        print(f"id={a.id} file={a.original_filename} edf={a.edf_file_id} filled={filled}/13 content={'Y' if a.content else 'N'} parsed={'Y' if a.parsed_data else 'N'}")
        print(json.dumps(vals, ensure_ascii=False))
        print("-" * 100)
finally:
    db.close()
