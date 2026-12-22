from minio import Minio
from minio.error import S3Error
from io import BytesIO
from config import settings
import logging

logger = logging.getLogger(__name__)


class MinIOClient:
    """MinIO 클라이언트 래퍼"""

    def __init__(self):
        """MinIO 클라이언트 초기화"""
        self.client = Minio(
            settings.MINIO_ENDPOINT,
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_SECURE
        )
        self.bucket_name = settings.MINIO_BUCKET_NAME
        self._ensure_bucket_exists()

    def _ensure_bucket_exists(self):
        """버킷이 존재하는지 확인하고 없으면 생성"""
        try:
            if not self.client.bucket_exists(self.bucket_name):
                self.client.make_bucket(self.bucket_name)
                logger.info(f"버킷 '{self.bucket_name}'을 생성했습니다.")
            else:
                logger.info(f"버킷 '{self.bucket_name}'이 이미 존재합니다.")
        except S3Error as e:
            logger.error(f"버킷 확인/생성 중 오류: {e}")
            raise

    def upload_file(self, object_name: str, file_data: bytes, content_type: str = "application/octet-stream") -> bool:
        """
        파일을 MinIO에 업로드

        Args:
            object_name: MinIO 객체 이름 (경로 포함)
            file_data: 파일 바이너리 데이터
            content_type: 파일 MIME 타입

        Returns:
            bool: 업로드 성공 여부
        """
        try:
            file_stream = BytesIO(file_data)
            self.client.put_object(
                self.bucket_name,
                object_name,
                file_stream,
                length=len(file_data),
                content_type=content_type
            )
            logger.info(f"파일 '{object_name}'을 업로드했습니다.")
            return True
        except S3Error as e:
            logger.error(f"파일 업로드 중 오류: {e}")
            raise

    def upload_fileobj(self, object_name: str, fileobj, length: int, content_type: str = "application/octet-stream") -> bool:
        """
        파일 객체를 메모리에 올리지 않고 스트리밍으로 MinIO에 업로드

        Args:
            object_name: MinIO 객체 이름 (경로 포함)
            fileobj: 읽기 가능한 바이너리 파일 객체
            length: 전체 바이트 크기
            content_type: 파일 MIME 타입
        """
        try:
            self.client.put_object(
                self.bucket_name,
                object_name,
                fileobj,
                length=length,
                content_type=content_type
            )
            logger.info(f"파일 '{object_name}'을 업로드했습니다.")
            return True
        except S3Error as e:
            logger.error(f"파일 업로드 중 오류: {e}")
            raise

    def download_file(self, object_name: str) -> bytes:
        """
        MinIO에서 파일 다운로드

        Args:
            object_name: MinIO 객체 이름

        Returns:
            bytes: 파일 바이너리 데이터
        """
        try:
            response = self.client.get_object(self.bucket_name, object_name)
            data = response.read()
            response.close()
            response.release_conn()
            logger.info(f"파일 '{object_name}'을 다운로드했습니다.")
            return data
        except S3Error as e:
            logger.error(f"파일 다운로드 중 오류: {e}")
            raise

    def delete_file(self, object_name: str) -> bool:
        """
        MinIO에서 파일 삭제

        Args:
            object_name: MinIO 객체 이름

        Returns:
            bool: 삭제 성공 여부
        """
        try:
            self.client.remove_object(self.bucket_name, object_name)
            logger.info(f"파일 '{object_name}'을 삭제했습니다.")
            return True
        except S3Error as e:
            logger.error(f"파일 삭제 중 오류: {e}")
            raise

    def file_exists(self, object_name: str) -> bool:
        """
        파일이 존재하는지 확인

        Args:
            object_name: MinIO 객체 이름

        Returns:
            bool: 파일 존재 여부
        """
        try:
            self.client.stat_object(self.bucket_name, object_name)
            return True
        except S3Error:
            return False

    def get_presigned_url(self, object_name: str, expires_seconds: int = 3600) -> str:
        """
        파일에 대한 임시 다운로드 URL 생성

        Args:
            object_name: MinIO 객체 이름
            expires_seconds: URL 만료 시간 (초)

        Returns:
            str: 임시 URL
        """
        try:
            from datetime import timedelta
            url = self.client.presigned_get_object(
                self.bucket_name,
                object_name,
                expires=timedelta(seconds=expires_seconds)
            )
            logger.info(f"파일 '{object_name}'에 대한 임시 URL을 생성했습니다.")
            return url
        except S3Error as e:
            logger.error(f"임시 URL 생성 중 오류: {e}")
            raise


# 싱글톤 인스턴스
_minio_client = None


def get_minio_client() -> MinIOClient:
    """MinIO 클라이언트 인스턴스 반환 (싱글톤)"""
    global _minio_client
    if _minio_client is None:
        _minio_client = MinIOClient()
    return _minio_client