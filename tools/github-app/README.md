# 에이전트별 GitHub App 도구

계정 소유자는 Claude Bot과 Codex Bot에 쓸 GitHub App을 각각 등록하고 설치 대상을 `binaryloader/autonomous-software-factory`로 한정한다. 이 도구는 GitHub App 등록과 설치 상태 확인, 저장소 자료 조회에 쓴다. 글과 작업 브랜치는 [게시 도구](../publish/README.md)로 올린다.

GitHub에 남는 Bot 이름으로는 어느 세션이 요청을 보냈는지 알 수 없다. 같은 macOS 계정으로 실행하는 동안에는 어느 세션이든 허용 목록을 고치고 두 키체인 항목을 읽을 수 있다. 이때 허용 목록과 실행마다 지정하는 Bot은 계정을 잘못 골라 요청을 보내는 실수만 막는다.

## 1. 실행 환경

macOS에서 Python 3 표준 라이브러리와 `/usr/bin/security`, `/usr/bin/openssl`을 사용한다. 게시 도구의 `push`와 `sync`, Git 관련 테스트는 `PATH`에서 `git`을 찾는다. 신뢰하는 실행 파일이 먼저 잡히는지 확인한다. 아래 예시는 저장소 루트에서 시작한다.

```sh
command -v git
tool=tools/github-app/asf_github_app.py
repo=/repos/binaryloader/autonomous-software-factory
```

### 1.1. 허용 목록 준비

기존에 GitHub App을 등록한 환경에도 `allowed.json`이 필요하다. 목록이 없으면 `register`와 `status`를 포함해 두 Bot의 요청을 모두 거절한다. 도구가 목록을 자동으로 만들지 않는다.

