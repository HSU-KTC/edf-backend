from pydantic import BaseModel, ConfigDict
from datetime import date, datetime
from typing import Optional, List


class EDFFileResponse(BaseModel):
    """EDF 파일 응답 스키마"""
    id: int
    filename: str
    original_filename: str
    file_size: int
    upload_date: datetime
    patient_id: Optional[str] = None
    recording_date: Optional[date] = None
    recording_start_at: Optional[datetime] = None
    start_time: Optional[str] = None
    duration: Optional[str] = None
    num_signals: Optional[int] = None
    signal_labels: Optional[str] = None

    # Pydantic v2: allow parsing from ORM/attributes
    model_config = ConfigDict(from_attributes=True)


class EDFAnnotationItemResponse(BaseModel):
    onset: float
    duration: float
    annotation: str

    model_config = ConfigDict(from_attributes=True)


class EDFMetadataResponse(BaseModel):
    filename: str
    original_filename: str
    file_size: int
    patient_id: Optional[str] = None
    recording_date: Optional[date] = None
    recording_start_at: Optional[datetime] = None
    start_time: Optional[str] = None
    duration: Optional[str] = None
    duration_seconds: Optional[float] = None
    num_signals: Optional[int] = None
    signal_labels: Optional[List[str]] = None
    sample_rates: Optional[List[float]] = None
    annotations: Optional[List[EDFAnnotationItemResponse]] = []
    parse_warning: Optional[str] = None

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


