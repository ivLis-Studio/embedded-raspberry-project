# Four Frame 포토부스

라즈베리파이 4로 만든 네 컷 사진 부스. 센서가 접근을 감지하면 버튼으로 프레임을 고르고 촬영한다. 네 컷을 합쳐 QR로 받는다.

## 맥에서 빌드해서 파이로 보내기

```bash
colima start mep-cctv --activate=false
DOCKER_CONTEXT=colima-mep-cctv ./deploy/build.sh
ssh user@100.64.3.1 'mkdir -p ~/four-frame'
scp output/four-frame-pi4.tar.gz deploy/run-on-pi.sh user@100.64.3.1:~/four-frame/
```

## 파이에서 실행

```bash
cd ~/four-frame
sudo docker load -i four-frame-pi4.tar.gz
bash run-on-pi.sh
```

Tailscale 연결 후 `http://100.64.3.1:8080` 접속. 폰도 같은 Tailscale 네트워크에 연결한다. 사진은 파이의 `~/four-frame/data/photos/`에 저장된다. 부저가 없으면 `bash run-on-pi.sh --buzzer off`로 실행한다.

## 배선 메모

| 부품 | BCM | 물리 핀 |
| --- | --- | --- |
| HC-SR04 TRIG / ECHO | 23 / 24 | 16 / 18 |
| 프레임 / 촬영 버튼 | 17 / 27 | 11 / 13 |
| LED / 부저 모듈 IN | 22 / 18 | 15 / 12 |

HC-SR04는 5V와 GND에 연결. ECHO는 **330Ω → GPIO24 접점 → 470Ω → GND**로 분압한다. LED는 330Ω 직렬 저항, 두 버튼의 반대쪽은 GND. 웹캠은 USB.
