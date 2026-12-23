import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

class Settings:
    """애플리케이션 설정"""

    # MariaDB 설정
    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = os.getenv("DB_PORT", "6000")
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "rootpassword")
    DB_NAME = os.getenv("DB_NAME", "ktc")

    # MariaDB 연결 URL
    DATABASE_URL = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

    # MinIO 설정
    MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "localhost:9000")
    MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
    MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin")
    MINIO_BUCKET_NAME = os.getenv("MINIO_BUCKET_NAME", "edf-files")
    MINIO_SECURE = os.getenv("MINIO_SECURE", "False").lower() == "true"

    # 개발용 MinIO 로컬 저장 경로
    DEV_MINIO_DATA_PATH = Path("./dev/minio/data")
    DEV_MINIO_CONFIG_PATH = Path("./dev/minio/config")

    # CORS 설정
    # CORS 설정 (credentials=True 사용 시 ["*"] 불가, 명시적 origins 필요)
    CORS_ORIGINS = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
        "https://eeg-visualizer-nu.vercel.app",
        "https://eeg-visualizer-j35gv4yk0-daejeon-university.vercel.app",
        "https://eeg-visualizer-5pj5lah8z-daejeon-university.vercel.app"
    ]

    # JWT 설정
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "your-super-secret-key-change-in-production")
    JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
    JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))

    @classmethod
    def init_dev_folders(cls):
        """개발용 폴더 생성"""
        cls.DEV_MINIO_DATA_PATH.mkdir(parents=True, exist_ok=True)
        cls.DEV_MINIO_CONFIG_PATH.mkdir(parents=True, exist_ok=True)

settings = Settings()