import re
import json
import xml.etree.ElementTree as ET
from typing import Any, Dict, Optional


def _normalize_tag(tag: str) -> str:
    local = tag.split("}")[-1]
    return re.sub(r"[^a-z0-9]", "", local.lower())


def _collect_text_index(root: ET.Element) -> Dict[str, list[str]]:
    index: Dict[str, list[str]] = {}

    def add_value(key: str, value: Optional[str]) -> None:
        if not key or value is None:
            return
        cleaned = value.strip()
        if not cleaned:
            return
        index.setdefault(key, []).append(cleaned)

    for elem in root.iter():
        tag_key = _normalize_tag(elem.tag)

        if elem.text is None:
            value = ""
        else:
            value = elem.text.strip()

        if value:
            add_value(tag_key, value)

        for attr_name, attr_value in elem.attrib.items():
            attr_key = _normalize_tag(attr_name)
            add_value(attr_key, attr_value)
            add_value(f"{tag_key}{attr_key}", attr_value)

            # e.g. <Result Name="AHI">3.6</Result>
            if attr_key in {"name", "label", "title", "key", "item", "parameter"} and value:
                add_value(_normalize_tag(attr_value), value)

    # e.g. <Item><Label>AHI</Label><Value>3.6</Value></Item>
    for elem in root.iter():
        children = [c for c in list(elem) if c.text and c.text.strip()]
        if len(children) < 2:
            continue

        label_text: Optional[str] = None
        value_text: Optional[str] = None

        for child in children:
            child_key = _normalize_tag(child.tag)
            child_value = child.text.strip()
            if child_key in {"name", "label", "title", "key", "item", "parameter"} and not label_text:
                label_text = child_value
            elif child_key in {"value", "result", "data", "amount", "val"} and not value_text:
                value_text = child_value

        if label_text and value_text:
            add_value(_normalize_tag(label_text), value_text)

    return index


def _pick(index: Dict[str, list[str]], *candidates: str) -> Optional[str]:
    normalized_candidates = [_normalize_tag(candidate) for candidate in candidates]

    # 1) exact key match
    for candidate in normalized_candidates:
        values = index.get(candidate, [])
        for value in values:
            if value:
                return value

    # 2) fuzzy key match (candidate contained in key)
    for candidate in normalized_candidates:
        for key, values in index.items():
            if candidate in key:
                for value in values:
                    if value:
                        return value

    return None


