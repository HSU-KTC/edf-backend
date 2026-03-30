import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import SessionLocal, User, EDFFile, Annotation
from minio_client import get_minio_client


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Delete all EDF/XML files for a user email (dry-run by default)."
    )
    parser.add_argument("--email", required=True, help="Target user email")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually delete objects and DB rows. Without this flag, only print targets.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    db = SessionLocal()

    try:
        user = db.query(User).filter(User.email == args.email).first()
        if not user:
            print(f"user not found: {args.email}")
            return

        annotations = db.query(Annotation).filter(Annotation.user_id == user.id).all()
        files = db.query(EDFFile).filter(EDFFile.user_id == user.id).all()

        print(f"user_id={user.id} email={user.email}")
        print(f"annotations={len(annotations)}")
        print(f"edf_files={len(files)}")

        if not args.apply:
            print("dry-run mode. add --apply to execute deletion")
            if annotations:
                print("annotation objects:")
                for a in annotations:
                    print(f"  ann_id={a.id} minio={a.minio_object_name}")
            if files:
                print("edf objects:")
                for f in files:
                    print(f"  file_id={f.id} minio={f.minio_object_name}")
            return

        minio = get_minio_client()

        ann_deleted = 0
        file_deleted = 0
        minio_fail = 0

        # FK 안전을 위해 annotations 먼저 삭제
        for ann in annotations:
            if ann.minio_object_name:
                try:
                    minio.delete_file(ann.minio_object_name)
                except Exception as exc:
                    minio_fail += 1
                    print(f"warn: failed to delete annotation object ann_id={ann.id}: {exc}")
            db.delete(ann)
            ann_deleted += 1

        for f in files:
            if f.minio_object_name:
                try:
                    minio.delete_file(f.minio_object_name)
                except Exception as exc:
                    minio_fail += 1
                    print(f"warn: failed to delete edf object file_id={f.id}: {exc}")
            db.delete(f)
            file_deleted += 1

        db.commit()
        print(
            f"done: deleted annotations={ann_deleted}, edf_files={file_deleted}, minio_failures={minio_fail}"
        )

    finally:
        db.close()


if __name__ == "__main__":
    main()
