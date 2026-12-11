# Photo2.5D

사진 한 장의 깊이를 추정하고, 브라우저에서 시점을 조금씩 움직이며 감상하는 **로컬 2.5D 사진 뷰어**입니다.

Depth Anything V2 Small과 Three.js를 연결하고, 선택적으로 3D Photo Inpainting 배경 보완을 적용합니다. 기존 오픈소스를 활용한 프로젝트이며 새로운 AI 모델을 학습하거나 완전한 3D 물체를 복원한 결과물은 아닙니다.

## 주요 기능

- JPG·PNG·WEBP 사진 업로드와 CPU 깊이 추정
- 입체 보기·원본·깊이 지도 전환
- 마우스·터치·방향키 시점 이동, 자동 재생, 입체감·이동 범위 조절
- 배경 보완(Inpainting), 같은 시점의 전후 비교, 원본 표면 보호 켜기·끄기
- 전경 깊이 영역 확장 켜기·끄기와 반경 조절
- 표준·빠른 AI 보완, 간단 배경 보완, 진행 상태 및 작업 중단
- 현재 화면 PNG 저장, 보완 결과 PLY 저장

## 실행 환경

검증 환경은 **Windows + WSL Ubuntu 24.04, Python 3.12, CPU 추론**입니다. 화면을 표시하려면 WebGL을 지원하는 Chrome·Edge 등의 브라우저가 필요합니다. 외장 GPU, 유료 API와 Node.js는 앱 실행에 필요하지 않습니다.

AI 계산은 WSL의 Python 서버에서 수행하며 브라우저는 결과를 표시합니다. 브라우저 그래픽은 사용 가능한 내장 그래픽 등을 활용합니다.

## 설치

**WSL Ubuntu 터미널**에서 다음을 실행합니다.

```bash
git clone https://github.com/aisoftware20260217-hash/opensourcefinal.git
cd opensourcefinal
sudo apt update
sudo apt install -y git python3-venv
bash scripts/setup_wsl.sh --allow-mirror
```

설치 과정에서 Python 의존성, 고정 버전의 외부 코드, 사전 학습 가중치를 내려받고 기본 예제의 깊이를 생성합니다. 인터넷 연결과 여유 디스크 공간이 필요합니다. 대용량 모델 파일은 이 저장소에 직접 포함하지 않습니다.

`--allow-mirror`는 저자의 Inpainting 가중치 서버가 응답하지 않을 때 제3자 Hugging Face 미러를 사용하도록 허용합니다. 허용하지 않으려면 옵션 없이 실행하세요. 설치 프로그램은 미러의 리비전과 SHA-256을 기록·검증하며, 공식 서버 파일과의 동일성을 별도로 보증하지는 않습니다.

설치 기록은 `reports/assets.json`, `reports/inpainting-weights.json`에 생성됩니다. 다운로드 오류가 나면 연결을 확인한 후 같은 설치 명령을 다시 실행하세요.

## 실행

저장소 폴더에서 실행합니다.

```bash
~/.venvs/photo3d-cpu/bin/python -m photo3d.server --port 8765
```

브라우저에서 **http://127.0.0.1:8765** 를 엽니다. 종료할 때는 서버 터미널에서 `Ctrl+C`를 누릅니다.

Windows PowerShell에서는 설치 완료 후 다음으로 실행할 수도 있습니다.

```powershell
powershell -ExecutionPolicy Bypass -File .\start-viewer.ps1
```

이 실행기는 WSL 배포판 이름 `Ubuntu-24.04`를 사용합니다. 다른 이름으로 설치했다면 Ubuntu 터미널의 실행 명령을 사용하세요.

`127.0.0.1`은 실행하는 사람 자신의 PC입니다. GitHub에 코드를 올렸다고 공개 웹사이트가 실행되는 것은 아닙니다. 각 사용자가 설치 후 자신의 서버를 시작해야 합니다. 사진과 결과는 로컬 `outputs/` 폴더에 저장됩니다.

## 사용 방법

1. 기본 예제를 보거나 **사진 열기**로 자신의 사진을 업로드합니다.
2. 입체감과 이동 범위를 조절하고 마우스·터치·방향키로 감상합니다.
3. 필요한 경우 **배경 보완 · Inpainting → 보완하기**를 누릅니다.
4. 보완 전후를 같은 시점에서 비교하고, 원본 표면 보호를 전환해 봅니다.
5. 기본 사진의 경계 늘어짐은 **추가 설정 → 전경 깊이 영역 확장**으로 비교합니다.
6. 원하는 화면은 PNG로, 보완된 표면은 PLY로 저장합니다.

깊이 분석의 표준 `392`는 모델 입력의 기준 크기입니다. 원본 이미지 저장 크기나 Inpainting 보완 폭을 뜻하지 않습니다. 전경 깊이 확장은 기본 사진 표면에만 적용되며 Inpainting 메시에는 중복 적용하지 않습니다.

## 보완 방식과 한계

