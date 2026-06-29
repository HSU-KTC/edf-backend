from fastapi import FastAPI, File, UploadFile, Depends, HTTPException, Response, Form
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
import uuid
import logging
import hashlib
from datetime import datetime, timedelta
import io

from database import get_db, init_db, ensure_edf_schema_columns, EDFFile, User, Annotation
from schemas import (
    EDFFileResponse,
    EDFFileListResponse,
    EDFMetadataResponse,
    UploadResponse,
    EDFUploadResponse,
    AnnotationUploadResponse,
    AnnotationResponse,
    AnnotationListResponse,
    AnnotationListItemResponse,
)
from edf_utils import extract_edf_metadata, extract_edf_parsed_metadata_from_path, validate_edf_file
from xml_utils import extract_xml_metadata, metadata_to_json
from minio_client import get_minio_client
from config import settings

def _compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _find_existing_edf(db: Session, user_id: int, file_hash: str):
    return db.query(EDFFile).filter(
        EDFFile.user_id == user_id,
        EDFFile.file_hash == file_hash
    ).first()


def _find_existing_annotation(db: Session, user_id: int, original_filename: str, edf_file_id: int | None = None):
    query = db.query(Annotation).filter(
        Annotation.user_id == user_id,
        Annotation.original_filename == original_filename
    )
    if edf_file_id is not None:
        query = query.filter(Annotation.edf_file_id == edf_file_id)
    return query.order_by(Annotation.upload_date.desc(), Annotation.id.desc()).first()


def _populate_annotation_times_from_edf(annotation_fields: dict, edf: EDFFile) -> None:
    if not edf:
        return

    if not annotation_fields.get("begin_time") and edf.start_time:
        annotation_fields["begin_time"] = edf.start_time

    if not annotation_fields.get("end_time") and edf.start_time and edf.duration:
        duration_seconds = None
        try:
            duration_seconds = int(float(edf.duration.split()[0]))
        except Exception:
            duration_seconds = None
        if duration_seconds is not None:
            normalized_start_time = edf.start_time.replace('.', ':')
            try:
                start_dt = datetime.strptime(normalized_start_time, "%H:%M:%S")
            except ValueError:
                start_dt = None
            if start_dt is not None:
                annotation_fields["end_time"] = (start_dt + timedelta(seconds=duration_seconds)).strftime("%H:%M:%S")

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
    allow_origins=settings.CORS_ORIGINS,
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
    ensure_edf_schema_columns()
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


