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

    # ── 수면 단계 인덱스 구성 (epoch index → stage value) ───────────────────
    sleep_stage_nodes = root.findall(".//SleepStages/SleepStage")
    sleep_stages: list[int] = []
    for node in sleep_stage_nodes:
        try:
            sleep_stages.append(int(node.text.strip()))
        except Exception:
            sleep_stages.append(-1)

    tib_seconds = len(sleep_stages) * epoch_length if sleep_stages else None
    tib_hours = (tib_seconds / 3600.0) if tib_seconds else None

    # TST: 실제 수면 단계(1,2,3,5)만 합산
    sleep_stage_values = {1, 2, 3, 5}
    sleep_epoch_count = sum(1 for s in sleep_stages if s in sleep_stage_values)
    tst_seconds = sleep_epoch_count * epoch_length if sleep_stages else None
    tst_hours = (tst_seconds / 3600.0) if tst_seconds else None
    sleep_efficiency = None
    if tib_seconds and tib_seconds > 0 and tst_seconds is not None:
        sleep_efficiency = (tst_seconds / tib_seconds) * 100.0

    # REM stage 값: AASM/Somnolyzer 인코딩 — 5(또는 4)를 REM으로 처리
    REM_STAGES = {5}

    def _get_stage_at(t_sec: Optional[float]) -> int:
        if t_sec is None or not sleep_stages or epoch_length <= 0:
            return -1
        idx = int(t_sec / epoch_length)
        if 0 <= idx < len(sleep_stages):
            return sleep_stages[idx]
        return -1

    def _is_rem(t_sec: Optional[float]) -> bool:
        return _get_stage_at(t_sec) in REM_STAGES

    rem_epoch_count = sum(1 for s in sleep_stages if s in REM_STAGES)
    rem_seconds = rem_epoch_count * epoch_length
    rem_hours = rem_seconds / 3600.0 if rem_seconds > 0 else None

    # ── 이벤트 순회 ──────────────────────────────────────────────────────────
    events = root.findall(".//ScoredEvents/ScoredEvent")

    apnea_count = 0
    central_apnea_count = 0
    obstructive_apnea_count = 0
    mixed_apnea_count = 0
    hypopnea_count = 0
    central_hypopnea_count = 0
    obstructive_hypopnea_count = 0
    unclassified_hypopnea_count = 0
    rera_count = 0
    apnea_hypopnea_rem_count = 0

    apnea_durations: list[float] = []
    hypopnea_durations: list[float] = []

    csb_count = 0
    csb_duration_total = 0.0

    snoring_count = 0
    snoring_rem_count = 0
    snoring_irregular_count = 0
    snoring_durations: list[float] = []

    desat_count = 0
    desat_rem_count = 0
    desat_lt90_count = 0
    desat_durations: list[float] = []
    desat_spo2_drops: list[float] = []
    lowest_spo2_values: list[float] = []
    t90_seconds = 0.0

    bradycardia_count = 0
    tachycardia_count = 0
    extrasyst_count = 0

    non_plm_count = 0
    lm_count = 0
    plm_count = 0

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

        in_rem = _is_rem(start)

        # ── Apnea 계열 ──
        if "apnea" in name_text:
            apnea_count += 1
            if duration is not None:
                apnea_durations.append(duration)
            if in_rem:
                apnea_hypopnea_rem_count += 1

            if "central" in name_text:
                central_apnea_count += 1
            elif "obstructive" in name_text:
                obstructive_apnea_count += 1
            elif "mixed" in name_text:
                mixed_apnea_count += 1

        # ── Hypopnea 계열 ──
        if "hypopnea" in name_text:
            hypopnea_count += 1
            if duration is not None:
                hypopnea_durations.append(duration)
            if in_rem:
                apnea_hypopnea_rem_count += 1

            if "central" in name_text:
                central_hypopnea_count += 1
            elif "obstructive" in name_text:
                obstructive_hypopnea_count += 1
            else:
                unclassified_hypopnea_count += 1

        # ── RERA ──
        if "rera" in name_text:
            rera_count += 1

        # ── CSB ──
        if "csb" in name_text or "cheyne" in name_text:
            csb_count += 1
            if duration is not None:
                csb_duration_total += duration

        # ── Snoring ──
        if "snoring" in name_text or "snore" in name_text:
            snoring_count += 1
            if in_rem:
                snoring_rem_count += 1
            if "irregular" in name_text:
                snoring_irregular_count += 1
            if duration is not None:
                snoring_durations.append(duration)

        # ── Desaturation ──
        lowest_spo2 = _to_float((event.findtext("LowestSpO2") or "").strip())
        if lowest_spo2 is not None:
            lowest_spo2_values.append(lowest_spo2)

        spo2_drop = _to_float((event.findtext("Desaturation") or
                                event.findtext("SpO2Drop") or "").strip())
        if "desaturation" in name_text or "spo2" in name_text:
            desat_count += 1
            if in_rem:
                desat_rem_count += 1
            if duration is not None:
                desat_durations.append(duration)
            if spo2_drop is not None:
                desat_spo2_drops.append(spo2_drop)
            if lowest_spo2 is not None and lowest_spo2 < 90:
                desat_lt90_count += 1
                if duration is not None:
                    t90_seconds += duration

        # ── ECG ──
        if "bradycardia" in name_text:
            bradycardia_count += 1
        if "tachycardia" in name_text:
            tachycardia_count += 1
        if "extrasystol" in name_text or "extrasyst" in name_text:
            extrasyst_count += 1

        # ── Leg ──
        if ("non-plm" in name_text or "nonplm" in name_text or
                "non plm" in name_text):
            non_plm_count += 1
        # "PLM" 이벤트는 Non-PLM과 구분해서 계산
        if "plm" in name_text and "non-plm" not in name_text and "nonplm" not in name_text:
            plm_count += 1
        if "limb movement" in name_text or "leg movement" in name_text or name_text in {"lm", "leg"}:
            lm_count += 1

    # ── 파생 메트릭 계산 ─────────────────────────────────────────────────────
    apnea_hypopnea = apnea_count + hypopnea_count
    rdi_events = apnea_hypopnea + rera_count

    base_hours = tst_hours if tst_hours and tst_hours > 0 else tib_hours
    ahi = (apnea_hypopnea / base_hours) if base_hours and base_hours > 0 else None
    rdi = (rdi_events / base_hours) if base_hours and base_hours > 0 else None
    ai = (apnea_count / base_hours) if base_hours and base_hours > 0 else None
    hi = (hypopnea_count / base_hours) if base_hours and base_hours > 0 else None
    odi = (desat_count / base_hours) if base_hours and base_hours > 0 else None
    ahi_rem = (apnea_hypopnea_rem_count / rem_hours) if rem_hours else None

    snoring_si = (snoring_count / base_hours) if base_hours and base_hours > 0 else None
    snoring_rem_si = (snoring_rem_count / base_hours) if base_hours and base_hours > 0 else None
    snoring_irr_si = (snoring_irregular_count / base_hours) if base_hours and base_hours > 0 else None
    snoring_total_min = sum(snoring_durations) / 60.0 if snoring_durations else None

    limi = (lm_count / base_hours) if base_hours and base_hours > 0 else None
    non_plmi = (non_plm_count / base_hours) if base_hours and base_hours > 0 else None
    plmi = (plm_count / base_hours) if base_hours and base_hours > 0 else None

    lowest_spo2 = min(lowest_spo2_values) if lowest_spo2_values else None

    total_ah_dur_sec = sum(apnea_durations) + sum(hypopnea_durations)
    total_ah_dur_min = _format_seconds_hhmmss(total_ah_dur_sec) if total_ah_dur_sec else None

    desat_total_sec = sum(desat_durations) if desat_durations else None
    desat_total_min = _format_seconds_hhmmss(desat_total_sec) if desat_total_sec else None
    desat_time_per_hour: Optional[str] = None
    if desat_total_sec is not None and base_hours and base_hours > 0:
        dph_sec = desat_total_sec / base_hours
        desat_time_per_hour = _format_seconds_hhmmss(dph_sec)

    mean_desat_dur = (sum(desat_durations) / len(desat_durations)) if desat_durations else None
    longest_desat = max(desat_durations) if desat_durations else None
    mean_desat_pct = (sum(desat_spo2_drops) / len(desat_spo2_drops)) if desat_spo2_drops else None

    # ── metrics 딕셔너리 구성 ────────────────────────────────────────────────
    metrics["begin_time"] = _format_seconds_hhmmss(min(start_values)) if start_values else None
    metrics["end_time"] = _format_seconds_hhmmss(max(end_values)) if end_values else None
    metrics["meas_time_tib"] = _format_seconds_hhmmss(tib_seconds)
    metrics["evaluation_time_tst"] = _format_seconds_hhmmss(tst_seconds)
    metrics["findings_sleep_efficiency"] = _fmt_num(sleep_efficiency, 1)

    metrics["ahi_per_hour"] = _fmt_num(ahi)
    metrics["rdi_per_hour"] = _fmt_num(rdi)
    metrics["apnea_index_per_hour"] = _fmt_num(ai)
    metrics["hypopnea_index_per_hour"] = _fmt_num(hi)
    metrics["ahi_in_rem_per_hour"] = _fmt_num(ahi_rem)
    metrics["odi_per_hour"] = _fmt_num(odi)
    metrics["findings_ahi"] = _fmt_num(ahi)
    metrics["findings_min_spo2"] = _fmt_num(lowest_spo2, 0)
    metrics["lowest_desaturation"] = _fmt_num(lowest_spo2, 0)
    metrics["desaturations_count"] = str(desat_count)
    metrics["desaturations_rem_count"] = str(desat_rem_count)
    metrics["desaturations_lt90_count"] = str(desat_lt90_count)
    if tib_seconds and tib_seconds > 0:
        metrics["time_below_90_pct"] = _fmt_num((t90_seconds / tib_seconds) * 100.0, 1)

    # Apnea/Hypopnea 세부 카운트
    metrics["apnea_count"] = str(apnea_count)
    metrics["central_apnea_count"] = str(central_apnea_count)
    metrics["obstructive_apnea_count"] = str(obstructive_apnea_count)
    metrics["mixed_apnea_count"] = str(mixed_apnea_count)
    metrics["hypopnea_count"] = str(hypopnea_count)
    metrics["central_hypopnea_count"] = str(central_hypopnea_count)
    metrics["obstructive_hypopnea_count"] = str(obstructive_hypopnea_count)
    metrics["unclassified_hypopnea_count"] = str(unclassified_hypopnea_count)
    metrics["rera_count"] = str(rera_count)
    metrics["apnea_hypopnea_rem_count"] = str(apnea_hypopnea_rem_count)
    metrics["total_apnea_hypopnea_time_min"] = total_ah_dur_min
    metrics["longest_apnea_sec"] = _fmt_num(max(apnea_durations), 0) if apnea_durations else None
    metrics["longest_hypopnea_min"] = _format_seconds_hhmmss(max(hypopnea_durations)) if hypopnea_durations else None
    metrics["total_csb_time_sec"] = _fmt_num(csb_duration_total, 0) if csb_count else "0"
    metrics["csb_phases_count"] = str(csb_count)

    # Snoring
    metrics["snoring_index_si_per_hour"] = _fmt_num(snoring_si)
    metrics["snoring_index_rem_per_hour"] = _fmt_num(snoring_rem_si)
    metrics["snoring_index_irregular_per_hour"] = _fmt_num(snoring_irr_si)
    metrics["total_snoring_time_min"] = _fmt_num(snoring_total_min)

    # Desaturation 세부
    metrics["mean_desaturation_duration_sec"] = _fmt_num(mean_desat_dur, 0)
    metrics["longest_desaturation_sec"] = _fmt_num(longest_desat, 0)
    metrics["mean_desaturation_pct"] = _fmt_num(mean_desat_pct, 0)
    metrics["total_desaturation_time_min"] = desat_total_min
    metrics["desaturation_time_per_hour"] = desat_time_per_hour

    # ECG
    metrics["bradycardia_count"] = str(bradycardia_count)
    metrics["tachycardia_count"] = str(tachycardia_count)
    metrics["extrasyst_count"] = str(extrasyst_count)

    # Leg movement
    metrics["lim_count"] = str(lm_count)
    metrics["limi_per_hour"] = _fmt_num(limi)
    metrics["non_plm_count"] = str(non_plm_count)
    metrics["non_plmi_per_hour"] = _fmt_num(non_plmi)
    metrics["plm_count"] = str(plm_count)
    metrics["plmi_per_hour"] = _fmt_num(plmi)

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
        "snoring_index_rem_per_hour": _pick(index, "snoringindexsiinrem", "snoringindexremperhour"),
        "snoring_index_irregular_per_hour": _pick(index, "snoringindexsiirregular", "snoringirregular"),
        "total_snoring_time_min": _pick(index, "totalsnoringtime", "snoringtime"),
        "min_pulse": _pick(index, "minpulse", "minheartrate"),
        "max_pulse": _pick(index, "maxpulse", "maxheartrate"),
        "mean_pulse": _pick(index, "meanpulse", "meanheartrate"),
        "pulse_variances_count": _pick(index, "pulsevariances", "pulsevariance"),
        "pulse_variance_index_per_hour": _pick(index, "pulsevarianceindexperhour", "pulsevarianceindex"),
        "max_hf": _pick(index, "maximumhf", "maxhf"),
        "mean_hf": _pick(index, "meanhf"),
        "min_hf": _pick(index, "minimumhf", "minhf"),
        "bradycardia_count": _pick(index, "bradycardia", "bradycardiacount"),
        "tachycardia_count": _pick(index, "tachycardia", "tachycardiacount"),
        "extrasyst_count": _pick(index, "extrasyst", "extrasystol"),
        "mean_desaturation_duration_sec": _pick(index, "meandesaturationduration", "meandesatduration"),
        "longest_desaturation_sec": _pick(index, "longestdesaturation", "maxdesatduration"),
        "mean_desaturation_pct": _pick(index, "meandesaturation", "meandesatpct"),
        "total_desaturation_time_min": _pick(index, "totaldesaturationtime", "totaldesattime"),
        "desaturation_time_per_hour": _pick(index, "desaturationtimeperhour", "desattimeperhour"),
        "lim_count": _pick(index, "lim", "limcount"),
        "limi_per_hour": _pick(index, "limiperhour", "limi"),
        "non_plm_count": _pick(index, "nonplm", "nonplmcount"),
        "non_plmi_per_hour": _pick(index, "nonplmiperhour", "nonplmi"),
        "plm_count": _pick(index, "plm", "plmcount"),
        "plmi_per_hour": _pick(index, "plmiperhour", "plmi"),
        # Apnea/Hypopnea 세부
        "apnea_count": _pick(index, "apneacount", "numberofapnea"),
        "central_apnea_count": _pick(index, "centralapneacount", "numbercentralapnea"),
        "obstructive_apnea_count": _pick(index, "obstructiveapneacount", "numberobstructiveapnea"),
        "mixed_apnea_count": _pick(index, "mixedapneacount", "numbermixedapnea"),
        "hypopnea_count": _pick(index, "hypopneacount", "numberofhypopnea"),
        "central_hypopnea_count": _pick(index, "centralhypopneacount", "numbercentralhypopnea"),
        "obstructive_hypopnea_count": _pick(index, "obstructivehypopneacount", "numberobstructivehypopnea"),
        "unclassified_hypopnea_count": _pick(index, "unclassifiedhypopneacount", "numberunclassifiedhypopnea"),
        "rera_count": _pick(index, "rera", "reracount"),
        "apnea_hypopnea_rem_count": _pick(index, "apneahypopneainrem", "numberahrem"),
        "total_apnea_hypopnea_time_min": _pick(index, "totalapneahypopneatime", "rdtmin"),
        "longest_apnea_sec": _pick(index, "longestapnea", "maxapneasec"),
        "longest_hypopnea_min": _pick(index, "longesthypopnea", "maxhypopneamin"),
        "total_csb_time_sec": _pick(index, "totalcsbtime", "csbtimesec"),
        "csb_phases_count": _pick(index, "csbphases", "csbcount"),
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
