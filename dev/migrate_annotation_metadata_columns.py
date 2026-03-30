import sqlalchemy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import engine


COLUMNS = [
    ("surname", "VARCHAR(255) NULL"),
    ("first_name", "VARCHAR(255) NULL"),
    ("date_of_birth", "VARCHAR(50) NULL"),
    ("pat_number", "VARCHAR(255) NULL"),
    ("nhs_no", "VARCHAR(255) NULL"),
    ("comment", "LONGTEXT NULL"),
    ("height", "VARCHAR(50) NULL"),
    ("weight", "VARCHAR(50) NULL"),
    ("sex", "VARCHAR(50) NULL"),
    ("bmi", "VARCHAR(50) NULL"),
    ("begin_time", "VARCHAR(100) NULL"),
    ("end_time", "VARCHAR(100) NULL"),
    ("meas_time_tib", "VARCHAR(100) NULL"),
    ("light_off", "VARCHAR(100) NULL"),
    ("evaluation_period_spt", "VARCHAR(100) NULL"),
    ("evaluation_time_tst", "VARCHAR(100) NULL"),
    ("artifact", "VARCHAR(100) NULL"),
    ("findings_text", "LONGTEXT NULL"),
    ("findings_ahi", "VARCHAR(50) NULL"),
    ("findings_min_spo2", "VARCHAR(50) NULL"),
    ("findings_sleep_efficiency", "VARCHAR(50) NULL"),
    ("scorer_name", "VARCHAR(255) NULL"),
    ("ahi_per_hour", "VARCHAR(50) NULL"),
    ("rdi_per_hour", "VARCHAR(50) NULL"),
    ("apnea_index_per_hour", "VARCHAR(50) NULL"),
    ("hypopnea_index_per_hour", "VARCHAR(50) NULL"),
    ("ahi_in_rem_per_hour", "VARCHAR(50) NULL"),
    ("odi_per_hour", "VARCHAR(50) NULL"),
    ("odi_rem_per_hour", "VARCHAR(50) NULL"),
    ("desaturations_count", "VARCHAR(50) NULL"),
    ("desaturations_rem_count", "VARCHAR(50) NULL"),
    ("desaturations_lt90_count", "VARCHAR(50) NULL"),
    ("lowest_desaturation", "VARCHAR(50) NULL"),
    ("mean_saturation", "VARCHAR(50) NULL"),
    ("min_saturation", "VARCHAR(50) NULL"),
    ("time_below_90_pct", "VARCHAR(50) NULL"),
    ("snoring_index_si_per_hour", "VARCHAR(50) NULL"),
    ("total_snoring_time_min", "VARCHAR(50) NULL"),
    ("min_pulse", "VARCHAR(50) NULL"),
    ("max_pulse", "VARCHAR(50) NULL"),
    ("mean_pulse", "VARCHAR(50) NULL"),
    ("pulse_variance_index_per_hour", "VARCHAR(50) NULL"),
    ("max_hf", "VARCHAR(50) NULL"),
    ("mean_hf", "VARCHAR(50) NULL"),
    ("min_hf", "VARCHAR(50) NULL"),
    ("lim_count", "VARCHAR(50) NULL"),
    ("limi_per_hour", "VARCHAR(50) NULL"),
    ("plm_count", "VARCHAR(50) NULL"),
    ("plmi_per_hour", "VARCHAR(50) NULL"),
]


def main() -> None:
    conn = engine.connect()
    try:
        for name, ddl in COLUMNS:
            sql = f"ALTER TABLE annotations ADD COLUMN IF NOT EXISTS {name} {ddl}"
            conn.execute(sqlalchemy.text(sql))
        conn.commit()
        print(f"done: {len(COLUMNS)} columns ensured")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
