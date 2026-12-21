# PC98 Dither

Windows x64용 로컬 디더링 편집기. 계정, AI 모델, GPU, ComfyUI, 별도 Pixel Studio 설치가 필요 없습니다.

1. 압축을 짧고 쓰기 가능한 경로에 풉니다. 폴더 안 파일은 함께 유지하세요.
2. [Node.js LTS](https://nodejs.org/)와 [Python 3.12 x64](https://www.python.org/downloads/windows/)를 설치합니다. Python Launcher를 포함하세요. [uv](https://docs.astral.sh/uv/)가 있으면 Python 설치를 대신 처리합니다.
3. Run.cmd를 실행합니다. 처음 한 번 인터넷을 통해 CPU용 PyTorch 등 패키지를 폴더 안 .venv에 설치합니다. 설치 공간 수 GB를 확보하세요.
4. 브라우저에서 프리셋을 고르고 원화를 엽니다. 자동으로 열리지 않으면 터미널에 표시된 주소를 이용하세요. 설정 변경 후 필요하면 다시 계산을 누릅니다.
5. PNG와 필요한 영역 JSON을 내려받습니다. 재계산·새로고침 전에 편집 내용을 저장하세요. 종료는 실행 창에서 Ctrl+C입니다.

처리는 이 컴퓨터의 127.0.0.1에서 수행합니다. 외부 서버에 원화를 보내지 않습니다. 캐릭터는 R0·480×640 이내·최대 16색, 배경은 Lanczos·640×400·D 10색·Pixelglade C가 기본입니다. 두 프리셋 모두 RGB444입니다. 캐릭터 24가지 선택지에는 단색 감색 대조군도 포함됩니다.

## Codex에서 쓰기

선택 사항입니다. 이 폴더 전체를 사용자 홈의 .codex/skills/pc98-dither 로 복사한 뒤 새 세션에서 $pc98-dither 를 호출합니다. SKILL.md 바로 옆에 Run.cmd가 있어야 합니다. 웹만 이용한다면 스킬 설치는 생략하세요.

## 포함한 구성 요소

- 프로젝트의 디더링 전용 웹과 Python 처리 코드, Pixel Studio의 축소와 패턴 모듈 발췌. 독립 실행용으로 경로·입출력과 예제 의존성을 정리했습니다.
- PixelOE의 CPU 모듈과 Legacy 모듈. 각 라이선스는 vendor/pixeloe/modern 및 vendor/legacy에 있습니다.
- Pixel Snapper의 Windows grid-access.exe 및 MIT 라이선스는 vendor/pixel-snapper에 있습니다.
- Pixelglade의 원본 브러시 데이터와 안내, GPL 3 전문은 vendor/pixelglade에 있습니다. 브러시 파일을 Aseprite에 복사할 필요는 없습니다.
- ImageMagick의 임계값 데이터와 라이선스는 vendor/im에 있습니다.

학습·평가 서버, 마법사 예제, 생성물, 모델, 사용자 설정, 가상환경은 제외했습니다.

## 셀 채색실
첫 화면 상단의 셀 채색실을 열고 원화 또는 작업 JSON을 선택하세요. 독립된 캐릭터 편집기로, 원화에서 자동 F를 계산합니다. 얼굴 보호 표시를 확인한 후 영역과 허용 밑색을 고르고 붓으로 명암을 더합니다. PNG와 레이어가 포함된 작업 JSON을 각각 저장하세요.
AI 에이전트도 같은 results/cel-lab/brush.js를 사용합니다. 원화와 F를 보고 그림별로 보호 범위와 색 번호를 확인하세요. 기존 레이어를 유지하며 ink.layer로 획을 추가하고 별도 JSON으로 저장합니다. 내장 밑그림이 있는 작업은 다음 명령으로 재생합니다.

`node scripts/cel_paint.cjs work.json output.png`

faceChanges, changed, colors와 실제 얼굴 확대를 확인하세요. AI 서비스는 내장하지 않습니다.
