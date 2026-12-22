import pyedflib
import json
import logging
from typing import Dict, Any, List, Tuple


logger = logging.getLogger(__name__)

_PHYSICAL_DIMENSION_REPLACEMENTS = {"°": "deg", "º": "deg", "µ": "u", "μ": "u"}
_PRINTABLE_ASCII = bytes(range(32, 127))


def sanitize_edf_header(file_content: bytes) -> Tuple[bytes, List[str]]:
    """
    EDF 헤더에 포함된 비ASCII/제어 문자를 ASCII로 치환합니다.

    EDF 규격은 헤더 필드를 ASCII(32~126)로 제한하지만, 일부 장비(Somnologica 등)는
    물리 단위(예: 도(°))를 CP949 바이트로 기록해 pyedflib가 파일을 거부합니다.
    헤더 길이는 바뀌지 않으며 데이터 레코드는 그대로 유지됩니다.

    Returns:
        (치환된 바이트, 변경 내역 목록). 변경이 없으면 원본 객체를 그대로 반환합니다.
    """
    if not file_content or len(file_content) < 256:
        return file_content, []

    try:
        header_bytes = int(file_content[184:192].decode("ascii", errors="ignore").strip())
        n_signals = int(file_content[252:256].decode("ascii", errors="ignore").strip())
    except ValueError:
        return file_content, []

    if header_bytes < 256 or header_bytes > len(file_content):
        return file_content, []

    header = bytearray(file_content[:header_bytes])
    if not header.translate(None, _PRINTABLE_ASCII):
        return file_content, []

    changes: List[str] = []

    # 물리 단위 필드(채널당 8바이트)는 CP949로 해석해 의미 있는 ASCII로 치환
    dim_block_start = 256 + n_signals * 96
    if 0 < n_signals and 256 + n_signals * 256 <= header_bytes:
        for i in range(n_signals):
            start = dim_block_start + i * 8
            raw = bytes(header[start:start + 8])
            if not raw.translate(None, _PRINTABLE_ASCII):
                continue
            text = raw.decode("cp949", errors="replace")
            for src, dst in _PHYSICAL_DIMENSION_REPLACEMENTS.items():
                text = text.replace(src, dst)
            text = "".join(ch if 32 <= ord(ch) <= 126 else "?" for ch in text)
            fixed = text.strip().ljust(8)[:8].encode("ascii")
            header[start:start + 8] = fixed
            changes.append(f"signal[{i}] physical_dimension {raw!r} -> {fixed!r}")

    # 그 외 필드의 남은 문제 문자는 제자리에서 치환
    for idx, value in enumerate(header):
        if 32 <= value <= 126:
            continue
        header[idx] = 0x20 if value < 32 else 0x3F
        changes.append(f"header[{idx}] 0x{value:02x} -> {chr(header[idx])!r}")

    return bytes(header) + memoryview(file_content)[header_bytes:], changes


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


def _parse_edf_header(file_content: bytes) -> Dict[str, Any]:
    """
    EDF 헤더 필드(간단 파싱)를 추출합니다. 실패 시 'parse_error' 키를 반환합니다.
    """
    out: Dict[str, Any] = {}
    if not file_content or len(file_content) < 256:
        out["parse_error"] = "too_short"
        return out

    header = file_content[:256]

    def s(i: int, j: int) -> str:
        return header[i:j].decode("ascii", errors="ignore").strip()

    try:
        out["version_raw"] = s(0, 8)
        out["patient_id_raw"] = s(8, 88)
        out["header_bytes_raw"] = s(184, 192)
        out["record_duration_raw"] = s(236, 244)
        out["n_signals_raw"] = s(252, 256)

        try:
            out["header_bytes"] = int(out["header_bytes_raw"]) if out["header_bytes_raw"] else None
        except Exception:
            out["header_bytes"] = None

        try:
            out["record_duration"] = float(out["record_duration_raw"]) if out["record_duration_raw"] else None
        except Exception:
            out["record_duration"] = None

        try:
            out["n_signals"] = int(out["n_signals_raw"]) if out["n_signals_raw"] else None
        except Exception:
            out["n_signals"] = None

        if out.get("n_signals") is not None:
            out["min_expected_header"] = 256 + (out["n_signals"] * 256)
        else:
            out["min_expected_header"] = None

    except Exception as e:
        out["parse_error"] = str(e)

    return out


