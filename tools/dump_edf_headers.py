import os
import json
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


DEFAULT_FILES = [
    r"d:\SI_PSG data\폴더 업로드 테스트\test_err_nsignals.edf",
    r"d:\SI_PSG data\폴더 업로드 테스트\test_err_records.edf",
    r"d:\SI_PSG data\폴더 업로드 테스트\test_err_version.edf",
    r"d:\SI_PSG data\폴더 업로드 테스트\test_err_duration.edf",
]


def parse_header_bytes(b: bytes) -> dict:
    def _slice(a, s, e):
        return a[s:e].decode("ascii", errors="ignore")

    out = {}
    try:
        out["version_raw"] = _slice(b, 0, 8).strip()
        out["patient_id_raw"] = _slice(b, 8, 88).strip()
        out["header_bytes_raw"] = _slice(b, 184, 192).strip()
        out["record_duration_raw"] = _slice(b, 236, 244).strip()
        out["n_signals_raw"] = _slice(b, 252, 256).strip()

        # try conversions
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


def inspect_file(path: str) -> dict:
    res = {"path": path}
    if not os.path.exists(path):
        res["error"] = "FILE_NOT_FOUND"
        return res

    try:
        with open(path, "rb") as f:
            data = f.read()

        res["file_size"] = len(data)
        header_preview = data[:512]
        parsed = parse_header_bytes(header_preview.ljust(256, b"\x00"))
        res.update(parsed)

        # header_bytes sanity checks
        hb = parsed.get("header_bytes")
        ns = parsed.get("n_signals")
        if hb is not None:
            res["header_bytes_ok"] = hb >= 256 and (ns is None or hb >= (256 + ns * 256))
        else:
            res["header_bytes_ok"] = False

        # additional notes
        notes = []
        if parsed.get("version_raw") not in ("0", "0.0"):
            notes.append("version_unexpected")
        if parsed.get("header_bytes") is None:
            notes.append("header_bytes_unparseable")
        if parsed.get("record_duration") is None:
            notes.append("record_duration_unparseable")
        if parsed.get("n_signals") is None:
            notes.append("n_signals_unparseable")

        res["notes"] = notes
        res["header_hex_preview"] = header_preview.hex()[:200]

    except Exception as e:
        res["error"] = str(e)

    return res


def main(paths=None):
    if paths is None:
        paths = DEFAULT_FILES

    out = []
    for p in paths:
        out.append(inspect_file(p))

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    args = sys.argv[1:]
    if args:
        main(args)
    else:
        main()
