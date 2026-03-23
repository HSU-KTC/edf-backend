import re
import json
import xml.etree.ElementTree as ET
from typing import Any, Dict, Optional


def _normalize_tag(tag: str) -> str:
    local = tag.split("}")[-1]
    return re.sub(r"[^a-z0-9]", "", local.lower())


def _collect_text_index(root: ET.Element) -> Dict[str, list[str]]:
    index: Dict[str, list[str]] = {}
    for elem in root.iter():
        if elem.text is None:
            continue
        value = elem.text.strip()
        if not value:
            continue
        key = _normalize_tag(elem.tag)
        index.setdefault(key, []).append(value)
    return index


def _pick(index: Dict[str, list[str]], *candidates: str) -> Optional[str]:
    for candidate in candidates:
        values = index.get(candidate, [])
        for value in values:
            if value:
                return value
    return None


def _join_time_range(start: Optional[str], end: Optional[str]) -> Optional[str]:
    if start and end:
        return f"{start}~{end}"
    return start or end


def extract_xml_metadata(file_content: bytes) -> Dict[str, Any]:
    """
    XML 어노테이션 파일에서 주요 필드 값을 추출합니다.

    Raises:
        ValueError: XML 파싱 실패 시
    """
    try:
        root = ET.fromstring(file_content)
    except Exception as exc:
        raise ValueError("유효한 XML 형식이 아닙니다.") from exc

    index = _collect_text_index(root)

    basic_exam_start = _pick(index, "recordstarttime", "starttime")
    basic_exam_end = _pick(index, "recordendtime", "endtime")

    metadata = {
        "basic_info": {
            "patient_id": _pick(index, "patientid", "patientnumber", "patientserialnumber"),
            "name": _pick(index, "name", "patientname"),
            "age_sex": _pick(index, "agesex"),
            "exam_date": _pick(index, "examdate", "dateofexam", "recordingdate", "date"),
            "recording_time": _join_time_range(basic_exam_start, basic_exam_end),
        },
        "patient": {
            "patient_number": _pick(index, "patientnumber"),
            "year": _pick(index, "year"),
            "start_time": _pick(index, "starttime"),
            "num_of_image_epoch": _pick(index, "numofimageepoch", "numofimage", "numofepoch", "epochcount"),
        },
        "analysis_start": {
            "start_time": _pick(index, "analysisstarttime", "analysisstart", "starttime"),
            "start_epoch": _pick(index, "analysisstartepoch", "startepoch"),
        },
        "report": {
            "patient_serial_number": _pick(index, "patientserialnumber", "serialnumber"),
            "sex": _pick(index, "sex"),
            "age": _pick(index, "age"),
            "bmi": _pick(index, "bmi"),
            "date_of_exam": _pick(index, "dateofexam", "examdate"),
            "time_in_bed_tib": _pick(index, "timeinbedtib", "timeinbed"),
            "total_sleep_time_tst": _pick(index, "totalsleeptimetst", "totalsleeptime"),
            "sleep_efficiency": _pick(index, "sleepefficiency"),
            "sleep_latency": _pick(index, "sleeplatency"),
            "rem_latency": _pick(index, "remlatency"),
            "wake_after_sleep_onset_waso": _pick(index, "wakeaftersleeponsetwaso", "wakeaftersleeponset"),
            "total_wake_time_twt": _pick(index, "totalwaketimetwt", "totalwaketime"),
            "ratio_twt_to_tib": _pick(index, "ratiotwttotib"),
            "ahi": _pick(index, "ahi"),
            "rdi": _pick(index, "rdi"),
            "lowest_oxygen_desaturation": _pick(index, "lowestoxygendesaturation"),
            "mean_heart_rate": _pick(index, "meanheartrate"),
            "total_arousal_index": _pick(index, "totalarousalindex"),
        },
        "event": {
            "event_number": _pick(index, "eventnumber"),
            "event_label": _pick(index, "eventlabel", "label"),
            "start_time": _pick(index, "eventstarttime", "starttime"),
            "end_time": _pick(index, "eventendtime", "endtime"),
            "start_epoch": _pick(index, "eventstartepoch", "startepoch"),
            "end_epoch": _pick(index, "eventendepoch", "endepoch"),
            "duration_second": _pick(index, "durationsecond", "duration", "eventduration"),
        },
    }

    metadata["raw_key_count"] = len(index)
    return metadata


def metadata_to_json(metadata: Dict[str, Any]) -> str:
    return json.dumps(metadata, ensure_ascii=False)