def _with_temp_edf(file_content: bytes, func):
    """pyedflib는 파일 경로가 필요하므로 바이트를 임시 파일로 저장해 func(path)를 실행합니다."""
    import tempfile
    import os

    with tempfile.NamedTemporaryFile(delete=False, suffix='.edf') as tmp_file:
        tmp_file.write(file_content)
        tmp_path = tmp_file.name

    try:
        return func(tmp_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def extract_edf_metadata(file_content: bytes) -> Dict[str, Any]:
    """
    EDF 파일에서 메타데이터를 추출합니다.

    Args:
        file_content: EDF 파일의 바이트 내용

    Returns:
        메타데이터 딕셔너리
    """
    return _with_temp_edf(file_content, extract_edf_metadata_from_path)


def extract_edf_metadata_from_path(path: str) -> Dict[str, Any]:
    """디스크의 EDF 파일 경로에서 메타데이터를 추출합니다."""
    try:
        f = pyedflib.EdfReader(path)
        try:
            start_dt = f.getStartdatetime()

            return {
                "patient_id": f.getPatientName(),
                "recording_date": start_dt.date() if start_dt else None,
                "recording_start_at": start_dt,
                "start_time": start_dt.strftime("%H:%M:%S") if start_dt else None,
                "duration": str(f.getFileDuration()) + " seconds",
                "num_signals": f.signals_in_file,
                "signal_labels": json.dumps(f.getSignalLabels()),
                "parse_warning": None,
            }
        finally:
            f.close()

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
    return _with_temp_edf(file_content, validate_edf_path)


def validate_edf_path(path: str) -> Dict[str, Any]:
    """디스크의 EDF 파일 경로를 검증합니다. 반환 형식은 validate_edf_file과 같습니다."""
    # 헤더를 간단히 파싱해 세부 상태를 파악합니다 (버전/헤더크기/레코드길이/채널수).
    header_info = {}
    try:
        with open(path, "rb") as fh:
            header_info = _parse_edf_header(fh.read(256))
    except Exception:
        header_info = {}

    header_parse_error = "parse_error" in header_info
    version_invalid = False
    invalid_duration = False
    header_inconsistent = False
    if header_info:
        ver = header_info.get("version_raw")
        if ver is not None and ver not in ("0", "0.0"):
            version_invalid = True

        rd = header_info.get("record_duration")
        if rd is not None and rd <= 0:
            invalid_duration = True

        hb = header_info.get("header_bytes")
        ns = header_info.get("n_signals")
        min_hb = header_info.get("min_expected_header")
        if hb is not None and ns is not None and min_hb is not None and hb < min_hb:
            header_inconsistent = True

    # header_suspect는 실제 파싱이 실패했거나 위의 불일치 중 하나가 발견되면 True
    header_suspect = header_parse_error or version_invalid or invalid_duration or header_inconsistent

    try:
        f = pyedflib.EdfReader(path)
        f.close()
        return {"valid": True, "error_type": None, "message": ""}

    except Exception as e:
        error_message = str(e).lower()

        # 먼저 header_info 기반으로 더 구체적인 오류를 반환 (사용자 파일들의 경우 pyedflib가 포맷 오류를 던지더라도
        # 헤더 필드 상태를 우선 보고합니다).
        if version_invalid:
            return {
                "valid": False,
                "error_type": "INVALID_VERSION",
                "message": f"EDF 버전 필드가 유효하지 않습니다: {header_info.get('version_raw')!s}"
            }

        if invalid_duration:
            return {
                "valid": False,
                "error_type": "INVALID_DURATION",
                "message": f"레코드 길이(duration) 필드가 유효하지 않습니다: {header_info.get('record_duration_raw')!s}"
            }

        if header_inconsistent:
            return {
                "valid": False,
                "error_type": "HEADER_INCONSISTENT",
                "message": f"헤더 바이트(header_bytes)와 채널 수(n_signals)가 불일치합니다: header_bytes={header_info.get('header_bytes')}, expected>={header_info.get('min_expected_header')}"
            }

        # header_info 파싱 자체가 실패했거나 의심스러운 경우
        if header_parse_error:
            return {
                "valid": False,
                "error_type": "HEADER_ERROR",
                "message": f"EDF 헤더가 손상되었거나 파일이 불완전합니다. 상세: {header_info.get('parse_error')!s}"
            }

        # 포괄적인 키워드 매핑 (마지막 수단)
        if any(k in error_message for k in ("not edf", "not an edf", "format error", "format errors", "unsupported format")):
            return {
                "valid": False,
                "error_type": "INVALID_FORMAT",
                "message": "올바른 EDF 파일 형식이 아닙니다."
            }

        if any(k in error_message for k in ("header", "file header", "header bytes", "header corrupted", "header error", "invalid header")):
            return {
                "valid": False,
                "error_type": "HEADER_ERROR",
                "message": "EDF 헤더가 손상되었습니다."
            }

        if any(k in error_message for k in ("read", "end of file", "unexpected end", "eof", "short read", "not enough data", "file too short")):
            return {
                "valid": False,
                "error_type": "CORRUPTED_DATA",
                "message": "EDF 데이터가 손상되었습니다."
            }

        # 헤더 의심 상태이면서 위 매핑에 걸리지 않으면 헤더 오류로 간주
        if header_suspect:
            return {
                "valid": False,
                "error_type": "HEADER_ERROR",
                "message": f"EDF 헤더가 손상되었거나 파일이 불완전합니다. 상세: {str(e)}"
            }

        # 알 수 없는 오류의 경우 원본 예외 메시지를 포함해서 반환
        return {
            "valid": False,
            "error_type": "UNKNOWN_ERROR",
            "message": f"유효하지 않은 EDF 파일입니다. 상세: {str(e)}"
        }
