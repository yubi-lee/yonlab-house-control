# Cloudflare Tunnel: `demo.yonlab.ai`

이 문서는 YOnLab House Control MVP를 기존 `www.yonlab.ai`와 분리된 시연 주소로 공개하기 위한 Windows 절차입니다.

## 구성 목표

```text
https://demo.yonlab.ai
        ↓ Cloudflare Tunnel
http://127.0.0.1:8080
        ↓
YOnLab House Control MVP
```

이 방식은 공유기 포트포워딩이나 인바운드 방화벽 개방이 필요하지 않습니다. Cloudflare Tunnel은 Windows PC에서 Cloudflare로 아웃바운드 연결을 만들고, Cloudflare의 Published application route가 공개 호스트명을 로컬 서비스로 전달합니다.

## 1. MVP 실행

PowerShell에서 이 폴더로 이동한 뒤 실행합니다.

```powershell
Set-Location D:\Views\yonlab-house-control
.\scripts\start_demo.ps1
```

현재 프로젝트를 다른 경로에 복사했다면 해당 경로에서 같은 명령을 실행합니다. 로컬 확인:

```powershell
Invoke-RestMethod http://127.0.0.1:8080/api/health
```

정상 응답에는 `status: ok`가 포함되어야 합니다.

## 2. Cloudflare에서 Tunnel 생성

1. Cloudflare Dashboard에 로그인합니다.
2. `Networking` → `Tunnels`로 이동합니다.
3. `Create a tunnel`을 선택합니다.
4. Tunnel 이름을 `house-control-demo`로 입력합니다.
5. 환경에서 `Windows`와 실제 PC의 아키텍처를 선택합니다.
6. Cloudflare가 표시하는 Windows 설치 명령을 복사하여 해당 PC의 관리자 PowerShell 또는 관리자 명령 프롬프트에서 실행합니다.
7. Cloudflare Dashboard에서 Connector가 `Healthy`가 될 때까지 기다립니다.

설치 명령에는 Tunnel 비밀 토큰이 포함될 수 있습니다. 그 명령을 ChatGPT 대화, Git 저장소, 프로젝트 파일, 화면 캡처에 붙여 넣지 마십시오. 설치가 완료되면 토큰은 Windows 서비스 설정으로만 관리합니다.

Cloudflare는 Windows용 `cloudflared` 실행 파일과 MSI를 공식 다운로드로 제공합니다. Windows에서는 자동 업데이트가 되지 않으므로 필요 시 공식 배포본으로 수동 업데이트해야 합니다. [공식 다운로드 안내](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/)

## 3. Published application route 추가

Tunnel 상세 화면의 `Routes`에서 `Add route` → `Published application`을 선택하고 다음 값을 입력합니다.

| 항목 | 값 |
|---|---|
| Subdomain | `demo` |
| Domain | `yonlab.ai` |
| Service type | `HTTP` |
| Service URL | `http://127.0.0.1:8080` |

주의: `www.yonlab.ai`의 기존 DNS 또는 호스팅 설정은 수정하지 않습니다.

Cloudflare 문서상 Published application route는 공개 호스트명을 로컬 서비스 URL로 매핑하는 방식이며, Tunnel을 만들었다고 자동으로 애플리케이션이 공개되는 것은 아니므로 이 route를 별도로 추가해야 합니다. [Published applications](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/routing-to-tunnel/), [Dashboard Tunnel 생성](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/)

## 4. 공개 URL 검증

먼저 로컬 상태를 확인합니다.

```powershell
Invoke-RestMethod http://127.0.0.1:8080/api/health
```

그 다음 공개 상태를 확인합니다.

```powershell
Invoke-RestMethod https://demo.yonlab.ai/api/health
Start-Process https://demo.yonlab.ai/
```

확인 기준:

- `/api/health`가 JSON으로 `status: ok`를 반환합니다.
- `/`에서 통합 대시보드가 표시됩니다.
- 사용자 PC가 아닌 별도 브라우저에서도 동일하게 접속됩니다.
- `https://www.yonlab.ai/`는 기존 회사 사이트로 계속 열립니다.

## 5. 종료

화면 캡처가 끝나면 MVP를 종료합니다.

```powershell
.\scripts\stop_demo.ps1
```

Dashboard-managed Tunnel Windows 서비스는 계속 연결 상태일 수 있습니다. 이후 공개 URL을 닫으려면 Cloudflare Dashboard에서 해당 Published application route를 삭제하거나 Tunnel을 일시 중지합니다. Tunnel 서비스 설치 자체를 제거할 필요는 없지만, 이 데모를 당분간 사용하지 않는다면 서비스 중지를 검토합니다.

## 현재 공개 시 주의사항

- 이 MVP의 역할 선택은 실제 사용자 인증이나 운영 IAM이 아닙니다.
- 외부 PMS, CMS, MQTT broker, 실제 도어락, 결제, 위치정보, 운영 DB를 연결하지 않습니다.
- 화면의 AI 응답과 장치 상태는 결정적 시연 데이터입니다.
- 실제 고객 데이터나 비밀정보를 SQLite에 넣지 않습니다.
- 지속 운영이 필요해지면 Cloudflare Access, 실제 인증·권한, PostgreSQL, 백업, 감사로그, 운영 모니터링을 별도 설계해야 합니다.

## 오류별 점검

| 증상 | 우선 확인 |
|---|---|
| `127.0.0.1:8080` 접속 실패 | MVP가 실행 중인지, 포트가 8080인지 확인 |
| Cloudflare Tunnel `Inactive` | Windows `cloudflared` 서비스와 Dashboard 설치 명령 실행 여부 확인 |
| 공개 URL `404` | Published application hostname이 정확히 `demo.yonlab.ai`인지 확인 |
| 공개 URL의 Cloudflare origin 오류 | 로컬 MVP와 Tunnel Connector가 모두 실행 중인지 확인 |
| 기존 회사 사이트가 이상함 | `www` DNS를 건드리지 않았는지 확인하고 `demo` route만 점검 |