class EDFUploadResponse(BaseModel):
    """EDF 단독 업로드 응답 스키마"""
    message: str
    file_id: int
    filename: str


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
    surname: Optional[str] = None
    first_name: Optional[str] = None
    date_of_birth: Optional[str] = None
    pat_number: Optional[str] = None
    nhs_no: Optional[str] = None
    comment: Optional[str] = None
    height: Optional[str] = None
    weight: Optional[str] = None
    sex: Optional[str] = None
    bmi: Optional[str] = None
    begin_time: Optional[str] = None
    end_time: Optional[str] = None
    meas_time_tib: Optional[str] = None
    light_off: Optional[str] = None
    evaluation_period_spt: Optional[str] = None
    evaluation_time_tst: Optional[str] = None
    artifact: Optional[str] = None
    findings_text: Optional[str] = None
    findings_ahi: Optional[str] = None
    findings_min_spo2: Optional[str] = None
    findings_sleep_efficiency: Optional[str] = None
    scorer_name: Optional[str] = None
    ahi_per_hour: Optional[str] = None
    rdi_per_hour: Optional[str] = None
    apnea_index_per_hour: Optional[str] = None
    hypopnea_index_per_hour: Optional[str] = None
    ahi_in_rem_per_hour: Optional[str] = None
    odi_per_hour: Optional[str] = None
    odi_rem_per_hour: Optional[str] = None
    desaturations_count: Optional[str] = None
    desaturations_rem_count: Optional[str] = None
    desaturations_lt90_count: Optional[str] = None
    lowest_desaturation: Optional[str] = None
    mean_saturation: Optional[str] = None
    min_saturation: Optional[str] = None
    time_below_90_pct: Optional[str] = None
    apnea_count: Optional[str] = None
    central_apnea_count: Optional[str] = None
    obstructive_apnea_count: Optional[str] = None
    mixed_apnea_count: Optional[str] = None
    hypopnea_count: Optional[str] = None
    central_hypopnea_count: Optional[str] = None
    obstructive_hypopnea_count: Optional[str] = None
    unclassified_hypopnea_count: Optional[str] = None
    rera_count: Optional[str] = None
    apnea_hypopnea_rem_count: Optional[str] = None
    total_apnea_hypopnea_time_min: Optional[str] = None
    longest_apnea_sec: Optional[str] = None
    longest_hypopnea_min: Optional[str] = None
    total_csb_time_sec: Optional[str] = None
    csb_phases_count: Optional[str] = None
    snoring_index_si_per_hour: Optional[str] = None
    snoring_index_rem_per_hour: Optional[str] = None
    snoring_index_irregular_per_hour: Optional[str] = None
    total_snoring_time_min: Optional[str] = None
    min_pulse: Optional[str] = None
    max_pulse: Optional[str] = None
    mean_pulse: Optional[str] = None
    pulse_variances_count: Optional[str] = None
    pulse_variance_index_per_hour: Optional[str] = None
    max_hf: Optional[str] = None
    mean_hf: Optional[str] = None
    min_hf: Optional[str] = None
    bradycardia_count: Optional[str] = None
    tachycardia_count: Optional[str] = None
    extrasyst_count: Optional[str] = None
    mean_desaturation_duration_sec: Optional[str] = None
    longest_desaturation_sec: Optional[str] = None
    mean_desaturation_pct: Optional[str] = None
    total_desaturation_time_min: Optional[str] = None
    desaturation_time_per_hour: Optional[str] = None
    lim_count: Optional[str] = None
    limi_per_hour: Optional[str] = None
    non_plm_count: Optional[str] = None
    non_plmi_per_hour: Optional[str] = None
    plm_count: Optional[str] = None
    plmi_per_hour: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class AnnotationListItemResponse(BaseModel):
    annotation_id: int
    filename: str
    original_filename: str
    edf_file_id: Optional[int] = None
    upload_date: datetime
    parsed_data: Optional[str] = None
    surname: Optional[str] = None
    first_name: Optional[str] = None
    date_of_birth: Optional[str] = None
    pat_number: Optional[str] = None
    nhs_no: Optional[str] = None
    comment: Optional[str] = None
    height: Optional[str] = None
    weight: Optional[str] = None
    sex: Optional[str] = None
    bmi: Optional[str] = None
    begin_time: Optional[str] = None
    end_time: Optional[str] = None
    meas_time_tib: Optional[str] = None
    light_off: Optional[str] = None
    evaluation_period_spt: Optional[str] = None
    evaluation_time_tst: Optional[str] = None
    artifact: Optional[str] = None
    findings_text: Optional[str] = None
    findings_ahi: Optional[str] = None
    findings_min_spo2: Optional[str] = None
    findings_sleep_efficiency: Optional[str] = None
    scorer_name: Optional[str] = None
    ahi_per_hour: Optional[str] = None
    rdi_per_hour: Optional[str] = None
    apnea_index_per_hour: Optional[str] = None
    hypopnea_index_per_hour: Optional[str] = None
    ahi_in_rem_per_hour: Optional[str] = None
    odi_per_hour: Optional[str] = None
    odi_rem_per_hour: Optional[str] = None
    desaturations_count: Optional[str] = None
    desaturations_rem_count: Optional[str] = None
    desaturations_lt90_count: Optional[str] = None
    lowest_desaturation: Optional[str] = None
    mean_saturation: Optional[str] = None
    min_saturation: Optional[str] = None
    time_below_90_pct: Optional[str] = None
    apnea_count: Optional[str] = None
    central_apnea_count: Optional[str] = None
    obstructive_apnea_count: Optional[str] = None
    mixed_apnea_count: Optional[str] = None
    hypopnea_count: Optional[str] = None
    central_hypopnea_count: Optional[str] = None
    obstructive_hypopnea_count: Optional[str] = None
    unclassified_hypopnea_count: Optional[str] = None
    rera_count: Optional[str] = None
    apnea_hypopnea_rem_count: Optional[str] = None
    total_apnea_hypopnea_time_min: Optional[str] = None
    longest_apnea_sec: Optional[str] = None
    longest_hypopnea_min: Optional[str] = None
    total_csb_time_sec: Optional[str] = None
    csb_phases_count: Optional[str] = None
    snoring_index_si_per_hour: Optional[str] = None
    snoring_index_rem_per_hour: Optional[str] = None
    snoring_index_irregular_per_hour: Optional[str] = None
    total_snoring_time_min: Optional[str] = None
    min_pulse: Optional[str] = None
    max_pulse: Optional[str] = None
    mean_pulse: Optional[str] = None
    pulse_variances_count: Optional[str] = None
    pulse_variance_index_per_hour: Optional[str] = None
    max_hf: Optional[str] = None
    mean_hf: Optional[str] = None
    min_hf: Optional[str] = None
    bradycardia_count: Optional[str] = None
    tachycardia_count: Optional[str] = None
    extrasyst_count: Optional[str] = None
    mean_desaturation_duration_sec: Optional[str] = None
    longest_desaturation_sec: Optional[str] = None
    mean_desaturation_pct: Optional[str] = None
    total_desaturation_time_min: Optional[str] = None
    desaturation_time_per_hour: Optional[str] = None
    lim_count: Optional[str] = None
    limi_per_hour: Optional[str] = None
    non_plm_count: Optional[str] = None
    non_plmi_per_hour: Optional[str] = None
    plm_count: Optional[str] = None
    plmi_per_hour: Optional[str] = None


class AnnotationListResponse(BaseModel):
    total: int
    annotations: List[AnnotationListItemResponse]
