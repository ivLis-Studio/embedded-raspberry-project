# Four Frame 포토부스

라즈베리파이 4로 만든 네 컷 사진 부스. 사람이 감지되면 검은 화면에서 환영 화면으로 바뀐다. 프레임과 색을 고르고 여섯 장을 찍는다. 네 장을 고른 순서로 배치하고 같은 필터를 적용한 뒤 QR로 받는다.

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
cp ~/pi4-native/libcctv.so .
sudo docker load -i four-frame-pi4.tar.gz
bash run-on-pi.sh
```

Tailscale 연결 후 `http://100.64.3.1:8080` 접속. 폰도 같은 Tailscale 네트워크에 연결한다. 사진은 파이의 `~/four-frame/data/photos/`에 저장된다. 부저가 없으면 `bash run-on-pi.sh --buzzer off`로 실행한다.

카메라 확인은 `bash run-on-pi.sh --test-page`로 실행하고 `http://100.64.3.1:8080/test`에 접속한다. 인식 중인 영상, 물체 이름과 신뢰도를 볼 수 있다.

같은 Wi-Fi에서 보려면 `bash run-on-pi.sh --lan 10.25.127.16 --test-page`로 실행한다. 주소는 `http://10.25.127.16/`, 카메라 확인은 `http://10.25.127.16/test`다.

왼쪽 버튼은 이전, 오른쪽 버튼은 다음으로 이동한다. 두 버튼을 0.3초 안에 누르면 확인이다. 사진 네 장을 고르면 필터로 넘어가고, 필터를 확인하면 결과가 나온다. 결과는 15초 뒤 닫힌다. 2×2는 세로 3:4, 1×4는 가로 4:3으로 찍는다. 세로 촬영에서는 미리보기의 밝은 가운데만 저장된다.

## 배선 메모

| 부품 | BCM | 물리 핀 |
| --- | --- | --- |
| 1번 왼쪽 / 2번 오른쪽 | 17 / 27 | 11 / 13 |
| LED / 부저 모듈 IN | 22 / 18 | 15 / 12 |

LED는 330Ω 직렬 저항, 두 버튼의 반대쪽은 GND(물리 6). 웹캠은 USB. 부저 모듈을 쓸 때는 전원과 GND를 모듈 표기에 맞춘다.
