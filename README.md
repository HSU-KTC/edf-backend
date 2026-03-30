# EDF Backend

EDF 파일을 저장하고 관리하는 FastAPI 백엔드 서버입니다.

## 기능

- **파일 업로드**: EDF 파일을 MinIO에 업로드 및 메타데이터 MariaDB 저장
- **파일 목록 조회**: 저장된 EDF 파일 목록 조회
- **파일 다운로드**: MinIO에서 EDF 파일 다운로드
- **메타데이터 추출**: EDF 파일의 헤더 정보 자동 추출 및 저장

## 기술 스택

- **FastAPI**: Python 웹 프레임워크
- **MariaDB**: 메타데이터 저장 (Docker)
- **MinIO**: S3 호환 파일 스토리지 (Docker)
- **SQLAlchemy**: ORM
- **pyedflib**: EDF 파일 파싱

## 설치 방법

### 1. Python 패키지 설치

```bash
pip install -r requirements.txt
```

### 2. Docker 환경 구성 (MariaDB + MinIO)

```bash
# 컨테이너 시작
docker-compose up -d

# 상태 확인
docker-compose ps
```

## 실행 방법

### 1. Docker 컨테이너 시작

```bash
docker-compose up -d
```

### 2. FastAPI 서버 실행

```bash
python main.py
```

또는

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8001
```

### 접속 주소

| 서비스 | URL | 비고 |
|--------|-----|------|
| API 서버 | http://localhost:8001 | |
| Swagger 문서 | http://localhost:8001/docs | |
| ReDoc 문서 | http://localhost:8001/redoc | |
| MinIO Console | http://localhost:9001 | minioadmin / minioadmin |

## Docker 명령어

```bash
# 시작
docker-compose up -d

# 중지
docker-compose down

# 로그 확인
docker-compose logs -f

# MariaDB 접속
docker exec -it ktc-mariadb mysql -uroot -prootpassword ktc

# 데이터 포함 완전 삭제
docker-compose down -v
```

## 환경 변수 (.env)

```env
# MariaDB 설정
DB_HOST=127.0.0.1
DB_PORT=6000
DB_USER=root
DB_PASSWORD=rootpassword
DB_NAME=ktc

# MinIO 설정
MINIO_ENDPOINT=localhost:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin
MINIO_BUCKET_NAME=edf-files
MINIO_SECURE=False
```

## API 엔드포인트

### 1. EDF 단독 업로드
```
POST /upload-edf
Content-Type: multipart/form-data

파라미터:
- file: EDF 파일

응답:
{
  "message": "EDF 파일이 성공적으로 업로드되었습니다.",
  "file_id": 1,
  "filename": "example.edf"
}
```

### 2. 파일 업로드 (EDF + XML 동시)
```
POST /upload
Content-Type: multipart/form-data

파라미터:
- edf_file: EDF 파일
- annotation_file: XML 어노테이션 파일

응답:
{
  "message": "EDF/XML 파일이 성공적으로 업로드되었습니다.",
  "file_id": 1,
  "filename": "example.edf",
  "annotation_id": 10,
  "annotation_filename": "example.xml"
}
```

### 3. 어노테이션 단독 업로드 (XML)
```
POST /upload-annotation
Content-Type: multipart/form-data

파라미터:
- file: XML 어노테이션 파일
- edf_file_id: (선택) 연결할 EDF 파일 ID
```

### 3. 파일 목록 조회
```
GET /files?skip=0&limit=100

응답:
{
  "total": 10,
  "files": [
    {
      "id": 1,
      "filename": "uuid_example.edf",
      "original_filename": "example.edf",
      "file_size": 1024000,
      "upload_date": "2026-01-19T12:00:00",
      "patient_id": "Patient001",
      "recording_date": "2026-01-19",
      "start_time": "10:00:00",
      "duration": "3600 seconds",
      "num_signals": 16,
      "signal_labels": "[\"EEG Fp1\", \"EEG Fp2\", ...]"
    }
  ]
}
```

### 4. 파일 메타데이터 조회
```
GET /files/{file_id}
```

### 5. 파일 다운로드
```
GET /download/{file_id}

응답: EDF 파일 (바이너리)
```

### 6. 파일 삭제
```
DELETE /files/{file_id}

응답:
{
  "message": "파일이 성공적으로 삭제되었습니다.",
  "file_id": 1
}
```

## 프로젝트 구조

```
edf-backend/
├── main.py              # FastAPI 메인 애플리케이션
├── database.py          # MariaDB 모델 및 설정
├── minio_client.py      # MinIO 클라이언트
├── config.py            # 환경 설정
├── schemas.py           # Pydantic 스키마
├── edf_utils.py         # EDF 파일 처리 유틸리티
├── docker-compose.yml   # Docker 구성 (MariaDB + MinIO)
├── requirements.txt     # Python 의존성
├── .env                 # 환경 변수
└── README.md
```

## 데이터베이스 스키마

### edf_files 테이블

| 컬럼 | 타입 | 설명 |
|------|------|------|
| id | INT | 기본 키 |
| filename | VARCHAR(255) | 저장된 파일명 (UUID 포함) |
| original_filename | VARCHAR(255) | 원본 파일명 |
| file_size | INT | 파일 크기 (바이트) |
| upload_date | DATETIME | 업로드 시간 |
| minio_object_name | VARCHAR(500) | MinIO 객체 경로 |
| patient_id | VARCHAR(255) | 환자 ID |
| recording_date | VARCHAR(50) | 기록 날짜 |
| start_time | VARCHAR(50) | 기록 시작 시간 |
| duration | VARCHAR(100) | 기록 지속 시간 |
| num_signals | INT | 신호 개수 |
| signal_labels | TEXT | 신호 레이블 (JSON) |

## 주의사항

- 프로덕션 환경에서는 CORS 설정을 구체적인 도메인으로 제한하세요.
- 프로덕션 환경에서는 강력한 비밀번호를 사용하세요.
- MinIO Console 기본 계정(minioadmin)은 운영 환경에서 변경하세요.
