import pyedflib
import json
from datetime import datetime
from typing import Dict, Any
import io


def extract_edf_metadata(file_content: bytes) -> Dict[str, Any]:
    """
    EDF 파일에서 메타데이터를 추출합니다.

    Args:
        file_content: EDF 파일의 바이트 내용

    Returns:
        메타데이터 딕셔너리
    """
    try:
        # 바이트 데이터를 임시 파일처럼 다루기 위해 BytesIO 사용
        file_obj = io.BytesIO(file_content)

        # pyedflib는 파일 경로가 필요하므로, 임시 파일로 저장
        import tempfile
        import os

        with tempfile.NamedTemporaryFile(delete=False, suffix='.edf') as tmp_file:
            tmp_file.write(file_content)
            tmp_path = tmp_file.name

        try:
            # EDF 파일 열기
            f = pyedflib.EdfReader(tmp_path)

            # 메타데이터 추출
            metadata = {
                "patient_id": f.getPatientName(),
                "recording_date": f.getStartdatetime().strftime("%Y-%m-%d") if f.getStartdatetime() else None,
                "start_time": f.getStartdatetime().strftime("%H:%M:%S") if f.getStartdatetime() else None,
                "duration": str(f.getFileDuration()) + " seconds",
                "num_signals": f.signals_in_file,
                "signal_labels": json.dumps(f.getSignalLabels())
            }

            f.close()
            return metadata

        finally:
            # 임시 파일 삭제
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    except Exception as e:
        # 메타데이터 추출 실패 시 기본값 반환
        return {
            "patient_id": "Unknown",
            "recording_date": None,
            "start_time": None,
            "duration": "Unknown",
            "num_signals": 0,
            "signal_labels": json.dumps([])
        }


def validate_edf_file(file_content: bytes) -> bool:
    """
    EDF 파일이 유효한지 검증합니다.

    Args:
        file_content: EDF 파일의 바이트 내용

    Returns:
        유효하면 True, 아니면 False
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
            return True
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    except Exception:
        return False