@app.post("/upload-edf", response_model=EDFUploadResponse)
async def upload_only_edf_file(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    EDF 파일만 업로드합니다.
    (MinIO에 저장, MariaDB에 메타데이터 저장)

    - **file**: 업로드할 EDF 파일
    """
    if not file.filename or not file.filename.lower().endswith('.edf'):
        raise HTTPException(status_code=400, detail="EDF 파일만 업로드 가능합니다.")

    file_content = await file.read()
    file_hash = _compute_sha256(file_content)

    validation_result = validate_edf_file(file_content)
    if not validation_result["valid"]:
        raise HTTPException(
            status_code=400,
            detail=f"유효하지 않은 EDF 파일입니다: {validation_result['message']} ({validation_result['error_type']}"
        )

    metadata = extract_edf_metadata(file_content)
    if metadata.get("parse_warning"):
        logger.warning("EDF 메타데이터 파싱 경고 (업로드 계속): %s", metadata["parse_warning"])

    existing_edf = _find_existing_edf(db, current_user.id, file_hash)
    upload_date = datetime.utcnow()

    if existing_edf:
        minio_object_name = existing_edf.minio_object_name
        db_file = existing_edf
    else:
        upload_uuid = str(uuid.uuid4())
        unique_filename = f"{upload_uuid}_{file.filename}"
        base_folder = f"{current_user.id}/{upload_date.year}/{upload_date.month:02d}/{upload_date.day:02d}/{upload_uuid}"
        minio_object_name = f"{base_folder}/{unique_filename}"

    try:
        minio_client = get_minio_client()
        minio_client.upload_file(
            object_name=minio_object_name,
            file_data=file_content,
            content_type="application/octet-stream"
        )
        logger.info(f"MinIO에 EDF 업로드 완료: {minio_object_name}")
    except Exception as e:
        logger.error(f"MinIO 업로드 실패: {e}")
        raise HTTPException(status_code=500, detail=f"파일 저장 중 오류가 발생했습니다: {str(e)}")

    try:
        if existing_edf:
            existing_edf.file_size = len(file_content)
            existing_edf.upload_date = upload_date
            existing_edf.patient_id = metadata.get("patient_id")
            existing_edf.recording_date = metadata.get("recording_date")
            existing_edf.recording_start_at = metadata.get("recording_start_at")
            existing_edf.start_time = metadata.get("start_time")
            existing_edf.duration = metadata.get("duration")
            existing_edf.num_signals = metadata.get("num_signals")
            existing_edf.signal_labels = metadata.get("signal_labels")
            existing_edf.file_hash = file_hash
            db.add(existing_edf)
            db.commit()
            db.refresh(existing_edf)
            db_file = existing_edf
            logger.info(f"MariaDB에서 기존 EDF 파일 덮어쓰기 완료: ID={db_file.id}, User={current_user.id}")
        else:
            db_file = EDFFile(
                filename=unique_filename,
                original_filename=file.filename,
                file_size=len(file_content),
                minio_object_name=minio_object_name,
                upload_date=upload_date,
                user_id=current_user.id,
                patient_id=metadata.get("patient_id"),
                recording_date=metadata.get("recording_date"),
                recording_start_at=metadata.get("recording_start_at"),
                start_time=metadata.get("start_time"),
                duration=metadata.get("duration"),
                num_signals=metadata.get("num_signals"),
                signal_labels=metadata.get("signal_labels"),
                file_hash=file_hash
            )

            db.add(db_file)
            db.commit()
            db.refresh(db_file)
            logger.info(f"MariaDB에 EDF 메타데이터 저장 완료: ID={db_file.id}, User={current_user.id}")

    except Exception as e:
        logger.error(f"데이터베이스 저장 실패: {e}")
        try:
            if not existing_edf:
                minio_client.delete_file(minio_object_name)
            logger.info("롤백: MinIO에서 EDF 파일 삭제 완료")
        except Exception as delete_error:
            logger.error(f"롤백 실패: {delete_error}")
        raise HTTPException(status_code=500, detail=f"데이터베이스 저장 중 오류가 발생했습니다: {str(e)}")

    return EDFUploadResponse(
        message="EDF 파일이 성공적으로 업로드되었습니다.",
        file_id=db_file.id,
        filename=file.filename
    )


@app.post("/upload", response_model=UploadResponse)
async def upload_edf_file(
    edf_file: UploadFile = File(...),
    annotation_file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    EDF 파일과 XML 어노테이션 파일을 함께 업로드합니다.
    (동일한 MinIO 폴더에 저장, MariaDB에 메타데이터 저장)
    인증 필요: JWT 토큰 필수

    - **edf_file**: 업로드할 EDF 파일
    - **annotation_file**: 업로드할 XML 어노테이션 파일
    """
    # 파일 확장자 검증
    if not edf_file.filename or not edf_file.filename.lower().endswith('.edf'):
        raise HTTPException(status_code=400, detail="EDF 파일만 업로드 가능합니다.")
    if not annotation_file.filename or not annotation_file.filename.lower().endswith('.xml'):
        raise HTTPException(status_code=400, detail="XML 어노테이션 파일(.xml)만 업로드 가능합니다.")

    # 파일 읽기
    edf_content = await edf_file.read()
    annotation_content = await annotation_file.read()

    # EDF 파일 유효성 검증
    validation_result = validate_edf_file(edf_content)
    if not validation_result["valid"]:
        raise HTTPException(
            status_code=400,
            detail=f"유효하지 않은 EDF 파일입니다: {validation_result['message']} ({validation_result['error_type']}"
        )

    # XML 유효성 검증 및 메타데이터 추출
    try:
        parsed_annotation_data = extract_xml_metadata(annotation_content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    annotation_fields = {
        key: value
        for key, value in parsed_annotation_data.get("annotation_fields", {}).items()
        if value is not None and key not in ("begin_time", "end_time")
    }

    edf_hash = _compute_sha256(edf_content)
    metadata = extract_edf_metadata(edf_content)
    edf_start_time = metadata.get("start_time")
    edf_duration = metadata.get("duration")
    if edf_start_time and isinstance(edf_duration, str):
        duration_seconds = None
        try:
            duration_seconds = int(float(edf_duration.split()[0]))
        except Exception:
            duration_seconds = None

        if duration_seconds is not None:
            normalized_start_time = edf_start_time.replace('.', ':')
            try:
                start_dt = datetime.strptime(normalized_start_time, "%H:%M:%S")
            except ValueError:
                start_dt = None

            if start_dt is not None:
                end_dt = start_dt + timedelta(seconds=duration_seconds)
                annotation_fields["begin_time"] = edf_start_time
                annotation_fields["end_time"] = end_dt.strftime("%H:%M:%S")

    if metadata.get("parse_warning"):
        logger.warning("EDF 메타데이터 파싱 경고 (업로드 계속): %s", metadata["parse_warning"])

    existing_edf = _find_existing_edf(db, current_user.id, edf_hash)
    upload_date = datetime.utcnow()

    existing_annotation = None
    if existing_edf:
        edf_object_name = existing_edf.minio_object_name
        base_folder = edf_object_name.rsplit('/', 1)[0]
        existing_annotation = _find_existing_annotation(
            db,
            current_user.id,
            annotation_file.filename,
            existing_edf.id
        )
        if existing_annotation:
            annotation_object_name = existing_annotation.minio_object_name
        else:
            unique_annotation_filename = f"{uuid.uuid4()}_{annotation_file.filename}"
            annotation_object_name = f"{base_folder}/{unique_annotation_filename}"
    else:
        upload_uuid = str(uuid.uuid4())
        unique_edf_filename = f"{upload_uuid}_{edf_file.filename}"
        unique_annotation_filename = f"{upload_uuid}_{annotation_file.filename}"

        base_folder = f"{current_user.id}/{upload_date.year}/{upload_date.month:02d}/{upload_date.day:02d}/{upload_uuid}"
        edf_object_name = f"{base_folder}/{unique_edf_filename}"
        annotation_object_name = f"{base_folder}/{unique_annotation_filename}"

    # MinIO에 파일 업로드
    try:
        minio_client = get_minio_client()
        minio_client.upload_file(
            object_name=edf_object_name,
            file_data=edf_content,
            content_type="application/octet-stream"
        )
        minio_client.upload_file(
            object_name=annotation_object_name,
            file_data=annotation_content,
            content_type="application/xml"
        )
        logger.info(f"MinIO에 EDF/XML 업로드 완료: {base_folder}")
    except Exception as e:
        logger.error(f"MinIO 업로드 실패: {e}")
        raise HTTPException(status_code=500, detail=f"파일 저장 중 오류가 발생했습니다: {str(e)}")

    # MariaDB에 메타데이터 저장
    try:
        if existing_edf:
            existing_edf.file_size = len(edf_content)
            existing_edf.upload_date = upload_date
            existing_edf.patient_id = metadata.get("patient_id")
            existing_edf.recording_date = metadata.get("recording_date")
            existing_edf.recording_start_at = metadata.get("recording_start_at")
            existing_edf.start_time = metadata.get("start_time")
            existing_edf.duration = metadata.get("duration")
            existing_edf.num_signals = metadata.get("num_signals")
            existing_edf.signal_labels = metadata.get("signal_labels")
            existing_edf.file_hash = edf_hash
            db.add(existing_edf)
            db.flush()
            db_file = existing_edf
            logger.info(f"MariaDB에서 기존 EDF 파일 덮어쓰기 완료: ID={db_file.id}, User={current_user.id}")
        else:
            db_file = EDFFile(
                filename=unique_edf_filename,
                original_filename=edf_file.filename,
                file_size=len(edf_content),
                minio_object_name=edf_object_name,
                upload_date=upload_date,
                user_id=current_user.id,
                patient_id=metadata.get("patient_id"),
                recording_date=metadata.get("recording_date"),
                recording_start_at=metadata.get("recording_start_at"),
                start_time=metadata.get("start_time"),
                duration=metadata.get("duration"),
                num_signals=metadata.get("num_signals"),
                signal_labels=metadata.get("signal_labels"),
                file_hash=edf_hash
            )
            db.add(db_file)
            db.flush()

        if existing_annotation:
            # 기존 begin_time, end_time 보존
            prev_begin = existing_annotation.begin_time
            prev_end = existing_annotation.end_time
            
            existing_annotation.file_size = len(annotation_content)
            existing_annotation.upload_date = upload_date
            existing_annotation.content = annotation_content.decode("utf-8", errors="replace")
            existing_annotation.parsed_data = metadata_to_json(parsed_annotation_data)
            existing_annotation.edf_file_id = db_file.id
            for key, value in annotation_fields.items():
                if value is not None and hasattr(existing_annotation, key):
                    setattr(existing_annotation, key, value)
            
            # begin_time, end_time은 절대 덮어쓰기 금지
            existing_annotation.begin_time = prev_begin
            existing_annotation.end_time = prev_end
            
            db.add(existing_annotation)
            db_annotation = existing_annotation
        else:
            db_annotation = Annotation(
                filename=unique_annotation_filename,
                original_filename=annotation_file.filename,
                file_size=len(annotation_content),
                minio_object_name=annotation_object_name,
                upload_date=upload_date,
                user_id=current_user.id,
                edf_file_id=db_file.id,
                content=annotation_content.decode("utf-8", errors="replace"),
                parsed_data=metadata_to_json(parsed_annotation_data),
                **annotation_fields
            )
            db.add(db_annotation)

        db.commit()
        db.refresh(db_file)
        db.refresh(db_annotation)
        logger.info(f"MariaDB에 메타데이터 저장 완료: ID={db_file.id}, User={current_user.id}")

    except Exception as e:
        # DB 저장 실패 시 MinIO에서 파일 삭제
        logger.error(f"데이터베이스 저장 실패: {e}")
        try:
            if not existing_edf:
                minio_client.delete_file(edf_object_name)
            minio_client.delete_file(annotation_object_name)
            logger.info("롤백: MinIO에서 EDF/XML 파일 삭제 완료")
        except Exception as delete_error:
            logger.error(f"롤백 실패: {delete_error}")
        raise HTTPException(status_code=500, detail=f"데이터베이스 저장 중 오류가 발생했습니다: {str(e)}")

    return UploadResponse(
        message="EDF/XML 파일이 성공적으로 업로드되었습니다.",
        file_id=db_file.id,
        filename=edf_file.filename,
        annotation_id=db_annotation.id,
        annotation_filename=annotation_file.filename
    )



@app.post("/upload-annotation", response_model=AnnotationUploadResponse)
async def upload_annotation_file(
    file: UploadFile = File(...),
    edf_file_id: int = Form(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    XML 어노테이션 파일을 업로드합니다. (MinIO에 저장, MariaDB에 메타데이터 저장)

    - **file**: 업로드할 XML 어노테이션 파일
    - **edf_file_id**: (선택) 이 어노테이션을 연결할 `edf_files`의 ID
    """
    # 파일 확장자 검증
    if not file.filename or not file.filename.lower().endswith('.xml'):
        raise HTTPException(status_code=400, detail="XML 어노테이션 파일(.xml)만 업로드 가능합니다.")

    # 파일 읽기
    file_content = await file.read()

    # XML 파싱 검증 및 메타데이터 추출
    try:
        parsed_annotation_data = extract_xml_metadata(file_content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    annotation_fields = {
        key: value
        for key, value in parsed_annotation_data.get("annotation_fields", {}).items()
        if value is not None and key not in ("begin_time", "end_time")
    }

    linked_edf = None

    # 연결할 EDF 소유권 검증
    if edf_file_id is not None:
        linked_edf = db.query(EDFFile).filter(
            EDFFile.id == edf_file_id,
            EDFFile.user_id == current_user.id
        ).first()
        if not linked_edf:
            raise HTTPException(status_code=404, detail="연결할 EDF 파일을 찾을 수 없습니다.")
    else:
        # 파일명이 *.edf.xml 형태면 동일 사용자의 EDF를 자동으로 연결합니다.
        if file.filename and file.filename.lower().endswith('.edf.xml'):
            inferred_edf_filename = file.filename[:-4]
            linked_edf = db.query(EDFFile).filter(
                EDFFile.user_id == current_user.id,
                EDFFile.original_filename == inferred_edf_filename
            ).order_by(EDFFile.upload_date.desc(), EDFFile.id.desc()).first()
            if linked_edf:
                edf_file_id = linked_edf.id

    # 고유한 파일명 생성
    file_uuid = str(uuid.uuid4())
    unique_filename = f"{file_uuid}_{file.filename}"

    # 기존 어노테이션 파일이 있는지 확인하여 덮어쓰기 처리
    existing_annotation = _find_existing_annotation(
        db,
        current_user.id,
        file.filename,
        edf_file_id
    )

    # EDF가 연결되어 있고 annotation이 새로 생성될 경우 EDF의 begin/end 값을 보존
    if linked_edf and not existing_annotation:
        _populate_annotation_times_from_edf(annotation_fields, linked_edf)

    # MinIO에 업로드할 객체 이름
    upload_date = datetime.utcnow()
    if existing_annotation:
        minio_object_name = existing_annotation.minio_object_name
    elif linked_edf is not None:
        edf_folder = linked_edf.minio_object_name.rsplit('/', 1)[0]
        minio_object_name = f"{edf_folder}/{unique_filename}"
    else:
        minio_object_name = f"{current_user.id}/{upload_date.year}/{upload_date.month:02d}/{upload_date.day:02d}/{unique_filename}"

    # MinIO에 파일 업로드
    try:
        minio_client = get_minio_client()
        minio_client.upload_file(
            object_name=minio_object_name,
            file_data=file_content,
            content_type="application/xml"
        )
        logger.info(f"MinIO에 어노테이션 업로드 완료: {minio_object_name}")
    except Exception as e:
        logger.error(f"MinIO 업로드 실패: {e}")
        raise HTTPException(status_code=500, detail=f"파일 저장 중 오류가 발생했습니다: {str(e)}")

    # MariaDB에 메타데이터 저장
    try:
        if existing_annotation:
            # 기존 begin_time, end_time 보존
            prev_begin = existing_annotation.begin_time
            prev_end = existing_annotation.end_time
            
            existing_annotation.file_size = len(file_content)
            existing_annotation.upload_date = upload_date
            existing_annotation.content = file_content.decode("utf-8", errors="replace")
            existing_annotation.parsed_data = metadata_to_json(parsed_annotation_data)
            existing_annotation.edf_file_id = edf_file_id
            for key, value in annotation_fields.items():
                if value is not None and hasattr(existing_annotation, key):
                    setattr(existing_annotation, key, value)
            
            # begin_time, end_time은 절대 덮어쓰기 금지
            existing_annotation.begin_time = prev_begin
            existing_annotation.end_time = prev_end
            
            db.add(existing_annotation)
            db_annotation = existing_annotation
        else:
            db_annotation = Annotation(
                filename=unique_filename,
                original_filename=file.filename,
                file_size=len(file_content),
                minio_object_name=minio_object_name,
                upload_date=upload_date,
                user_id=current_user.id,
                edf_file_id=edf_file_id,
                content=file_content.decode("utf-8", errors="replace"),
                parsed_data=metadata_to_json(parsed_annotation_data),
                **annotation_fields
            )
            db.add(db_annotation)

        db.commit()
        db.refresh(db_annotation)
        logger.info(f"MariaDB에 어노테이션 메타데이터 저장 완료: ID={db_annotation.id}, User={current_user.id}")

    except Exception as e:
        # DB 저장 실패 시 MinIO에서 파일 삭제
        logger.error(f"데이터베이스 저장 실패: {e}")
        try:
            minio_client.delete_file(minio_object_name)
            logger.info(f"롤백: MinIO에서 어노테이션 파일 삭제 완료")
        except Exception as delete_error:
            logger.error(f"롤백 실패: {delete_error}")
        raise HTTPException(status_code=500, detail=f"데이터베이스 저장 중 오류가 발생했습니다: {str(e)}")

    return AnnotationUploadResponse(
        message="어노테이션 파일이 성공적으로 업로드되었습니다.",
        annotation_id=db_annotation.id,
        filename=file.filename
    )


@app.get("/annotations", response_model=AnnotationListResponse)
def get_annotation_list(
    skip: int = 0,
    limit: int = 100,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    저장된 XML 어노테이션 목록을 조회합니다. (본인 파일만)
    인증 필요: JWT 토큰 필수

    - **skip**: 건너뛸 항목 수
    - **limit**: 반환할 최대 항목 수
    """
    total = db.query(Annotation).filter(Annotation.user_id == current_user.id).count()

    annotations = db.query(Annotation).filter(
        Annotation.user_id == current_user.id
    ).offset(skip).limit(limit).all()

    items = [
        AnnotationListItemResponse(
            annotation_id=a.id,
            filename=a.filename,
            original_filename=a.original_filename,
            edf_file_id=a.edf_file_id,
            upload_date=a.upload_date,
            parsed_data=a.parsed_data,
            surname=a.surname,
            first_name=a.first_name,
            date_of_birth=a.date_of_birth,
            pat_number=a.pat_number,
            nhs_no=a.nhs_no,
            comment=a.comment,
            height=a.height,
            weight=a.weight,
            sex=a.sex,
            bmi=a.bmi,
            begin_time=a.begin_time,
            end_time=a.end_time,
            meas_time_tib=a.meas_time_tib,
            light_off=a.light_off,
            evaluation_period_spt=a.evaluation_period_spt,
            evaluation_time_tst=a.evaluation_time_tst,
            artifact=a.artifact,
            findings_text=a.findings_text,
            findings_ahi=a.findings_ahi,
            findings_min_spo2=a.findings_min_spo2,
            findings_sleep_efficiency=a.findings_sleep_efficiency,
            scorer_name=a.scorer_name,
            ahi_per_hour=a.ahi_per_hour,
            rdi_per_hour=a.rdi_per_hour,
            apnea_index_per_hour=a.apnea_index_per_hour,
            hypopnea_index_per_hour=a.hypopnea_index_per_hour,
            ahi_in_rem_per_hour=a.ahi_in_rem_per_hour,
            odi_per_hour=a.odi_per_hour,
            odi_rem_per_hour=a.odi_rem_per_hour,
            desaturations_count=a.desaturations_count,
            desaturations_rem_count=a.desaturations_rem_count,
            desaturations_lt90_count=a.desaturations_lt90_count,
            lowest_desaturation=a.lowest_desaturation,
            mean_saturation=a.mean_saturation,
            min_saturation=a.min_saturation,
            time_below_90_pct=a.time_below_90_pct,
            snoring_index_si_per_hour=a.snoring_index_si_per_hour,
            snoring_index_rem_per_hour=a.snoring_index_rem_per_hour,
            snoring_index_irregular_per_hour=a.snoring_index_irregular_per_hour,
            total_snoring_time_min=a.total_snoring_time_min,
            min_pulse=a.min_pulse,
            max_pulse=a.max_pulse,
            mean_pulse=a.mean_pulse,
            pulse_variances_count=a.pulse_variances_count,
            pulse_variance_index_per_hour=a.pulse_variance_index_per_hour,
            max_hf=a.max_hf,
            mean_hf=a.mean_hf,
            min_hf=a.min_hf,
            bradycardia_count=a.bradycardia_count,
            tachycardia_count=a.tachycardia_count,
            extrasyst_count=a.extrasyst_count,
            mean_desaturation_duration_sec=a.mean_desaturation_duration_sec,
            longest_desaturation_sec=a.longest_desaturation_sec,
            mean_desaturation_pct=a.mean_desaturation_pct,
            total_desaturation_time_min=a.total_desaturation_time_min,
            desaturation_time_per_hour=a.desaturation_time_per_hour,
            lim_count=a.lim_count,
            limi_per_hour=a.limi_per_hour,
            non_plm_count=a.non_plm_count,
            non_plmi_per_hour=a.non_plmi_per_hour,
            plm_count=a.plm_count,
            plmi_per_hour=a.plmi_per_hour,
            apnea_count=a.apnea_count,
            central_apnea_count=a.central_apnea_count,
            obstructive_apnea_count=a.obstructive_apnea_count,
            mixed_apnea_count=a.mixed_apnea_count,
            hypopnea_count=a.hypopnea_count,
            central_hypopnea_count=a.central_hypopnea_count,
            obstructive_hypopnea_count=a.obstructive_hypopnea_count,
            unclassified_hypopnea_count=a.unclassified_hypopnea_count,
            rera_count=a.rera_count,
            apnea_hypopnea_rem_count=a.apnea_hypopnea_rem_count,
            total_apnea_hypopnea_time_min=a.total_apnea_hypopnea_time_min,
            longest_apnea_sec=a.longest_apnea_sec,
            longest_hypopnea_min=a.longest_hypopnea_min,
            total_csb_time_sec=a.total_csb_time_sec,
            csb_phases_count=a.csb_phases_count,
        )
        for a in annotations
    ]

    return AnnotationListResponse(total=total, annotations=items)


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
        EDFFile.recording_start_at,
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
            recording_start_at=f.recording_start_at,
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
        recording_start_at=file.recording_start_at,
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

    try:
        minio_client = get_minio_client()
        response = minio_client.client.get_object(minio_client.bucket_name, file.minio_object_name)
    except Exception as e:
        logger.error(f"MinIO 스트리밍 오픈 실패: {e}")
        raise HTTPException(status_code=500, detail=f"파일 다운로드 중 오류가 발생했습니다: {str(e)}")

    def stream_chunks():
        try:
            for chunk in response.stream(32 * 1024):
                if chunk:
                    yield chunk
            logger.info(f"MinIO 스트리밍 다운로드 완료: {file.minio_object_name}")
        except Exception as e:
            logger.error(f"MinIO 스트리밍 중 오류: {e}")
            raise
        finally:
            response.close()
            response.release_conn()

    return StreamingResponse(
        stream_chunks(),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename={file.original_filename}"
        }
    )


@app.get("/download-parsed/{file_id}", response_model=EDFMetadataResponse)
def get_parsed_edf_metadata(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    EDF 파일 헤더 메타데이터 및 어노테이션 정보를 반환합니다.
    실제 EDF 바이너리는 반환하지 않습니다.

    - **file_id**: 메타데이터를 조회할 EDF 파일 ID
    """
    file = db.query(EDFFile).filter(
        EDFFile.id == file_id,
        EDFFile.user_id == current_user.id
    ).first()

    if not file:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")

    try:
        minio_client = get_minio_client()
        response = minio_client.client.get_object(minio_client.bucket_name, file.minio_object_name)

        import tempfile
        import os

        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix='.edf') as tmp_file:
                for chunk in response.stream(32 * 1024):
                    if chunk:
                        tmp_file.write(chunk)
                tmp_path = tmp_file.name

            try:
                parsed = extract_edf_parsed_metadata_from_path(tmp_path)
            finally:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
        finally:
            response.close()
            response.release_conn()

        return EDFMetadataResponse(
            filename=file.filename,
            original_filename=file.original_filename,
            file_size=file.file_size,
            patient_id=parsed.get('patient_id'),
            recording_date=parsed.get('recording_date'),
            recording_start_at=parsed.get('recording_start_at'),
            start_time=parsed.get('start_time'),
            duration=parsed.get('duration'),
            duration_seconds=parsed.get('duration_seconds'),
            num_signals=parsed.get('num_signals'),
            signal_labels=parsed.get('signal_labels'),
            sample_rates=parsed.get('sample_rates'),
            annotations=parsed.get('annotations'),
            parse_warning=parsed.get('parse_warning'),
        )

    except Exception as e:
        logger.error(f"MinIO 메타데이터 다운로드 또는 파싱 실패: {e}")
        raise HTTPException(status_code=500, detail=f"메타데이터 조회 중 오류가 발생했습니다: {str(e)}")


@app.get("/download-local/{file_id}")
def download_file_local(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    EDF 파일을 로컬로 다운로드합니다. (스트리밍 방식, 본인 파일만)
    인증 필요: JWT 토큰 필수

    - **file_id**: 다운로드할 파일의 ID
    """
    file = db.query(EDFFile).filter(
        EDFFile.id == file_id,
        EDFFile.user_id == current_user.id
    ).first()

    if not file:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")

    try:
        minio_client = get_minio_client()
        response = minio_client.client.get_object(minio_client.bucket_name, file.minio_object_name)
    except Exception as e:
        logger.error(f"MinIO 스트리밍 오픈 실패: {e}")
        raise HTTPException(status_code=500, detail=f"파일 다운로드 중 오류가 발생했습니다: {str(e)}")

    def stream_chunks():
        try:
            # 32KB 단위 청크 스트리밍
            for chunk in response.stream(32 * 1024):
                if chunk:
                    yield chunk
            logger.info(f"MinIO 스트리밍 다운로드 완료 (로컬): {file.minio_object_name}")
        except Exception as e:
            logger.error(f"MinIO 스트리밍 중 오류: {e}")
            raise
        finally:
            response.close()
            response.release_conn()

    return StreamingResponse(
        stream_chunks(),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename={file.original_filename}"
        }
    )


@app.get("/download-annotation/{annotation_id}")
def download_annotation_file(
    annotation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    XML 어노테이션 파일을 다운로드합니다. (본인 파일만)
    인증 필요: JWT 토큰 필수

    - **annotation_id**: 다운로드할 어노테이션 ID
    """
    annotation = db.query(Annotation).filter(
        Annotation.id == annotation_id,
        Annotation.user_id == current_user.id
    ).first()

    if not annotation:
        raise HTTPException(status_code=404, detail="어노테이션 파일을 찾을 수 없습니다.")

    try:
        minio_client = get_minio_client()
        file_content = minio_client.download_file(annotation.minio_object_name)
        logger.info(f"MinIO에서 어노테이션 다운로드 완료: {annotation.minio_object_name}")
    except Exception as e:
        logger.error(f"MinIO 다운로드 실패: {e}")
        raise HTTPException(status_code=500, detail=f"파일 다운로드 중 오류가 발생했습니다: {str(e)}")

    return Response(
        content=file_content,
        media_type="application/xml",
        headers={
            "Content-Disposition": f"attachment; filename={annotation.original_filename}"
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