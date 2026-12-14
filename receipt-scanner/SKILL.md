---
name: receipt-scanner
description: Transform receipt and invoice smartphone photos into clean, flat document scans (PNG/JPG/PDF). Removes desk backgrounds and shadows while preserving 100% of original text, numbers, pen markings, and signatures without distortion or AI hallucinations. Use when asked for "영수증 스캔", "스캔본 변형", "영수증 보정", "receipt scan", "문서 스캔", or "영수증 사진 스캔본으로 변환".
---

# Receipt Scanner (영수증 문서 스캔 & 그림자 제거)

스마트폰이나 카메라로 촬영한 영수증/매출전표/간이영수증 사진을 **원본 텍스트 및 서명 왜곡 없이** 깨끗한 고해상도 평판 스캔본(PNG/JPG) 및 결재 첨부용 A4 PDF/통합부착지로 변환하는 전문 스킬입니다.

## 핵심 원칙 (Fable 5 및 법적 증빙 보존)

1. **텍스트 무변형 보존 (No AI Hallucination)**
   - 생성형 AI(Diffusion/Inpainting 모델)로 글자나 숫자를 다시 쓰지 않습니다.
   - 원본 이미지의 활자, 바코드, 승인번호, 볼펜 손글씨 메모, 서명 픽셀 데이터를 그대로 보존합니다.
2. **배경 분할 및 그림자 완벽 제거 (Shadow Removal)**
   - 고속 국소 조명 정규화(Local Illumination Division) 알고리즘을 적용하여 책상 배경, 손가락 그림자, 주름 음영을 자동으로 제거하고 순백색(255) 평판 배경으로 보정합니다.
3. **손쉬운 포터블 이식성 (Portability)**
   - 본 스킬 디렉토리(`receipt-scanner`)를 그대로 다른 PC의 `.codex/skills/` 또는 `.agents/skills/`로 복사하면 즉시 사용 가능합니다.
   - 표준 Python 라이브러리(`opencv-python`, `numpy`, `Pillow`, `PyMuPDF`)만으로 초고속(장당 1~2초) 실행됩니다.

---

## 의존성 패키지 (Dependencies)

- Python 3.8+
- `opencv-python` (`cv2`)
- `numpy`
- `Pillow` (`PIL`)
- `PyMuPDF` (`fitz`, 선택사항: PDF 일괄 병합용)

설치 명령:
```bash
python -m pip install opencv-python numpy Pillow PyMuPDF
```

---

## 제공 스크립트 (`scripts/scan_receipt.py`)

### 1. 기본 사용법 (CLI)

단일 또는 여러 장의 영수증 사진을 개별 PNG 스캔본으로 변환:
```bash
python -X utf8 "scripts/scan_receipt.py" "C:/path/to/receipt.jpg" --format png
```

와일드카드 패턴으로 폴더 내 영수증 일괄 변환 및 결재용 A4 PDF / 4종 통합부착지 PNG 동시 생성:
```bash
python -X utf8 "scripts/scan_receipt.py" "C:/path/to/KakaoTalk_*.jpg" --format png --pdf --sheet
```

### 2. 옵션 상세

| 옵션 | 기본값 | 설명 |
|---|---|---|
| `inputs` | (필수) | 처리할 영수증 이미지 경로 (복수 경로 또는 따옴표로 감싼 와일드카드 지원) |
| `--outdir` | 원본 폴더 | 결과 파일이 저장될 디렉토리 경로 |
| `--format` | `png` | 출력 이미지 포맷 (`png` 또는 `jpg`) |
| `--pdf` | 플래그 | 모든 영수증을 페이지별 A4 규격(300 DPI)으로 정렬한 통합 PDF 생성 |
| `--sheet` | 플래그 | 영수증들을 1장의 A4 용지에 2x2 격자로 배치한 지출결의서 통합부착지 PNG 생성 |

---

## 내부 핵심 알고리즘 구조

```
[스마트폰 촬영 원본]
       │
       ▼
1. 국소 표준편차(High-pass Variance) 기반 영수증 용지 자동 검출 & 여백 크롭
       │
       ▼
2. 잉크 마스크 추출 및 배경 인페인팅을 통한 순수 조명 맵(Illumination Map) 추정
       │
       ▼
3. 풀해상도 나눗셈 정규화 (Division Normalization) ───▶ 촬영 그림자·주름 제거
       │
       ▼
4. Lab 색공간 레벨 스트레칭 ───▶ 종이 바탕은 순백색(255), 글자/서명 잉크색상 완벽 보존
       │
       ▼
5. 40px 안전 백색 마진 부여 및 무손실 PNG / A4 PDF 저장
```

---

## 다른 컴퓨터로 이식하는 방법 (Porting Guide)

다른 PC나 새 환경으로 이 스킬을 옮기려면:

1. **폴더 복사**:
   - 현재 폴더: `~/.codex/skills/receipt-scanner`
   - 대상 PC의 `~/.codex/skills/` 또는 `~/.agents/skills/` 폴더 안으로 `receipt-scanner` 폴더를 복사합니다.
2. **파이썬 환경 확인**:
   - `python -m pip install opencv-python numpy Pillow PyMuPDF`
3. **실행 확인**:
   - Codex에게 *"이 영수증 사진 스캔본으로 변환해줘"* 또는 *"영수증 스캔해줘"*라고 요청하면 본 스킬이 자동 라우팅되어 고속 처리합니다.
