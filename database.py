from sqlalchemy import create_engine, Column, Integer, String, DateTime, Date, Boolean, ForeignKey, Text, text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from datetime import datetime
from config import settings

# MariaDB 데이터베이스 설정
engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=3600,
    echo=False
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


class User(Base):
    """사용자 모델"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    name = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)
    is_admin = Column(Boolean, default=False)  # 관리자 여부

    # 관계 설정
    edf_files = relationship("EDFFile", back_populates="owner")


class EDFFile(Base):
    """EDF 파일 정보를 저장하는 모델 (MinIO 경로 저장)"""
    __tablename__ = "edf_files"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    filename = Column(String(255), nullable=False, index=True)
    original_filename = Column(String(255), nullable=False)
    file_size = Column(Integer, nullable=False)
    upload_date = Column(DateTime, default=datetime.utcnow, index=True)

    # MinIO 저장 경로 (사용자별 경로 포함)
    minio_object_name = Column(String(500), nullable=False, unique=True)

    # 사용자 연결
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    owner = relationship("User", back_populates="edf_files")

    # EDF 메타데이터
    patient_id = Column(String(255))
    recording_date = Column(Date, nullable=True, index=True)
    recording_start_at = Column(DateTime, nullable=True)
    start_time = Column(String(50))
    duration = Column(String(100))
    num_signals = Column(Integer)
    signal_labels = Column(LONGTEXT)  # JSON 형식으로 저장
    file_hash = Column(String(128), index=True)


class Annotation(Base):
    """어노테이션(XML) 파일 정보를 저장하는 모델"""
    __tablename__ = "annotations"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    filename = Column(String(255), nullable=False, index=True)
    original_filename = Column(String(255), nullable=False)
    file_size = Column(Integer, nullable=False)
    upload_date = Column(DateTime, default=datetime.utcnow, index=True)

    # MinIO 저장 경로
    minio_object_name = Column(String(500), nullable=False, unique=True)

    # 사용자 연결
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    owner = relationship("User")

    # 연결된 EDF 파일(선택적)
    edf_file_id = Column(Integer, ForeignKey("edf_files.id"), nullable=True, index=True)
    edf_file = relationship("EDFFile")

    # XML 내용 원문 저장(선택적)
    content = Column(LONGTEXT)

    # XML에서 추출한 구조화 데이터(JSON 문자열)
    parsed_data = Column(LONGTEXT)

    # 기본 정보
    surname = Column(Text)
    first_name = Column(Text)
    date_of_birth = Column(Text)
    pat_number = Column(Text)
    nhs_no = Column(Text)
    comment = Column(LONGTEXT)
    height = Column(Text)
    weight = Column(Text)
    sex = Column(Text)
    bmi = Column(Text)
    begin_time = Column(Text)
    end_time = Column(Text)
    meas_time_tib = Column(Text)
    light_off = Column(Text)
    evaluation_period_spt = Column(Text)
    evaluation_time_tst = Column(Text)
    artifact = Column(Text)

    # Findings / Report
    findings_text = Column(LONGTEXT)
    findings_ahi = Column(Text)
    findings_min_spo2 = Column(Text)
    findings_sleep_efficiency = Column(Text)
    scorer_name = Column(Text)

    # Respiratory / Pulseoximetry
    ahi_per_hour = Column(Text)
    rdi_per_hour = Column(Text)
    apnea_index_per_hour = Column(Text)
    hypopnea_index_per_hour = Column(Text)
    ahi_in_rem_per_hour = Column(Text)
    odi_per_hour = Column(Text)
    odi_rem_per_hour = Column(Text)
    desaturations_count = Column(Text)
    desaturations_rem_count = Column(Text)
    desaturations_lt90_count = Column(Text)
    lowest_desaturation = Column(Text)
    mean_saturation = Column(Text)
    min_saturation = Column(Text)
    time_below_90_pct = Column(Text)

    # Respiratory — 세부 이벤트 카운트
    apnea_count = Column(Text)
    central_apnea_count = Column(Text)
    obstructive_apnea_count = Column(Text)
    mixed_apnea_count = Column(Text)
    hypopnea_count = Column(Text)
    central_hypopnea_count = Column(Text)
    obstructive_hypopnea_count = Column(Text)
    unclassified_hypopnea_count = Column(Text)
    rera_count = Column(Text)
    apnea_hypopnea_rem_count = Column(Text)
    total_apnea_hypopnea_time_min = Column(Text)
    longest_apnea_sec = Column(Text)
    longest_hypopnea_min = Column(Text)
    total_csb_time_sec = Column(Text)
    csb_phases_count = Column(Text)

    # Snoring / Pulse / ECG / Leg movement
    snoring_index_si_per_hour = Column(Text)
    snoring_index_rem_per_hour = Column(Text)
    snoring_index_irregular_per_hour = Column(Text)
    total_snoring_time_min = Column(Text)
    min_pulse = Column(Text)
    max_pulse = Column(Text)
    mean_pulse = Column(Text)
    pulse_variances_count = Column(Text)
    pulse_variance_index_per_hour = Column(Text)
    max_hf = Column(Text)
    mean_hf = Column(Text)
    min_hf = Column(Text)
    bradycardia_count = Column(Text)
    tachycardia_count = Column(Text)
    extrasyst_count = Column(Text)
    mean_desaturation_duration_sec = Column(Text)
    longest_desaturation_sec = Column(Text)
    mean_desaturation_pct = Column(Text)
    total_desaturation_time_min = Column(Text)
    desaturation_time_per_hour = Column(Text)
    lim_count = Column(Text)
    limi_per_hour = Column(Text)
    non_plm_count = Column(Text)
    non_plmi_per_hour = Column(Text)
    plm_count = Column(Text)
    plmi_per_hour = Column(Text)


def get_db():
    """데이터베이스 세션 의존성"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """데이터베이스 초기화"""
    Base.metadata.create_all(bind=engine)


def ensure_edf_schema_columns():
    """런타임에 필요한 EDF 컬럼을 보정합니다."""
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE edf_files ADD COLUMN IF NOT EXISTS recording_start_at DATETIME NULL"))
        conn.execute(text("ALTER TABLE edf_files ADD COLUMN IF NOT EXISTS file_hash VARCHAR(128) NULL"))
