from pydantic import BaseModel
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

    class Config:
        from_attributes = True


class EDFFileListResponse(BaseModel):
    """EDF 파일 목록 응답 스키마"""
    total: int
    files: List[EDFFileResponse]


class UploadResponse(BaseModel):
    """업로드 응답 스키마"""
    message: str
    file_id: int
    filename: str
