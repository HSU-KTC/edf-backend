from fastapi import FastAPI, File, UploadFile, Depends, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
import uuid
import logging
from datetime import datetime

from database import get_db, init_db, EDFFile, User
from schemas import EDFFileResponse, EDFFileListResponse, UploadResponse
from edf_utils import extract_edf_metadata, validate_edf_file
from minio_client import get_minio_client
from config import settings
from routers.auth import router as auth_router
from routers.admin import router as admin_router
from utils.security import get_current_user

# -------------------------------------------------
# 로깅 설정
# -------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# -------------------------------------------------
# FastAPI 앱 초기화
# -------------------------------------------------
app = FastAPI(
    title="EDF File Backend",
    description="EDF 파일을 저장하고 관리하는 백엔드 API",
    version="2.0.0"
)

# -------------------------------------------------
# CORS 설정 (★ 중요: * 사용 금지)
# -------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -------------------------------------------------
# 라우터 등록
# -------------------------------------------------
app.include_router(auth_router)
app.include_router(admin_router)

# -------------------------------------------------
# Startup
# -------------------------------------------------
@app.on_event("startup")
def startup_event():
    settings.init_dev_folders()
    logger.info("개발용 폴더를 초기화했습니다.")

    init_db()
    logger.info("데이터베이스를 초기화했습니다.")

    try:
        get_minio_client()
        logger.info("MinIO 클라이언트를 초기화했습니다.")
    except Exception as e:
        logger.warning(f"MinIO 초기화 실패: {e}")

# -------------------------------------------------
# Root
# -------------------------------------------------
@app.get("/")
def root():
    return {
        "message": "EDF File Backend API",
        "version": "2.0.0",
        "docs": "/docs"
    }

# -------------------------------------------------
# Upload EDF
# -------------------------------------------------
@app.post("/upload", response_model=UploadResponse)
async def upload_edf_file(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not file.filename.endswith(".edf"):
        raise HTTPException(status_code=400, detail="EDF 파일만 업로드 가능합니다.")

    file_content = await file.read()

    if not validate_edf_file(file_content):
        raise HTTPException(status_code=400, detail="유효하지 않은 EDF 파일입니다.")

    metadata = extract_edf_metadata(file_content)

    file_uuid = str(uuid.uuid4())
    unique_filename = f"{file_uuid}_{file.filename}"

    upload_date = datetime.utcnow()
    minio_object_name = (
        f"{current_user.id}/"
        f"{upload_date.year}/{upload_date.month:02d}/{upload_date.day:02d}/"
        f"{unique_filename}"
    )

    try:
        minio_client = get_minio_client()
        minio_client.upload_file(
            object_name=minio_object_name,
            file_data=file_content,
            content_type="application/octet-stream"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    try:
        db_file = EDFFile(
            filename=unique_filename,
            original_filename=file.filename,
            file_size=len(file_content),
            minio_object_name=minio_object_name,
            upload_date=upload_date,
            user_id=current_user.id,
            patient_id=metadata.get("patient_id"),
            recording_date=metadata.get("recording_date"),
            start_time=metadata.get("start_time"),
            duration=metadata.get("duration"),
            num_signals=metadata.get("num_signals"),
            signal_labels=metadata.get("signal_labels"),
        )
        db.add(db_file)
        db.commit()
        db.refresh(db_file)
    except Exception as e:
        minio_client.delete_file(minio_object_name)
        raise HTTPException(status_code=500, detail=str(e))

    return UploadResponse(
        message="파일이 성공적으로 업로드되었습니다.",
        file_id=db_file.id,
        filename=file.filename
    )

# -------------------------------------------------
# List EDF files (본인 것만)
# -------------------------------------------------
@app.get("/files", response_model=EDFFileListResponse)
def get_file_list(
    skip: int = 0,
    limit: int = 100,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    total = db.query(EDFFile).filter(
        EDFFile.user_id == current_user.id
    ).count()

    files = db.query(EDFFile).filter(
        EDFFile.user_id == current_user.id
    ).offset(skip).limit(limit).all()

    return EDFFileListResponse(
        total=total,
        files=[
            EDFFileResponse(
                id=f.id,
                filename=f.filename,
                original_filename=f.original_filename,
                file_size=f.file_size,
                upload_date=f.upload_date,
                patient_id=f.patient_id,
                recording_date=f.recording_date,
                start_time=f.start_time,
                duration=f.duration,
                num_signals=f.num_signals,
                signal_labels=f.signal_labels,
            )
            for f in files
        ],
    )

# -------------------------------------------------
# Download EDF
# -------------------------------------------------
@app.get("/download/{file_id}")
def download_file(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    file = db.query(EDFFile).filter(
        EDFFile.id == file_id,
        EDFFile.user_id == current_user.id
    ).first()

    if not file:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")

    try:
        minio_client = get_minio_client()
        file_content = minio_client.download_file(file.minio_object_name)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return Response(
        content=file_content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{file.original_filename}"'
        }
    )

# -------------------------------------------------
# Delete EDF
# -------------------------------------------------
@app.delete("/files/{file_id}")
def delete_file(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    file = db.query(EDFFile).filter(
        EDFFile.id == file_id,
        EDFFile.user_id == current_user.id
    ).first()

    if not file:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")

    try:
        minio_client = get_minio_client()
        minio_client.delete_file(file.minio_object_name)
        db.delete(file)
        db.commit()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return {"message": "파일이 성공적으로 삭제되었습니다.", "file_id": file_id}