# `demo.yonlab.ai` 연결 확인표

## Cloudflare Dashboard

- [ ] Zone `yonlab.ai`가 Cloudflare에 연결되어 있음
- [ ] Tunnel 이름이 `house-control-demo`임
- [ ] Windows Connector가 `Healthy`임
- [ ] Published application hostname이 `demo.yonlab.ai`임
- [ ] Service URL이 `http://127.0.0.1:8080`임
- [ ] `www.yonlab.ai` route/DNS는 변경하지 않음

## Windows origin

- [ ] `cloudflared --version` 실행 가능
- [ ] `http://127.0.0.1:8080/api/health`가 `status: ok` 반환
- [ ] `scripts/start_demo.ps1`가 loopback에만 바인딩함
- [ ] 실제 고객/운영 데이터가 없음
- [ ] Cloudflare token/credential 파일을 프로젝트 폴더에 복사하지 않음

## 외부 브라우저

- [ ] `https://demo.yonlab.ai/api/health` 응답 확인
- [ ] `https://demo.yonlab.ai/` 대시보드 확인
- [ ] 다른 브라우저 또는 Cloud Browser에서 확인
- [ ] `https://www.yonlab.ai/` 기존 사이트 확인
