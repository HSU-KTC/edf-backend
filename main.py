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

# 로깅 설정
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# FastAPI 앱 초기화
app = FastAPI(
    title="EDF File Backend",
    description="EDF 파일을 저장하고 관리하는 백엔드 API",
    version="2.0.0"
)

# CORS 설정 (필요시 origins 수정)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 프로덕션에서는 구체적인 도메인으로 제한
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 라우터 등록
app.include_router(auth_router)
app.include_router(admin_router)


@app.on_event("startup")
def startup_event():
    """앱 시작 시 데이터베이스 및 MinIO 초기화"""
    # 개발용 폴더 생성
    settings.init_dev_folders()
    logger.info("개발용 폴더를 초기화했습니다.")

    # 데이터베이스 초기화
    init_db()
    logger.info("데이터베이스를 초기화했습니다.")

    # MinIO 클라이언트 초기화 (버킷 생성)
    try:
        get_minio_client()
        logger.info("MinIO 클라이언트를 초기화했습니다.")
    except Exception as e:
        logger.warning(f"MinIO 초기화 실패: {e}. MinIO 서버가 실행 중인지 확인하세요.")


@app.get("/")
def root():
    """루트 엔드포인트"""
    return {
        "message": "EDF File Backend API",
        "version": "2.0.0",
        "docs": "/docs"
    }


@app.post("/upload", response_model=UploadResponse)
async def upload_edf_file(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    EDF 파일을 업로드합니다. (MinIO에 저장, MariaDB에 메타데이터 저장)
    인증 필요: JWT 토큰 필수

    - **file**: 업로드할 EDF 파일
    """
    # 파일 확장자 검증
    if not file.filename.endswith('.edf'):
        raise HTTPException(status_code=400, detail="EDF 파일만 업로드 가능합니다.")

    # 파일 읽기
    file_content = await file.read()

    # EDF 파일 유효성 검증
    if not validate_edf_file(file_content):
        raise HTTPException(status_code=400, detail="유효하지 않은 EDF 파일입니다.")

    # 메타데이터 추출
    metadata = extract_edf_metadata(file_content)

    # 고유한 파일명 생성
    file_uuid = str(uuid.uuid4())
    unique_filename = f"{file_uuid}_{file.filename}"

    # MinIO에 업로드할 객체 이름 (사용자별 + 날짜별 폴더 구조)
    upload_date = datetime.utcnow()
    minio_object_name = f"{current_user.id}/{upload_date.year}/{upload_date.month:02d}/{upload_date.day:02d}/{unique_filename}"

    # MinIO에 파일 업로드
    try:
        minio_client = get_minio_client()
        minio_client.upload_file(
            object_name=minio_object_name,
            file_data=file_content,
            content_type="application/octet-stream"
        )
        logger.info(f"MinIO에 파일 업로드 완료: {minio_object_name}")
    except Exception as e:
        logger.error(f"MinIO 업로드 실패: {e}")
        raise HTTPException(status_code=500, detail=f"파일 저장 중 오류가 발생했습니다: {str(e)}")

    # MariaDB에 메타데이터 저장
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
            signal_labels=metadata.get("signal_labels")
        )

        db.add(db_file)
        db.commit()
        db.refresh(db_file)
        logger.info(f"MariaDB에 메타데이터 저장 완료: ID={db_file.id}, User={current_user.id}")

    except Exception as e:
        # DB 저장 실패 시 MinIO에서 파일 삭제
        logger.error(f"데이터베이스 저장 실패: {e}")
        try:
            minio_client.delete_file(minio_object_name)
            logger.info(f"롤백: MinIO에서 파일 삭제 완료")
        except Exception as delete_error:
            logger.error(f"롤백 실패: {delete_error}")
        raise HTTPException(status_code=500, detail=f"데이터베이스 저장 중 오류가 발생했습니다: {str(e)}")

    return UploadResponse(
        message="파일이 성공적으로 업로드되었습니다.",
        file_id=db_file.id,
        filename=file.filename
    )


@app.get("/files", response_model=EDFFileListResponse)
def get_file_list(
    skip: int = 0,
    limit: int = 100,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    저장된 EDF 파일 목록을 조회합니다. (본인 파일만)
    인증 필요: JWT 토큰 필수

    - **skip**: 건너뛸 항목 수
    - **limit**: 반환할 최대 항목 수
    """
    # 현재 사용자의 파일만 조회
    total = db.query(EDFFile).filter(EDFFile.user_id == current_user.id).count()

    files = db.query(
        EDFFile.id,
        EDFFile.filename,
        EDFFile.original_filename,
        EDFFile.file_size,
        EDFFile.upload_date,
        EDFFile.patient_id,
        EDFFile.recording_date,
        EDFFile.start_time,
        EDFFile.duration,
        EDFFile.num_signals,
        EDFFile.signal_labels
    ).filter(EDFFile.user_id == current_user.id).offset(skip).limit(limit).all()

    files_list = [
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
            signal_labels=f.signal_labels
        )
        for f in files
    ]

    return EDFFileListResponse(total=total, files=files_list)


