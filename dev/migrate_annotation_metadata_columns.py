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
    # Respiratory — 세부 이벤트 카운트
    ("apnea_count", "VARCHAR(50) NULL"),
    ("central_apnea_count", "VARCHAR(50) NULL"),
    ("obstructive_apnea_count", "VARCHAR(50) NULL"),
    ("mixed_apnea_count", "VARCHAR(50) NULL"),
    ("hypopnea_count", "VARCHAR(50) NULL"),
    ("central_hypopnea_count", "VARCHAR(50) NULL"),
    ("obstructive_hypopnea_count", "VARCHAR(50) NULL"),
    ("unclassified_hypopnea_count", "VARCHAR(50) NULL"),
    ("rera_count", "VARCHAR(50) NULL"),
    ("apnea_hypopnea_rem_count", "VARCHAR(50) NULL"),
    ("total_apnea_hypopnea_time_min", "VARCHAR(50) NULL"),
    ("longest_apnea_sec", "VARCHAR(50) NULL"),
    ("longest_hypopnea_min", "VARCHAR(50) NULL"),
    ("total_csb_time_sec", "VARCHAR(50) NULL"),
    ("csb_phases_count", "VARCHAR(50) NULL"),
    # Snoring
    ("snoring_index_si_per_hour", "VARCHAR(50) NULL"),
    ("snoring_index_rem_per_hour", "VARCHAR(50) NULL"),
    ("snoring_index_irregular_per_hour", "VARCHAR(50) NULL"),
    ("total_snoring_time_min", "VARCHAR(50) NULL"),
    # Pulse / ECG
    ("min_pulse", "VARCHAR(50) NULL"),
    ("max_pulse", "VARCHAR(50) NULL"),
    ("mean_pulse", "VARCHAR(50) NULL"),
    ("pulse_variances_count", "VARCHAR(50) NULL"),
    ("pulse_variance_index_per_hour", "VARCHAR(50) NULL"),
    ("max_hf", "VARCHAR(50) NULL"),
    ("mean_hf", "VARCHAR(50) NULL"),
    ("min_hf", "VARCHAR(50) NULL"),
    ("bradycardia_count", "VARCHAR(50) NULL"),
    ("tachycardia_count", "VARCHAR(50) NULL"),
    ("extrasyst_count", "VARCHAR(50) NULL"),
    # Pulseox 세부
    ("mean_desaturation_duration_sec", "VARCHAR(50) NULL"),
    ("longest_desaturation_sec", "VARCHAR(50) NULL"),
    ("mean_desaturation_pct", "VARCHAR(50) NULL"),
    ("total_desaturation_time_min", "VARCHAR(50) NULL"),
    ("desaturation_time_per_hour", "VARCHAR(50) NULL"),
    # Leg movement
    ("lim_count", "VARCHAR(50) NULL"),
    ("limi_per_hour", "VARCHAR(50) NULL"),
    ("non_plm_count", "VARCHAR(50) NULL"),
    ("non_plmi_per_hour", "VARCHAR(50) NULL"),
    ("plm_count", "VARCHAR(50) NULL"),
    ("plmi_per_hour", "VARCHAR(50) NULL"),
]


def main() -> None:
    conn = engine.connect()
    try:
        # VARCHAR 다수 컬럼으로 인한 행 크기 초과 방지:
        # DYNAMIC 포맷에서 실제 데이터는 off-page 저장이 가능하므로
        # strict 검사(최대 가능 크기 기반)만 비활성화합니다.
        conn.execute(sqlalchemy.text("SET SESSION innodb_strict_mode=OFF"))

        for name, ddl in COLUMNS:
            sql = f"ALTER TABLE annotations ADD COLUMN IF NOT EXISTS {name} {ddl}"
            conn.execute(sqlalchemy.text(sql))
        conn.commit()

        conn.execute(sqlalchemy.text("SET SESSION innodb_strict_mode=ON"))
        conn.commit()
        print(f"done: {len(COLUMNS)} columns ensured")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