1. 실행 환경마다 설정 디렉터리를 확인한다. 기본 경로는 `~/.config/asf/github-apps`다. `ASF_CONFIG_DIR`을 지정했다면 그 디렉터리를 쓴다. 디렉터리가 없으면 먼저 만든다.
2. 계정 소유자가 해당 환경에서 쓸 Bot을 정하고 설정 디렉터리에 `allowed.json`을 UTF-8로 저장한다.
3. 설정 경로는 디렉터리여야 하고 `allowed.json`은 일반 파일이어야 한다. 도구는 이름 있는 파이프(FIFO)나 디렉터리를 목록으로 열지 않는다. 두 경로 모두 심볼릭 링크를 허용하지 않는다. 도구를 실행할 macOS 계정이 두 경로를 모두 소유해야 한다. 그룹이나 다른 계정에 쓰기 권한을 주지 않는다. 예를 들어 디렉터리는 `0700`, 파일은 `0600`으로 둔다.
4. 두 경로의 접근 제어 목록(ACL)을 확인한다. 허용 항목이 하나라도 있으면 대상 계정이나 권한의 종류와 관계없이 거절한다. 읽기만 허용한 항목도 마찬가지다. 거부 항목만 있으면 ACL 검사를 통과한다. 시스템에 ACL 조회 함수가 없거나 ACL을 읽는 중에 오류가 나면 거절한다.
5. [2.1절의 `status`](#21-status)로 허용한 Bot의 등록 상태를 확인한다.

두 Bot을 모두 허용하는 `allowed.json`의 예시다.

```json
{"version": 1, "bots": ["claude", "codex"]}
```

최상위 객체에는 `version`과 `bots`를 한 번씩만 쓴다. 값이 같아도 같은 키를 두 번 쓰면 목록 전체를 거절한다. `version`은 정수 `1`이다. `bots`는 비어 있지 않은 배열이다. Claude Bot은 `"claude"`, Codex Bot은 `"codex"`로 적는다. 다른 값과 중복은 허용하지 않는다.

`allowed.json`은 이 환경에서 쓸 수 있는 Bot을 제한한다. [게시 도구의 승인 후보](../publish/README.md#13-bot-식별과-승인-후보)는 `main`의 `config/bots.json`에 적힌 두 Bot이다. 예를 들어 Claude Bot만 허용한 환경에서도 `merge`는 Codex Bot의 승인을 확인한다.

### 1.2. 실행마다 맡은 Bot 지정

- 두 Bot을 허용하면 명령 앞에 `ASF_BOT=claude` 또는 `ASF_BOT=codex`를 붙인다. 값이 없거나 명령 인자와 다르면 중단한다. Python에서 호출할 때도 `ASF_BOT`과 `agent`가 일치해야 한다.
- 하나만 허용하면 목록에 있는 Bot으로만 실행할 수 있다. 예를 들어 `"bots": ["codex"]`이면 `ASF_BOT` 값과 관계없이 Codex Bot만 허용한다.

목록을 읽을 수 없거나 1.1절의 조건을 어기면 두 Bot을 모두 거절한다. 명령줄에서는 이유를 표준 오류에 쓰고 종료 코드 `1`로 끝난다.

허용하지 않은 Bot으로 `register()`, `status()`, `app_jwt()`, `installation_token()`, `api()`, `push_plan()`, `push()`를 호출하면 키체인 조회와 네트워크 요청 전에 `NotAllowed` 예외가 발생한다. `keychain_has()`, `keychain_load()`, `keychain_store()`, `keychain_delete()`를 직접 호출해도 `/usr/bin/security`를 실행하기 전에 같은 예외가 발생한다.

## 2. 명령

### 2.1. `status`

```sh
ASF_BOT=claude python3 "$tool" status claude
ASF_BOT=codex python3 "$tool" status codex
```

도구는 허용 목록을 검사한 뒤 로컬 등록 여부를 확인한다. GitHub App이 등록돼 있으면 키체인 항목을 확인한다. 키가 있으면 GitHub에 설치 상태를 조회한다. 설치된 경우 저장소 선택 방식과 설치 권한도 출력한다. [요청별 설치 토큰 권한](#26-요청별-설치-토큰-권한)은 이보다 좁다. `repository_selection`이 `selected`여도 선택한 저장소 수는 알 수 없다. GitHub 설치 설정에서 대상 목록을 확인한다.

### 2.2. `register`

계정 소유자가 새 GitHub App을 만들 때만 한 번에 하나씩 실행한다. 중복 등록 안내가 나오면 먼저 `status`로 상태를 확인한다. 다른 컴퓨터에서 로컬 설정이 보이지 않아도 기존 GitHub App을 가져오는 명령으로 사용하지 않는다.

```sh
ASF_BOT=claude python3 "$tool" register claude
ASF_BOT=codex python3 "$tool" register codex --no-browser --timeout 900
```

1. 도구가 `127.0.0.1`의 빈 포트에서 임시 서버를 열고 브라우저를 실행한다. `--port`로 포트를 지정할 수 있다. `--no-browser`를 쓰면 출력한 시작 주소를 같은 컴퓨터에서 연다.
2. 이름과 권한을 확인하고 GitHub App을 생성한다. 기본 이름은 `binaryloader-asf-claude`와 `binaryloader-asf-codex`다. `--name`으로 바꿀 수 있다.
3. 도구가 돌아온 요청의 `state`를 확인하고 코드를 교환한다. 키체인에 저장한 키로 서명해 GitHub에서 App ID를 확인한 뒤 공개 정보를 저장한다.
4. 설치 화면에서 이 저장소만 선택한다. 비공개 GitHub App이며 웹훅은 쓰지 않는다. Contents, Issues, Pull requests 쓰기와 Metadata 읽기를 요청한다.

`--timeout`은 기본 900초이며 30초부터 3,300초까지 지정한다. 콜백과 설치 확인에 같은 기한을 쓴다.

- 로컬 서버는 연결마다 최대 10초와 등록 기한 중 먼저 도달하는 시점에 연결을 끊는다. 기한이 지난 콜백은 거절한다. 유효한 콜백을 받지 못하면 등록에 실패한다.
- JWT에 서명한 뒤 남은 시간을 다시 확인한다. 기한이 지났으면 설치를 조회하지 않는다. 기한 전에 시작한 조회에서 설치를 확인하면 응답이 기한 뒤에 도착해도 인정한다.
- 조회 제한 시간은 기본값 30초와 남은 시간 중 짧은 쪽으로 정한다. 다음 조회까지 기다리는 시간도 남은 시간을 넘지 않는다.
- 등록 기한 때문에 조회 제한 시간이 30초보다 짧아진 상태에서 시간이 초과되면 설치를 확인하지 못한 것으로 처리한다. 기본 제한 시간 30초를 넘기면 시간 초과 오류를 낸다. 연결 거절과 응답 형식 오류는 남은 시간과 관계없이 오류로 처리한다.
- 설치 조회에서 HTTP 404는 설치를 찾지 못했다는 뜻이다. 그 밖의 GitHub 오류 응답은 오류로 처리한다.

GitHub App 등록은 끝났지만 설치를 확인하지 못했거나 모든 저장소에 설치했다면 종료 코드는 2다. 설치 설정을 확인한 뒤 `status`를 실행한다.

### 2.3. `api`

```sh
ASF_BOT=codex python3 "$tool" api codex GET "$repo/issues/101"
```

예시의 이슈 번호 `101`은 가상 값이다. 조회할 이슈 번호로 바꿔 실행한다. 명령줄의 `api`는 `GET`만 받는다. 저장소 API 경로를 지정하면 응답을 JSON으로 출력한다. 전체 URL과 저장소 밖 경로, 토큰과 키 등 일부 경로는 거부한다.

쓰기 요청에는 [게시 도구](../publish/README.md#24-그-밖의-쓰기-요청)를 쓴다. 이슈를 수정할 때는 게시 도구의 `call`에 저장소 접두사를 뺀 경로를 넘기고 `--dry-run`으로 먼저 검사한다. 등록 도구의 Python 함수 `api()`는 쓰기 요청도 처리하지만 명령줄에는 이 기능을 제공하지 않는다.

### 2.4. 게시 도구로 작업 브랜치 올리기

`push`와 `sync`는 게시 도구의 명령이다. [게시 도구의 규칙 파일](../publish/README.md#11-규칙-파일)을 준비한 뒤 저장소 루트에서 다음과 같이 검사한다.

```sh
branch=$(git branch --show-current)
ASF_BOT=claude python3 tools/publish/asf_publish.py push claude --branch "$branch" --repo-dir . --dry-run
```

`--dry-run`을 빼면 다시 검사한 뒤 전송한다. `--repo-dir`의 기본값은 현재 디렉터리다. 지정한 로컬 브랜치에서 커밋한 변경만 전송한다. 대상은 코드에 지정된 GitHub 저장소다. `main`과 `master`는 거부한다.

같은 이름의 원격 브랜치가 있으면 그 끝을 기준으로 삼는다. 새 브랜치라면 원격 `main`을 기준으로 삼는다. 기준에서 한 줄로 이어지는 단일 부모 커밋만 처리한다. 게시 도구는 검사한 기준 SHA와 커밋 목록을 등록 모듈의 `push()` 함수에 넘긴다. 이 함수는 두 값을 다시 계산해 전달받은 값과 대조한다. 다르면 첫 Git 객체를 보내기 전에 멈춘다.

보낼 커밋이 있고 계획 대조를 통과하면 `push()`는 호출자가 `before_send`로 넘긴 함수를 한 번 실행한다. 게시 도구는 이 함수에서 게시 시작을 기록한다. `--sync`를 지정했다면 기록을 쓰기 전에 현재 브랜치와 작업 트리, `origin` 주소를 다시 확인한다. 확인이나 저장에 실패하면 Git 객체를 보내지 않는다. 함수가 끝난 뒤 첫 객체를 보내기까지는 로컬 자료만 읽는다.

`push()`는 Git Data API로 파일과 트리를 만들고 로컬 해시와 대조한다. 커밋을 다시 만든 뒤 원격 브랜치를 생성하거나 강제 푸시 없이 갱신한다. 중간에 실패하면 이미 전송한 객체가 남을 수 있다.

커밋 생성 요청에는 `message`, `parents`, `tree`만 넣는다. `author`, `committer`, `signature`는 보내지 않는다. 도구는 GitHub가 기록한 작성자와 커미터, 서명 검증 결과를 확인하지 않는다.

### 2.5. 게시 도구로 로컬 브랜치 맞추기

GitHub가 다시 만든 커밋은 로컬 커밋과 SHA가 다를 수 있다. 게시와 함께 로컬 브랜치를 맞추려면 2.4절의 명령에 `--sync`를 추가한다. 전송할 커밋이 없으면 동기화도 생략한다.

이미 `push`로 커밋을 보냈다면 다음 커밋을 만들기 전에 같은 작업 트리에서 `sync`를 실행한다. 게시할 때 `--record`를 지정했다면 같은 경로를 준다.

```sh
ASF_BOT=claude python3 tools/publish/asf_publish.py sync claude --branch "$branch" --dry-run
```

결과를 확인하고 `--dry-run`을 빼면 원래 커밋을 백업하고 로컬 브랜치가 `origin/$branch`를 추적하도록 설정한다. 게시 뒤에 중단됐다면 [게시 도구 사용법 2.6절](../publish/README.md#26-게시와-동기화)에서 기록 상태에 맞는 복구 절차를 확인한다.

### 2.6. 요청별 설치 토큰 권한

`api()`는 경로를 검사한 뒤 `NEEDS`에서 HTTP 메서드와 경로에 맞는 권한을 찾는다. 경로를 대조할 때는 쿼리 문자열을 뺀다. 표에 없는 조합은 조회라도 키를 읽거나 설치 토큰을 요청하기 전에 거절한다. GitHub가 토큰 발급이나 API 요청을 거절해도 권한을 늘려 다시 요청하지 않는다.

아래 표의 모든 토큰은 이 저장소 하나에 한정하며 `metadata` 읽기를 공통으로 요청한다. 권한 열에는 그 밖에 요청하는 권한만 적었다. `installation_token()`을 직접 호출할 때는 `permissions=`에 권한을 명시해야 한다. `permissions`가 비어 있거나 `PERMISSIONS`에 정한 GitHub App의 등록 권한을 넘으면 키를 읽기 전에 거절한다.

경로에서 `/repos/binaryloader/autonomous-software-factory`를 생략했다. `{번호}`와 `{ID}`는 숫자다. `{이름}`에는 슬래시가 없는 라벨 이름을 넣는다.

[첫 확인 기록](https://github.com/binaryloader/autonomous-software-factory/issues/22#issuecomment-8302593020)과 [조회 재확인 기록](https://github.com/binaryloader/autonomous-software-factory/issues/22#issuecomment-8302968617)을 기준으로 HTTP 상태를 적었다. 응답 열은 해당 권한을 요청한 토큰으로 받은 결과다. 헤더 열은 GitHub가 `X-Accepted-GitHub-Permissions`에 표시한 값이다. 헤더에만 있는 권한 조합은 시험하지 않았다. 미확인은 해당 조건으로 받은 응답 기록이 없다는 뜻이다.

#### 2.6.1. 조회

명령줄 `api`와 게시 도구가 `api()`로 보내는 `GET`에 적용한다. 저장소 자체를 제외하면 각 경로와 그 하위 경로에 같은 권한을 요청한다. 응답 열에 적지 않은 하위 경로는 미확인이다.

- 게시 도구는 Bot을 식별할 때 `/git/ref/heads/main`에서 커밋 SHA를 읽고 `/contents/config/bots.json?ref={커밋 SHA}`로 식별 파일을 조회한다.
- 승인 제출과 머지 때는 `/git/commits/{커밋 SHA}`에서 같은 커밋의 트리 SHA를 읽는다. `/git/trees/{트리 SHA}?recursive=1`로 파일 목록을 받아 [판정에 쓸 도구](../publish/README.md#14-승인과-머지에-쓸-도구)를 대조한다.
- `review-start`는 PR을 조회한다. `review`와 `merge`는 PR의 커밋을 읽을 때 `/pulls/{번호}/commits`를 쓰고 푸시한 계정을 확인할 때 `/activity`를 쓴다.
- `comment`, `replies`, `review`는 본문의 커밋 해시를 링크로 바꿀 때 `/commits/{해시}`를 조회한다. `merge`는 머지 뒤 이 경로로 스쿼시 커밋을 확인한다.
- `call`로 기존 글의 본문을 고칠 때는 [형식 검사가 필요한 경로](../publish/README.md#24-그-밖의-쓰기-요청)에서 원문을 조회한다.

| GET 경로 | 추가 읽기 권한 | 200 응답을 받은 대상 | 응답 헤더 |
| --- | --- | --- | --- |
| 저장소 자체(접미사 없음) | 없음 | 저장소 정보 | `metadata=read` |
| `/issues` | `issues`, `pull_requests` | `/issues/{번호}` | `issues=read` |
| `/issues/{번호}/comments` | `issues`, `pull_requests` | 이슈와 PR의 일반 댓글 | `issues=read; pull_requests=read` |
| `/labels`, `/milestones` | `issues`, `pull_requests` | 두 목록 | `issues=read; pull_requests=read` |
| `/pulls` | `pull_requests` | `/pulls/{번호}` | `pull_requests=read; contents=read` |
| `/pulls/{번호}` 아래 | `pull_requests` | `reviews`, `comments`, `files`, `commits` | `pull_requests=read` |
| `/git` | `contents` | `/git/ref/heads/main`, `/git/trees/main` | `contents=read` |
| `/commits`, `/branches` | `contents` | `/commits/main`, `/branches/main` | `contents=read` |
| `/compare`, `/contents`, `/activity` | `contents` | `/compare/main...main`, `/contents/README.md`, `/activity` | `contents=read` |

첫 확인에서 PR 조회에 쓴 토큰에는 `contents` 읽기도 있었다. 다시 확인한 12건은 PR 관련 조회 5건과 이슈, 일반 댓글, 라벨, 마일스톤 조회 4건, Git 참조와 커밋, 브랜치 조회 3건이다. PR 관련 5건은 `metadata`와 `pull_requests` 읽기만 요청했다. 12건 모두 토큰을 발급받고 `200` 응답을 받았다. 공개 저장소에서는 `metadata` 읽기만 요청해도 이슈 조회가 성공했다. 각 읽기 권한이 꼭 필요한지는 응답 헤더만으로 판단할 수 없다. 비공개 저장소에서 권한이 부족할 때의 동작은 확인하지 못했다.

#### 2.6.2. 이슈와 PR 쓰기

게시 도구의 `call`은 아래 조합 중 [허용한 경로](../publish/README.md#24-그-밖의-쓰기-요청)만 받는다. 일반 댓글은 `comment`로도 보낼 수 있다. 리뷰와 새 인라인 의견은 `review`로 보내고 스레드 답글은 `replies`나 `review`로 보낸다. 머지는 `merge`만 쓴다.

| 메서드와 경로 | 추가 쓰기 권한 | 실제 응답과 확인 범위 | 응답 헤더 |
| --- | --- | --- | --- |
| `POST /issues` | `issues` | `422` | `issues=write` |
| `PATCH /issues/{번호}` | `issues`, `pull_requests` | `200`, 이슈 상태 유지 | `issues=write; pull_requests=write` |
| `POST /issues/{번호}/comments` | `issues`, `pull_requests` | 이슈와 PR 모두 `422` | `issues=write; pull_requests=write` |
| `PATCH /issues/comments/{ID}` | `issues`, `pull_requests` | 미확인 | 기록 없음 |
| `DELETE /issues/comments/{ID}` | `issues`, `pull_requests` | 미확인 | 기록 없음 |
| `POST /issues/{번호}/labels` | `issues`, `pull_requests` | `422`, `issues` 단독 미확인 | `issues=write; pull_requests=write` |
| `PUT /issues/{번호}/labels` | `issues`, `pull_requests` | 미확인 | 기록 없음 |
| `DELETE /issues/{번호}/labels/{이름}` | `issues`, `pull_requests` | 미확인 | 기록 없음 |
| `POST /labels` | `issues`, `pull_requests` | `422`, `issues` 단독 미확인 | `issues=write; pull_requests=write` |
| `PATCH /labels/{이름}` | `issues`, `pull_requests` | 미확인 | 기록 없음 |
| `POST /milestones` | `issues`, `pull_requests` | `422`, `issues` 단독 미확인 | `issues=write; pull_requests=write` |
| `PATCH /milestones/{번호}` | `issues`, `pull_requests` | 미확인 | 기록 없음 |
| `POST /pulls` | `pull_requests` | `422` | `pull_requests=write` |
| `PATCH /pulls/{번호}` | `pull_requests` | `200`, PR 상태 유지 | `pull_requests=write` |
| `POST /pulls/{번호}/reviews` | `pull_requests` | `422`, 읽기 토큰은 `403` | `pull_requests=write` |
| `PUT /pulls/{번호}/reviews/{ID}` | `pull_requests` | 미확인 | 기록 없음 |
| `POST /pulls/{번호}/comments` | `pull_requests` | `422` | `pull_requests=write` |
| `POST /pulls/{번호}/comments/{ID}/replies` | `pull_requests` | 미확인 | 기록 없음 |
| `PATCH /pulls/comments/{ID}` | `pull_requests` | 미확인 | 기록 없음 |
| `DELETE /pulls/comments/{ID}` | `pull_requests` | 미확인 | 기록 없음 |
| `PUT /pulls/{번호}/merge` | `contents` | 이미 머지한 PR은 `200`, 열린 PR은 미확인 | `contents=write` |

`422`는 잘못된 입력에 대한 응답이다. 실제 쓰기 성공은 확인하지 못했다. 이슈와 PR을 수정할 때 잘못된 `state`를 보낸 두 요청은 `200`을 받았지만 상태와 수정 시각은 그대로였다.

이슈 번호로 PR에도 일반 댓글을 보낼 수 있다. `issues` 쓰기만 요청했을 때 이슈 댓글은 `422`, PR 댓글은 `403`을 받았다. 그래서 두 대상에 같은 경로를 쓸 때는 두 쓰기 권한을 함께 요청한다. 라벨 생성과 마일스톤 생성, 이슈에 라벨을 붙이는 세 요청도 이 조합을 쓴다. 세 요청 모두 두 권한을 함께 쓴 기록만 있다. 헤더에 나온 `issues` 쓰기 하나로 충분한지는 확인하지 못했다.

이미 머지한 [PR #40](https://github.com/binaryloader/autonomous-software-factory/pull/40)에 `pull_requests` 쓰기만 요청한 토큰으로 머지를 시도하자 `403`을 받았다. `contents` 쓰기로는 `200`을 받았지만 `main`의 HEAD와 머지 시각은 그대로였다.

#### 2.6.3. 작업 브랜치 게시

게시 도구는 먼저 `push_plan()`으로 보낼 커밋을 확인한다. `push --dry-run`이거나 보낼 커밋이 없으면 읽기 토큰만 요청한다. 실제로 게시할 때는 `push()`가 별도로 받은 쓰기 토큰 하나로 기준을 다시 조회하고 Git 객체와 참조를 보낸다. `api()`는 Git 객체와 참조를 쓰는 요청을 거절한다.

| 단계 | 메서드와 경로 | 추가 권한 | 실제 응답과 확인 범위 |
| --- | --- | --- | --- |
| 계획 | `GET /git/ref/heads/{브랜치}` | `contents` 읽기 | `main` 조회 `200` |
| 기준 재확인 | `GET /git/ref/heads/{브랜치}` | `contents` 쓰기 | 쓰기 토큰으로 조회 미확인 |
| 파일 | `POST /git/blobs` | `contents` 쓰기 | `201`, blob 생성 |
| 트리 | `POST /git/trees` | `contents` 쓰기 | `422` |
| 커밋 | `POST /git/commits` | `contents` 쓰기 | `422` |
| 브랜치 생성 | `POST /git/refs` | `contents` 쓰기 | `422`, 읽기 토큰은 `403`. `workflows` 조합은 헤더만 확인 |
| 브랜치 갱신 | `PATCH /git/refs/heads/{브랜치}` | `contents` 쓰기 | 없는 참조에 `422`. `workflows` 조합은 헤더만 확인 |

브랜치 생성과 갱신의 응답 헤더는 `contents=write; contents=write,workflows=write`였다. 도구는 `workflows` 쓰기를 요청하지 않는다. 이 토큰으로 작업 브랜치를 끝까지 게시할 수 있는지는 확인하지 못했다. `sync`가 참조를 조회할 때는 2.6.1절의 `/git` 읽기 권한을 쓴다.

첫 확인에서는 잘못된 인코딩을 보냈는데도 어느 커밋에서도 참조하지 않는 blob이 하나 생겼다. 권한을 다시 확인하려고 GitHub에 쓰기 요청을 보내지 않는다. 쓰기 경로는 모의 테스트로 검사한다.

## 3. 비밀 값 관리와 등록할 때 주의할 점

개인 키는 macOS 키체인에 저장한다. 서명할 때 표준 입력으로 키를 전달한다. 설치 토큰은 대상 저장소 하나와 지정한 권한으로 요청하며 토큰을 출력하는 명령은 없다. HTTP 리디렉션을 따르지 않는다. 일반 API 응답에는 요청한 자료가 그대로 포함될 수 있으므로 공개 전 내용을 검토한다.

GitHub App 등록 정보는 허용 목록과 같은 디렉터리의 `claude.json`과 `codex.json`에 각각 저장한다. App ID, 슬러그, 이름, GitHub 주소와 소유자만 기록한다.

게시 도구는 명령에 지정한 Bot을 확인할 때 등록 정보의 `slug`에 `[bot]`을 붙여 `main`의 `login`과 대조한다. 두 값이 다르면 중단한다. `config/bots.json`의 `id`에는 GitHub 계정 ID를 쓴다. 등록 정보의 App ID와는 구분한다.

### 3.1. 설정 디렉터리와 동시 등록

등록할 때는 [허용 목록](#11-허용-목록-준비)을 읽은 뒤 브라우저를 열기 전에 설정 디렉터리를 다시 확인한다. 기존 디렉터리가 조건에 맞지 않으면 권한을 바꾸지 않고 등록을 거절한다.

등록 중에는 설정 디렉터리에 `flock` 잠금을 건다. 다른 에이전트라도 같은 디렉터리에서 동시에 등록할 수 없다. 설정 파일은 임시 파일에 하드 링크를 걸어 저장한다. 그사이에 같은 이름의 파일이 생기면 기존 파일을 보존하고 등록을 중단한다.

### 3.2. 등록에 실패했을 때 키체인 확인

키체인 추가 명령이 도중에 중단되거나 제한 시간을 넘기면 항목이 저장됐는지 알 수 없다. 도구는 항목을 자동으로 지우지 않는다. 오류나 경고에 나온 항목 이름을 키체인 접근에서 확인한다.

등록에 실패하거나 실행이 중단되면 설정 파일의 상태를 한 번만 판정한다. 이 결과에 따라 키를 정리하고 복구 방법을 안내한다.

- 설정 파일에 이번에 등록한 App의 ID가 있으면 설정과 키를 함께 남긴다. `status`로 등록 상태를 확인한다.
- 파일의 존재 여부를 확인하지 못하거나 파일을 읽을 수 없으면 키를 남긴다. UTF-8이나 JSON으로 해석할 수 없는 경우도 마찬가지다. 도구는 GitHub App 삭제를 안내하지 않는다. 오류 메시지에 나온 키체인 항목을 확인하고 메시지의 App ID를 설정 파일의 ID와 대조한다.
- `lstat`으로 파일이 없음을 확인했거나 설정 파일이 다른 App을 가리킬 때만 이번 실행에서 추가한 항목을 삭제한다. 그사이에 키 값이 바뀌었으면 항목을 남기고 경고한다.

## 4. 테스트

```sh
cd tools/github-app
/usr/bin/python3 -B -m unittest test_asf_github_app
python3 -B -m unittest test_asf_github_app
```

기본 실행은 GitHub 응답과 키체인을 모의 처리한다. 로컬 HTTP 서버와 임시 Git 저장소도 사용한다. 실제 로그인 키체인에 시험용 항목을 저장하고 다시 읽은 뒤 삭제하는 시험은 별도로 실행한다.

```sh
ASF_TEST_KEYCHAIN=1 python3 -B -m unittest test_asf_github_app.KeychainTest.test_real_keychain_round_trip
```

테스트 139개 중 실제 키체인 시험 1개는 기본 실행에서 건너뛴다. `NeedsTest`는 구현과 별도로 정한 기대값을 권한 표의 모든 행과 대조한다. `NarrowTokenTest`와 `PushTest`는 대표 요청의 설치 토큰 요청 본문을 확인한다.

`AllowTest`는 허용하지 않은 Bot으로 키체인 함수를 직접 호출해도 `security`가 실행되지 않는지 확인한다. 중복 키가 있는 목록과 일반 파일이 아닌 목록도 검사한다. macOS에서는 임시 디렉터리와 파일에 `chmod +a`로 ACL 항목을 추가해 모드 비트만으로는 구분할 수 없는 경우를 시험한다.

모의 서버로 요청 본문의 바이트가 그대로 전달되는지와 커밋 생성 요청의 필드를 검사한다. 기준 SHA나 커밋 목록이 바뀌면 첫 Git 객체를 보내기 전에 멈추는지 확인한다. `before_send`의 호출 시점과 횟수도 검사한다. 이 테스트로는 GitHub가 실제로 표시하는 커밋 작성자와 서명 상태, Bot 간 승인 가능 여부와 필수 승인 집계 방식을 확인할 수 없다.