@app.get("/files/{file_id}", response_model=EDFFileResponse)
def get_file_metadata(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    특정 EDF 파일의 메타데이터를 조회합니다. (본인 파일만)
    인증 필요: JWT 토큰 필수

    - **file_id**: 조회할 파일의 ID
    """
    file = db.query(EDFFile).filter(
        EDFFile.id == file_id,
        EDFFile.user_id == current_user.id
    ).first()

    if not file:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")

    return EDFFileResponse(
        id=file.id,
        filename=file.filename,
        original_filename=file.original_filename,
        file_size=file.file_size,
        upload_date=file.upload_date,
        patient_id=file.patient_id,
        recording_date=file.recording_date,
        start_time=file.start_time,
        duration=file.duration,
        num_signals=file.num_signals,
        signal_labels=file.signal_labels
    )


@app.get("/download/{file_id}")
def download_file(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    EDF 파일을 다운로드합니다. (본인 파일만)
    인증 필요: JWT 토큰 필수

    - **file_id**: 다운로드할 파일의 ID
    """
    file = db.query(EDFFile).filter(
        EDFFile.id == file_id,
        EDFFile.user_id == current_user.id
    ).first()

    if not file:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")

    # MinIO에서 파일 다운로드
    try:
        minio_client = get_minio_client()
        file_content = minio_client.download_file(file.minio_object_name)
        logger.info(f"MinIO에서 파일 다운로드 완료: {file.minio_object_name}")
    except Exception as e:
        logger.error(f"MinIO 다운로드 실패: {e}")
        raise HTTPException(status_code=500, detail=f"파일 다운로드 중 오류가 발생했습니다: {str(e)}")

    return Response(
        content=file_content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename={file.original_filename}"
        }
    )


@app.delete("/files/{file_id}")
def delete_file(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    EDF 파일을 삭제합니다. (본인 파일만)
    인증 필요: JWT 토큰 필수

    - **file_id**: 삭제할 파일의 ID
    """
    file = db.query(EDFFile).filter(
        EDFFile.id == file_id,
        EDFFile.user_id == current_user.id
    ).first()

    if not file:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")

    # MinIO에서 파일 삭제
    try:
        minio_client = get_minio_client()
        minio_client.delete_file(file.minio_object_name)
        logger.info(f"MinIO에서 파일 삭제 완료: {file.minio_object_name}")
    except Exception as e:
        logger.error(f"MinIO 삭제 실패: {e}")
        raise HTTPException(status_code=500, detail=f"파일 삭제 중 오류가 발생했습니다: {str(e)}")

    # MariaDB에서 메타데이터 삭제
    try:
        db.delete(file)
        db.commit()
        logger.info(f"MariaDB에서 메타데이터 삭제 완료: ID={file_id}")
    except Exception as e:
        logger.error(f"데이터베이스 삭제 실패: {e}")
        raise HTTPException(status_code=500, detail=f"데이터베이스 삭제 중 오류가 발생했습니다: {str(e)}")

    return {"message": "파일이 성공적으로 삭제되었습니다.", "file_id": file_id}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