| 기능 | 동작 및 주의점 |
| --- | --- |
| AI 배경 보완 | 깊이 경계를 기준으로 물체 뒤에 가려졌다고 추정되는 영역의 경계·깊이·색상을 생성합니다. 버튼으로 실행하며 화면의 늘어짐을 실시간 자동 감지하는 기능은 아닙니다. |
| 원본 표면 보호 | 원래 보이던 표면을 유지하고 보완층을 뒤에 둡니다. 얼굴 형태 손상을 줄일 수 있지만 기존 깊이 오류나 늘어짐도 남을 수 있습니다. |
| 전경 깊이 확장 | 경계 주변에 가까운 깊이를 확장합니다. 기본은 꺼짐, 반경은 격자 기준 2픽셀입니다. 너무 넓히면 테두리가 부풀 수 있습니다. |
| 간단 배경 보완 | AI 모델을 생략한 OpenCV 기반 대체 처리입니다. 학습 기반 Inpainting과 구분해 표시합니다. |

표준 AI 보완은 긴 변 320, 보완 폭 70, 참고 영역 140/70을 사용합니다. 보완 폭은 처리용 격자 기준입니다. 표준 처리가 300초를 넘으면 긴 변 224·보완 폭 40으로 최대 180초 재시도하고, 시간 초과가 계속되면 간단 보완으로 전환합니다. 사용자가 중단할 수도 있습니다.

사진에 따라 보완을 적용하지 않는 편이 더 자연스럽습니다. 머리카락·얇은 구조물·반사·투명 물체에서는 합성 흔적, 빈틈, 형태 손상이 남을 수 있습니다. 단일 사진에 없는 실제 배경을 정확히 복원한다고 보장하지 않습니다. 모든 사진에서의 품질 향상이나 다른 깊이 모델 대비 성능 우위를 입증한 것은 아닙니다. 다른 물리 PC의 최초 설치 전체 과정은 추가 검증이 필요합니다.

저장소에는 기본 예제 사진 한 장만 포함합니다. 개발 중 생성한 여러 예제의 깊이·메시·영상, 정적 데모 묶음, 발표 자료와 보고서는 포함하지 않습니다.

## 코드 구성

```text
opensourcefinal/
├── README.md
├── LICENSE
├── THIRD_PARTY_LICENSES.txt
├── assets/                     # 기본 사진과 저작권 표시
├── photo3d/                    # CPU 깊이 추정과 로컬 HTTP 서버
├── web/                        # 화면, 기하 처리, Three.js 모듈
├── scripts/                    # 설치와 Inpainting·메시 처리
├── tests/                      # 입력·서버·깊이·메시·카메라 검증
├── requirements-*.txt          # Python 의존성과 고정 버전
├── package.json                # 선택적 JavaScript 테스트
└── start-viewer.ps1             # Windows 실행기
```

외부 저장소 `vendor/`, 가중치 `checkpoints/`, 결과 `outputs/`, 설치 기록 `reports/`는 설치·실행할 때 생성되며 Git에 포함하지 않습니다.

## 검증

설치 후 Python 테스트:

```bash
~/.venvs/photo3d-inpaint/bin/python -m unittest discover -s tests -v
```

Node.js가 설치되어 있다면 추가로 기하·카메라 테스트:

```bash
npm test
```

## 사용한 오픈소스와 라이선스

자체 작성 코드는 [MIT License](LICENSE)입니다. 기존 모델·외부 코드·사진에는 각각의 이용 조건이 적용됩니다.

- [Depth Anything V2](https://github.com/DepthAnything/Depth-Anything-V2): 상대 깊이 추정. Small 코드·가중치는 Apache-2.0. 설치 시 코드 리비전과 가중치 SHA-256을 검증합니다.
- [Three.js 0.180.0](https://github.com/mrdoob/three.js): 브라우저 그래픽, MIT. 배포 모듈의 저작권 표시는 `web/vendor/THREE-LICENSE.txt`에 있습니다.
- [3D Photo Inpainting](https://github.com/vt-vl-lab/3d-photo-inpainting): 사전 학습된 경계·깊이·색상 보완 모델과 메시 생성 코드를 활용합니다. 원본 LICENSE에는 MIT와 함께 EdgeConnect의 비상업 조건이 포함되어 있으므로 전체 구성을 모두 MIT로 취급하지 않습니다. 고정 리비전의 원문을 [외부 라이선스](THIRD_PARTY_LICENSES.txt)에 보존했습니다.
- [Inpainting 가중치 미러](https://huggingface.co/camenduru/3d-photo-inpainting): 공식 호스트 실패 시 명시적으로 허용한 경우에만 사용합니다. 실제 다운로드 출처·리비전·해시는 설치 기록에 남깁니다.
- 기본 사진: Georges Biard의 [Leonardo DiCaprio, Cannes 2019](https://commons.wikimedia.org/wiki/File:Leonardo_Dicaprio_Cannes_2019.jpg), [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). 크기 조정한 사진 및 파생 결과에는 같은 조건이 적용됩니다. [사진 저작권 표시](assets/PHOTO-CREDITS.txt)를 확인하세요.
- [Tiefling](https://github.com/combatwombat/tiefling): 깊이 기반 사진 탐색 및 깊이 확장의 선행 사례입니다. 이 조합이나 깊이 확장을 최초 기술로 주장하지 않습니다.

설치되는 Python 패키지에도 개별 라이선스가 적용됩니다.
