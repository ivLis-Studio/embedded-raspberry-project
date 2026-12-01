# Four Frame 포토부스

임베디드 수업 Raspberry Pi 프로젝트입니다. 초음파 센서가 접근을 감지하면 USB 웹캠 미리보기가 열립니다. 버튼으로 프레임을 고르고 촬영하면, 각 컷마다 3초의 카운트다운을 거쳐 네 장을 찍습니다. 라즈베리파이에서 4컷 JPEG를 합성하고 웹페이지에서 다운로드합니다.

## 라즈베리파이에서 실행

Raspberry Pi 4와 Raspberry Pi OS 또는 Debian 계열 Linux를 사용합니다. 전원을 끈 상태에서 아래 표대로 배선하고 USB 웹캠을 연결합니다. 전원을 켜고 파이 터미널에서 실행합니다.

```bash
git clone https://github.com/ivLis-Studio/embedded-raspberry-project.git
cd embedded-raspberry-project
./setup.sh
./run.sh
```

파이 브라우저에서 `http://127.0.0.1:8080`을 엽니다. 실제 USB 웹캠과 GPIO를 사용합니다. 부저가 아직 없다면 `./run.sh --buzzer off`로 시작할 수 있습니다.

Mac이나 휴대폰에서 열고 QR을 사용하려면 신뢰하는 동일 네트워크에서 실행합니다.

```bash
./run.sh --host 0.0.0.0
```

파이의 IP 주소는 `hostname -I`로 확인하고, Mac 브라우저에서 `http://파이_IP:8080`을 엽니다. 사진이 완성되면 그 결과에 연결되는 QR이 나옵니다. 키오스크 브라우저를 파이의 로컬 주소로 열고 휴대폰에서 받을 때는 `--public-url http://파이_IP:8080`도 함께 지정합니다. 사진 링크는 QR 표시가 끝난 뒤에도 파일이 저장되어 있는 동안 유효합니다. 인터넷 포트 포워딩 없이 시연에 사용할 로컬 네트워크에서 실행합니다.

## 배선

GPIO는 **BCM 번호**, 물리 핀은 40핀 헤더의 실제 번호입니다.

| 부품 | 부품 쪽 연결 | 파이 BCM | 물리 핀 |
| --- | --- | --- | --- |
| HC-SR04 | VCC | 5V | 2 |
| HC-SR04 | GND | GND | 6 |
| HC-SR04 | TRIG | 23 | 16 |
| HC-SR04 | ECHO 분압 접점 | 24 | 18 |
| 버튼 1 | 한쪽은 GPIO, 반대쪽은 GND | 17 | 11 |
| 버튼 2 | 한쪽은 GPIO, 반대쪽은 GND | 27 | 13 |
| LED | 애노드는 330Ω 직렬 저항을 거쳐 GPIO, 캐소드는 GND | 22 | 15 |
| 부저 모듈 | IN은 GPIO, 모듈 GND는 공통 GND | 18 | 12 |
| USB 웹캠 | USB 케이블 | USB 포트 | — |

HC-SR04의 ECHO를 바로 GPIO에 꽂지 마세요. 아래 연결은 5V ECHO를 약 3V로 낮춥니다. 모든 GND는 공통으로 연결합니다. [GPIO Zero 거리 센서 배선](https://gpiozero.readthedocs.io/en/rtd/api_input.html#distancesensor)

```text
HC-SR04 ECHO ── 330Ω ──●── BCM 24 (물리 18)
                      │
                     470Ω
                      │
                     GND
```

부저는 **3.3V GPIO 입력을 지원하는 능동 부저 모듈** 기준입니다. VCC는 모듈에 표시된 전원 규격에 맞춥니다. LOW에서 소리가 나는 모듈은 `--buzzer active-low`를 붙입니다. 전류가 필요한 부저 소자는 GPIO에 직접 구동하지 않고 규격에 맞는 드라이버를 사용합니다.

## 조작과 점검

- 약 95cm 안에 들어오면 촬영 준비가 됩니다. 거리가 표시되지 않으면 버튼 2로 준비 상태에 들어갈 수 있습니다.
- 버튼 1로 크림 컬러와 모노 흑백을 바꿉니다. 버튼 2로 촬영하거나 결과 화면에서 다시 찍습니다.
- 촬영 중 버튼을 연달아 눌러도 새 세션을 시작하지 않습니다. 결과 화면은 기본 45초 뒤 대기로 돌아갑니다.
- USB 카메라를 자동으로 찾습니다. 여러 대를 꽂았을 때는 `v4l2-ctl --list-devices`로 확인하고 `./run.sh --camera /dev/video1`처럼 지정합니다. 카메라를 거꾸로 설치했다면 `--rotate-180`을 붙입니다.
- 웹캠만 확인할 때는 `./run.sh --no-gpio`를 실행합니다. 실물 웹캠으로 촬영하고 화면의 버튼으로 조작합니다.
- GPIO 또는 카메라 접근 권한이 없으면 `id`, `ls -l /dev/gpiochip* /dev/video*`로 실행 계정의 장치 권한을 확인하세요. 카메라를 사용 중인 다른 프로그램은 먼저 종료합니다.

사진은 `data/photos/`에 저장합니다. 촬영 사진과 센서 로그는 로컬에 보관하고 Git에서 제외합니다.

## 선택 기능

- `./run.sh --log-distance`로 거리와 시간을 `data/distance.csv`에 초당 최대 한 번 기록합니다. `/distance`에서 이번 실행의 최근 60개 측정값을 봅니다. 빈 막대는 유효한 반사 신호가 없던 샘플입니다.
- `./run.sh --gallery`로 `/gallery`에서 최근 사진 24장까지 봅니다. 사진 전체를 시연 네트워크에서 볼 수 있으므로 공유가 필요한 경우에만 켭니다.
- 두 옵션은 `./run.sh --log-distance --gallery`처럼 같이 사용할 수 있습니다.

## 부팅 시 자동 실행

홈 디렉터리의 `embedded-raspberry-project`에 복제하고 `./setup.sh`를 먼저 실행합니다. 실행 위치를 바꿨다면 서비스의 `WorkingDirectory`와 `ExecStart`도 바꿉니다. LAN에서 쓸 경우 서비스의 `ExecStart` 끝에 `--host 0.0.0.0`을 추가합니다.

```bash
install -Dm644 deploy/four-frame.service ~/.config/systemd/user/four-frame.service
loginctl enable-linger "$(id -un)"
systemctl --user daemon-reload
systemctl --user enable --now four-frame.service
systemctl --user status four-frame.service
```