def _to_float(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def _fmt_num(value: Optional[float], digits: int = 2) -> Optional[str]:
    if value is None:
        return None
    return f"{value:.{digits}f}"


def _format_seconds_hhmmss(total_seconds: Optional[float]) -> Optional[str]:
    if total_seconds is None or total_seconds < 0:
        return None
    sec = int(total_seconds)
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def _extract_cmpstudy_metrics(root: ET.Element) -> Dict[str, Optional[str]]:
    """CMPStudyConfig XML에서 이벤트 기반 메트릭을 계산합니다."""
    metrics: Dict[str, Optional[str]] = {}

    epoch_length_text = None
    epoch_node = root.find(".//EpochLength")
    if epoch_node is not None and epoch_node.text:
        epoch_length_text = epoch_node.text.strip()

    epoch_length = _to_float(epoch_length_text) or 30.0

    sleep_stage_nodes = root.findall(".//SleepStages/SleepStage")
    tib_seconds = len(sleep_stage_nodes) * epoch_length if sleep_stage_nodes else None
    tib_hours = (tib_seconds / 3600.0) if tib_seconds else None

    events = root.findall(".//ScoredEvents/ScoredEvent")
    apnea_count = 0
    hypopnea_count = 0
    rera_count = 0
    desat_count = 0
    lowest_spo2_values: list[float] = []
    start_values: list[float] = []
    end_values: list[float] = []

    for event in events:
        name_text = (event.findtext("Name") or "").strip().lower()
        start = _to_float((event.findtext("Start") or "").strip())
        duration = _to_float((event.findtext("Duration") or "").strip())

        if start is not None:
            start_values.append(start)
            if duration is not None:
                end_values.append(start + duration)

        lowest_spo2 = _to_float((event.findtext("LowestSpO2") or "").strip())
        if lowest_spo2 is not None:
            lowest_spo2_values.append(lowest_spo2)

        if "apnea" in name_text:
            apnea_count += 1
        if "hypopnea" in name_text:
            hypopnea_count += 1
        if "rera" in name_text:
            rera_count += 1
        if "desaturation" in name_text:
            desat_count += 1

    apnea_hypopnea = apnea_count + hypopnea_count
    rdi_events = apnea_hypopnea + rera_count

    ahi_per_hour = (apnea_hypopnea / tib_hours) if tib_hours and tib_hours > 0 else None
    rdi_per_hour = (rdi_events / tib_hours) if tib_hours and tib_hours > 0 else None
    apnea_index = (apnea_count / tib_hours) if tib_hours and tib_hours > 0 else None
    hypopnea_index = (hypopnea_count / tib_hours) if tib_hours and tib_hours > 0 else None
    odi_per_hour = (desat_count / tib_hours) if tib_hours and tib_hours > 0 else None
    lowest_spo2 = min(lowest_spo2_values) if lowest_spo2_values else None

    metrics["begin_time"] = _format_seconds_hhmmss(min(start_values)) if start_values else None
    metrics["end_time"] = _format_seconds_hhmmss(max(end_values)) if end_values else None
    metrics["meas_time_tib"] = _format_seconds_hhmmss(tib_seconds)
    metrics["evaluation_time_tst"] = _format_seconds_hhmmss(tib_seconds)

    metrics["ahi_per_hour"] = _fmt_num(ahi_per_hour)
    metrics["rdi_per_hour"] = _fmt_num(rdi_per_hour)
    metrics["apnea_index_per_hour"] = _fmt_num(apnea_index)
    metrics["hypopnea_index_per_hour"] = _fmt_num(hypopnea_index)
    metrics["odi_per_hour"] = _fmt_num(odi_per_hour)
    metrics["desaturations_count"] = str(desat_count) if desat_count > 0 else None
    metrics["lowest_desaturation"] = _fmt_num(lowest_spo2, 0)
    metrics["findings_ahi"] = _fmt_num(ahi_per_hour)
    metrics["findings_min_spo2"] = _fmt_num(lowest_spo2, 0)

    return metrics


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
            "patient_id": _pick(index, "patientid", "patientnumber", "patientserialnumber", "patnumber"),
            "name": _pick(index, "patientname", "firstname", "givenname"),
            "age_sex": _pick(index, "agesex", "sex"),
            "exam_date": _pick(index, "examdate", "dateofexam", "recordingdate", "date", "begin"),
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

    metadata["annotation_fields"] = {
        "surname": _pick(index, "surname", "lastname", "familyname"),
        "first_name": _pick(index, "firstname", "givenname", "patientname"),
        "date_of_birth": _pick(index, "dateofbirth", "birthdate", "dob"),
        "pat_number": _pick(index, "patnumber", "patientnumber", "patientid"),
        "nhs_no": _pick(index, "nhsno"),
        "comment": _pick(index, "comment"),
        "height": _pick(index, "height"),
        "weight": _pick(index, "weight"),
        "sex": _pick(index, "sex"),
        "bmi": _pick(index, "bmi"),
        "begin_time": _pick(index, "begin", "recordstarttime", "starttime"),
        "end_time": _pick(index, "end", "recordendtime", "endtime"),
        "meas_time_tib": _pick(index, "meastimetib", "timeinbedtib", "tib"),
        "light_off": _pick(index, "lightoff"),
        "evaluation_period_spt": _pick(index, "evaluationperiodspt", "spt"),
        "evaluation_time_tst": _pick(index, "evaluationtimetst", "totalsleeptimetst", "tst"),
        "artifact": _pick(index, "artifact"),
        "findings_text": _pick(index, "findings", "finding", "summary"),
        "findings_ahi": _pick(index, "ahi", "ahiperhour"),
        "findings_min_spo2": _pick(index, "minspo2", "lowestoxygendesaturation", "minimumspo2"),
        "findings_sleep_efficiency": _pick(index, "sleepefficiency", "sleepquality"),
        "scorer_name": _pick(index, "scorer", "doctor", "evaluator"),
        "ahi_per_hour": _pick(index, "ahiperhour", "ahi"),
        "rdi_per_hour": _pick(index, "rdiperhour", "rdi"),
        "apnea_index_per_hour": _pick(index, "apneaindexperhour", "apneaindex"),
        "hypopnea_index_per_hour": _pick(index, "hypopneaindexperhour", "hypopneaindex"),
        "ahi_in_rem_per_hour": _pick(index, "ahiinremperhour", "ahiinrem"),
        "odi_per_hour": _pick(index, "desaturationindexodiperhour", "odiperhour", "odi"),
        "odi_rem_per_hour": _pick(index, "desaturationindexodiinremperhour", "odiinrem", "odiremperhour"),
        "desaturations_count": _pick(index, "numberofdesaturations", "desaturations"),
        "desaturations_rem_count": _pick(index, "numberofdesaturationsinrem", "desaturationsinrem"),
        "desaturations_lt90_count": _pick(index, "numberofdesaturations90", "desaturations90"),
        "lowest_desaturation": _pick(index, "lowestdesaturation", "lowestoxygendesaturation"),
        "mean_saturation": _pick(index, "meansaturation"),
        "min_saturation": _pick(index, "minsaturation"),
        "time_below_90_pct": _pick(index, "timebelow90", "lt90"),
        "snoring_index_si_per_hour": _pick(index, "snoringindexsiperhour", "snoringindex"),
        "total_snoring_time_min": _pick(index, "totalsnoringtime", "snoringtime"),
        "min_pulse": _pick(index, "minpulse", "minheartrate"),
        "max_pulse": _pick(index, "maxpulse", "maxheartrate"),
        "mean_pulse": _pick(index, "meanpulse", "meanheartrate"),
        "pulse_variance_index_per_hour": _pick(index, "pulsevarianceindexperhour", "pulsevarianceindex"),
        "max_hf": _pick(index, "maximumhf", "maxhf"),
        "mean_hf": _pick(index, "meanhf"),
        "min_hf": _pick(index, "minimumhf", "minhf"),
        "lim_count": _pick(index, "lim", "limcount"),
        "limi_per_hour": _pick(index, "limiperhour", "limi"),
        "plm_count": _pick(index, "plm", "plmcount"),
        "plmi_per_hour": _pick(index, "plmiperhour", "plmi"),
    }

    # CMPStudyConfig 형식은 이벤트/수면단계 중심 XML이라 파생 지표를 계산해 보강합니다.
    if _normalize_tag(root.tag) == "cmpstudyconfig":
        derived = _extract_cmpstudy_metrics(root)
        for key, value in derived.items():
            if not metadata["annotation_fields"].get(key) and value is not None:
                metadata["annotation_fields"][key] = value

    metadata["raw_key_count"] = len(index)
    metadata["raw_keys"] = sorted(index.keys())
    return metadata


def metadata_to_json(metadata: Dict[str, Any]) -> str:
    return json.dumps(metadata, ensure_ascii=False)
