from sqlalchemy import create_engine, Column, Integer, String, DateTime, Boolean, ForeignKey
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
    recording_date = Column(String(50))
    start_time = Column(String(50))
    duration = Column(String(100))
    num_signals = Column(Integer)
    signal_labels = Column(LONGTEXT)  # JSON 형식으로 저장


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
