from pydantic import BaseModel, ConfigDict
from datetime import datetime
from typing import Optional, List


class EDFFileResponse(BaseModel):
    """EDF 파일 응답 스키마"""
    id: int
    filename: str
    original_filename: str
    file_size: int
    upload_date: datetime
    patient_id: Optional[str] = None
    recording_date: Optional[str] = None
    start_time: Optional[str] = None
    duration: Optional[str] = None
    num_signals: Optional[int] = None
    signal_labels: Optional[str] = None

    # Pydantic v2: allow parsing from ORM/attributes
    model_config = ConfigDict(from_attributes=True)


class EDFFileListResponse(BaseModel):
    """EDF 파일 목록 응답 스키마"""
    total: int
    files: List[EDFFileResponse]


class UploadResponse(BaseModel):
    """업로드 응답 스키마"""
    message: str
    file_id: int
    filename: str
    annotation_id: int
    annotation_filename: str


class AnnotationUploadResponse(BaseModel):
    """어노테이션 업로드 응답 스키마"""
    message: str
    annotation_id: int
    filename: str


class AnnotationResponse(BaseModel):
    id: int
    filename: str
    original_filename: str
    file_size: int
    upload_date: datetime
    user_id: int
    edf_file_id: Optional[int] = None
    content: Optional[str] = None
    parsed_data: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class AnnotationListItemResponse(BaseModel):
    annotation_id: int
    filename: str
    original_filename: str
    edf_file_id: Optional[int] = None
    upload_date: datetime


class AnnotationListResponse(BaseModel):
    total: int
    annotations: List[AnnotationListItemResponse]
