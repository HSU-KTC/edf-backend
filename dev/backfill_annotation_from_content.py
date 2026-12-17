import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import SessionLocal, Annotation
from xml_utils import extract_xml_metadata, metadata_to_json


def main() -> None:
    db = SessionLocal()
    updated = 0
    failed = 0

    try:
        rows = db.query(Annotation).filter(Annotation.content.isnot(None)).all()

        for row in rows:
            try:
                if isinstance(row.content, bytes):
                    raw = row.content
                else:
                    raw = (row.content or "").encode("utf-8", errors="ignore")

                if not raw.strip():
                    continue

                parsed = extract_xml_metadata(raw)
                fields = parsed.get("annotation_fields", {})

                for key, value in fields.items():
                    if hasattr(row, key):
                        setattr(row, key, value)

                row.parsed_data = metadata_to_json(parsed)
                updated += 1
            except Exception as exc:
                failed += 1
                print(f"fail id={row.id} file={row.original_filename}: {exc}")

        db.commit()
        print(f"done updated={updated} failed={failed}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
