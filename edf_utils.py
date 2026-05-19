import pyedflib
import json
import logging
from typing import Dict, Any


logger = logging.getLogger(__name__)


def _basic_edf_header_check(file_content: bytes) -> bool:
    """
    pyedflib 파싱이 실패했을 때 사용하는 최소 EDF 헤더 검증.
    완전한 표준 검증은 아니지만, 명백한 비-EDF 파일을 걸러냅니다.
    """
    if not file_content or len(file_content) < 256:
        return False

    header = file_content[:256]

    # EDF 버전 필드는 보통 '0       ' (8 bytes)
    version = header[0:8].decode("ascii", errors="ignore").strip()
    if version not in {"0", "0.0"}:
        return False

    # 헤더 길이(184:192), 레코드 길이(236:244), 신호 개수(252:256) 확인
    header_bytes_raw = header[184:192].decode("ascii", errors="ignore").strip()
    record_duration_raw = header[236:244].decode("ascii", errors="ignore").strip()
    n_signals_raw = header[252:256].decode("ascii", errors="ignore").strip()

    try:
        header_bytes = int(header_bytes_raw)
        record_duration = float(record_duration_raw)
        n_signals = int(n_signals_raw)
    except ValueError:
        return False

    if n_signals <= 0 or header_bytes < 256:
        return False
    if record_duration <= 0:
        return False

    # EDF 헤더 구조상 최소 길이 확인: 256 + (ns * 256)
    min_expected_header = 256 + (n_signals * 256)
    if header_bytes < min_expected_header:
        return False

    return len(file_content) >= header_bytes


def extract_edf_metadata(file_content: bytes) -> Dict[str, Any]:
    """
    EDF 파일에서 메타데이터를 추출합니다.

    Args:
        file_content: EDF 파일의 바이트 내용

    Returns:
        메타데이터 딕셔너리
    """
    try:
        # pyedflib는 파일 경로가 필요하므로, 임시 파일로 저장
        import tempfile
        import os

        with tempfile.NamedTemporaryFile(delete=False, suffix='.edf') as tmp_file:
            tmp_file.write(file_content)
            tmp_path = tmp_file.name

        try:
            # EDF 파일 열기
            f = pyedflib.EdfReader(tmp_path)

            start_dt = f.getStartdatetime()

            # 메타데이터 추출
            metadata = {
                "patient_id": f.getPatientName(),
                "recording_date": start_dt.date() if start_dt else None,
                "recording_start_at": start_dt,
                "start_time": start_dt.strftime("%H:%M:%S") if start_dt else None,
                "duration": str(f.getFileDuration()) + " seconds",
                "num_signals": f.signals_in_file,
                "signal_labels": json.dumps(f.getSignalLabels()),
                "parse_warning": None,
            }

            f.close()
            return metadata

        finally:
            # 임시 파일 삭제
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    except Exception as e:
        warning_message = f"EDF start datetime 파싱 실패: {e}"
        logger.warning(warning_message)

        # 메타데이터 추출 실패 시 기본값 반환
        return {
            "patient_id": "Unknown",
            "recording_date": None,
            "recording_start_at": None,
            "start_time": None,
            "duration": "Unknown",
            "num_signals": 0,
            "signal_labels": json.dumps([]),
            "parse_warning": warning_message,
        }


def validate_edf_file(file_content: bytes) -> Dict[str, Any]:
    """
    EDF 파일이 유효한지 검증합니다.

    Args:
        file_content: EDF 파일의 바이트 내용

    Returns:
        Dict[str, Any]: 유효 여부, 오류 유형, 상세 메시지
    """
    try:
        import tempfile
        import os

        with tempfile.NamedTemporaryFile(delete=False, suffix='.edf') as tmp_file:
            tmp_file.write(file_content)
            tmp_path = tmp_file.name

        try:
            f = pyedflib.EdfReader(tmp_path)
            f.close()
            return {"valid": True, "error_type": None, "message": ""}
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    except Exception as e:
        error_message = str(e).lower()

        # txt → edf 변경
        if "not edf" in error_message or "format errors" in error_message:
            return {
                "valid": False,
                "error_type": "INVALID_FORMAT",
                "message": "올바른 EDF 파일 형식이 아닙니다."
            }

        # 헤더 손상
        elif "header" in error_message:
            return {
                "valid": False,
                "error_type": "HEADER_ERROR",
                "message": "EDF 헤더가 손상되었습니다."
            }

        # 데이터 손실
        elif "read" in error_message:
            return {
                "valid": False,
                "error_type": "CORRUPTED_DATA",
                "message": "EDF 데이터가 손상되었습니다."
            }

        return {
            "valid": False,
            "error_type": "UNKNOWN_ERROR",
            "message": "유효하지 않은 EDF 파일입니다."
        }
