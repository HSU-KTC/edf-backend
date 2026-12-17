import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from edf_utils import validate_edf_file

FILES = [
    r"d:\SI_PSG data\폴더 업로드 테스트\test_err_nsignals.edf",
    r"d:\SI_PSG data\폴더 업로드 테스트\test_err_records.edf",
    r"d:\SI_PSG data\폴더 업로드 테스트\test_err_version.edf",
    r"d:\SI_PSG data\폴더 업로드 테스트\test_err_duration.edf",
]


def main():
    results = []
    for p in FILES:
        entry = {"path": p}
        try:
            with open(p, "rb") as f:
                data = f.read()
            res = validate_edf_file(data)
            entry["result"] = res
        except FileNotFoundError:
            entry["error"] = "FILE_NOT_FOUND"
        except Exception as e:
            entry["error"] = str(e)
        results.append(entry)

    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
