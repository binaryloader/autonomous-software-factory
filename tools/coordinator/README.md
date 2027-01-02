# 프로젝트 보드 점검과 현황 보고

[이슈 #35](https://github.com/binaryloader/autonomous-software-factory/issues/35)의 상태 기준으로 GitHub Projects 사본을 이슈와 PR 기록에 대조한다. Python 3.9 이상과 표준 라이브러리만 쓴다. `asf_coordinator.py`는 마크다운 초안을 표준 출력에 쓰고 `--save`를 지정하면 로컬에 비교 파일을 만든다. 보드를 고치거나 보고를 게시하지 않는다.

## 1. 가상 자료로 실행하기

저장소 루트에서 실행한다. [보드 사본](examples/board.json)과 [조회 응답](examples/responses.json)의 번호와 시각은 가상 값이다. 아래 명령은 네트워크와 키를 쓰지 않는다.

```sh
tool=tools/coordinator/asf_coordinator.py
board=tools/coordinator/examples/board.json
responses=tools/coordinator/examples/responses.json
work=$(mktemp -d)
python3 -B "$tool" "$board" --responses "$responses" --daily --save "$work/first.json"
python3 -B "$tool" "$board" --responses "$responses" --merged 201
python3 -B "$tool" "$board" --responses "$responses" --closed 106
python3 -B "$tool" "$board" --responses "$responses" --daily --previous "$work/first.json"
```

첫 실행은 이슈 6건을 대조한다. 이슈 105의 카드가 빠졌고 PR 203의 카드가 남았다. PR 202는 대상 브랜치와 충돌하고 리뷰 요청 뒤 일반 의견만 받았다. 두 번째 실행은 PR 201을 머지한 뒤 종료 보고가 남은 이슈 103을 점검한다. 세 번째 실행은 닫힌 이슈 106에 `Done`을 제안한다. 마지막 실행은 같은 자료를 비교해 `게시할 변경 사항이 없다.`라고 표시한다.

두 번째 실행의 보고 예시다.

```md
# 현황 보고 초안

기준 시각은 `2027-01-01T02:00:00Z`이다.

## 1. 이슈

- [이슈 #103](https://github.com/binaryloader/autonomous-software-factory/issues/103) `Ready` → `In Progress` 남은 작업을 기록했다. 남은 검증과 종료 보고를 확인한다. [PR #201](https://github.com/binaryloader/autonomous-software-factory/pull/201)(머지)
```

## 2. 점검 자료 준비

### 2.1. 보드 사본과 작업 기록

1. [보드 사본 예시](examples/board.json)를 저장소 밖에 복사한다. GitHub Projects에서 필터를 풀고 보관하지 않은 카드 전체를 확인한다. 저장소와 종류, 번호, 상태를 카드 링크와 대조한다. 다른 저장소의 카드나 초안이 섞였으면 먼저 점검 범위를 확인한다.
2. 확인 시각을 UTC로 `as_of`에 적고 보드에서 확인한 전체 카드 수를 `card_count`에 적는다. `cards`에는 카드마다 종류(`kind`는 `issue` 또는 `pr`), 번호(`number`), 현재 상태(`status`)를 적는다. 보드에 잘못 올라간 PR도 그대로 옮긴다. 보드에 없는 이슈를 사본에 채워 넣으면 누락을 찾지 못한다.
3. 저장소의 이슈 목록과 PR 목록에서 열린 건수와 닫힌 건수를 각각 더해 `issue_count`와 `pr_count`에 적는다. 머지된 PR은 닫힌 건수에 포함한다. 조회 누락을 찾으려면 사본 배열의 길이와 별개로 원본에서 건수를 확인한다.
4. 이슈 본문과 댓글에서 현재 유효한 기록을 확인하고 `records`에 이슈 번호를 문자열 키로 써서 아래 필드를 채운다. 이슈를 닫았거나 보드에 없어도 기록을 만든다. 근거가 있는지 확인하지 못했으면 그 이슈의 기록 전체를 생략해 판정을 보류한다.
5. 열린 PR마다 `reviews`에 PR 번호를 문자열 키로 쓴다. `count`는 일반 의견을 포함한 리뷰 목록의 전체 건수다. `request`에는 가장 최근 리뷰 요청이나 재요청을 남긴 일반 댓글의 ID를 적는다. 댓글 링크에서 `#issuecomment-` 뒤의 숫자다. 요청 댓글이 없음을 확인했으면 `null`을 쓴다. 확인하지 못했으면 해당 PR의 기록을 생략한다.

| 작업 기록 필드 | 적을 값 |
|---|---|
| `updated_at` | 대조한 이슈의 수정 시각(필수) |
| `owner`, `order` | 담당과 착수 순서 |
| `started` | 조사나 구현에 착수한 기록 |
| `blocked` | 지금도 진행을 막는 구체적인 사유 |
| `remaining` | 남은 검증이나 종료 보고 |
| `evidence` | 확인한 완료 조건 문장마다 근거 링크를 연결한 객체 |

시각은 모두 `YYYY-MM-DDTHH:MM:SSZ` 형식이다. 선택 필드에 해당하는 사실이 없으면 필드를 뺀다. `evidence` 외의 필드 값은 비어 있지 않은 문자열이다. 도구는 작업 기록의 유무와 수정 시각을 대조한다. 자유 형식의 글에서 착수 여부나 막힌 사유를 추론하지 않는다.

### 2.2. 저장소 조회

`--responses`와 `--public` 중 하나를 고른다. 두 방식 모두 보드는 파일로만 읽는다.

- `--responses`는 [GitHub App 도구의 조회 명령](../github-app/README.md#23-api)으로 Claude Bot이나 Codex Bot이 이미 받은 JSON을 재사용할 때 쓴다. [조회 응답 예시](examples/responses.json)처럼 경로와 쿼리 문자열을 키로 쓰고 응답 객체나 배열 자체를 값으로 넣는다. 응답이 빠져도 네트워크로 보충하지 않는다.
- `--public`은 점검할 때마다 인증 없이 이 공개 저장소에만 `GET`을 보낸다. 설치 토큰을 발급받지 않는다. 리디렉션을 따르지 않고 요청 제한 시간은 30초다. 공개 조회 한도에 걸리면 확인하지 못한 범위를 보고한다.

다음 경로에서 `https://api.github.com/repos/binaryloader/autonomous-software-factory`를 생략했다. 목록은 1페이지부터 읽고 100건보다 적게 받은 페이지에서 멈춘다. 마지막 페이지가 100건이면 다음 빈 배열까지 준비한다. PR 상세 정보는 목록에서 찾은 번호로만 조회한다.

| 경로 | 확인할 기록 |
|---|---|
| `/issues?state=all&sort=created&direction=asc&per_page=100&page=1` | 이슈와 PR 전체 목록 |
| `/pulls/{번호}` | PR 상태와 머지 여부, 열린 PR의 HEAD와 충돌 여부, 리뷰 요청 |
| `/pulls/{번호}/reviews?per_page=100&page=1` | 열린 PR의 리뷰 |
| `/issues/{번호}/comments?per_page=100&page=1` | `request`에 지정한 댓글의 작성 시각 |

사본과 조회 결과는 같은 시점에 맞춘다. 기준 시각은 `as_of`다. 조회하는 동안 원본이 바뀌거나 건수를 잘못 기록하면 서로 다른 시점의 자료가 섞일 수 있다. 건수가 같은 교체나 누락까지 검출할 수는 없다. 게시 전에 원본을 다시 대조한다.

## 3. 판정 규칙

### 3.1. 이슈와 구현 PR

이슈 본문에 구현 PR마다 아래와 같은 줄을 하나씩 둔다. 이 저장소의 PR 번호와 전체 URL, 번호와 URL이 일치하는 마크다운 링크를 받는다. 다른 줄의 인용과 코드 블록의 예시는 연결로 세지 않는다.

```md
- 구현 PR: [PR #202](https://github.com/binaryloader/autonomous-software-factory/pull/202)
- 참고 자료: [PR #203](https://github.com/binaryloader/autonomous-software-factory/pull/203)
```

[핸드오프 5.2절](../../docs/handoff/master-handoff.md#52-github-projects)의 상태를 이슈 단위로 제안한다. 닫힌 이슈부터 확인하고 열린 이슈는 표에서 먼저 맞는 조건을 쓴다. 활동이 뜸하거나 체크한 항목이 많다는 이유로 상태를 바꾸지 않는다. 현재 상태와 제안 상태가 같으면 화살표 없이 현재 상태를 유지한다고 표시한다.

| 상태 | 조건 |
|---|---|
| `Done` | 이슈를 닫았고 완료 조건별 근거를 확인했다. 열린 구현 PR과 남은 작업, 막힌 사유가 없다. |
| `Blocked` | 진행을 막는 사유가 있다. |
| `In Review` | 열린 구현 PR에 리뷰를 요청했다. |
| `In Progress` | 착수 기록이나 구현 PR이 있거나 후속 작업이 남았다. |
| `Ready` | 착수 순서와 담당을 정했다. |
| `Backlog` | 아직 착수 대상을 정하지 않았다. |

[ADR-015](../../docs/adr/ADR-015-checklist-evidence.md)에 따라 각 조건을 확인한 뒤 `evidence`에 체크 표시를 뺀 문장을 키로 적는다. 값은 이 저장소의 이슈나 PR의 전체 URL이다. 댓글로 연결할 수 있다. 도구는 링크 형식과 항목의 일치를 검사한다. 링크의 내용이 실제로 조건을 충족하는지는 기록을 준비할 때 확인한다.

완료 조건은 `## 완료 조건`이나 `## 3. 완료 조건`처럼 번호를 붙인 절에 한 줄에 하나씩 쓴다. 빈 줄과 세 번째 수준의 제목을 제외하고 모든 줄이 `- [x] 문장`이나 `- [X] 문장`이어야 한다. 조건이 없거나 중복되거나 근거와 일치하지 않으면 닫힌 이슈의 판정을 보류한다. 이슈를 닫은 뒤에도 작업이 남아 있으면 종료 여부를 다시 확인한다.

### 3.2. PR 점검

연결된 이슈가 없는 PR은 링크와 함께 별도로 보고한다. 보드에 PR 카드가 있으면 열린 PR과 머지된 PR, 머지 없이 닫힌 PR을 구분해 보관을 제안한다. 이슈만 보드에 추가한다.

- `mergeable`이 `false`면 대상 브랜치와의 충돌을 보고한다. 값이 `null`이면 충돌 여부를 확인할 때까지 판정을 보류한다.
- [ADR-011](../../docs/adr/ADR-011-approval-checks.md)에 따라 리뷰어별로 `APPROVED`, `CHANGES_REQUESTED`, `DISMISSED` 중 제출 시각이 가장 늦은 판정을 쓴다. `COMMENTED`와 `PENDING`은 판정을 바꾸지 않는다. 마지막 판정이 승인이고 그 리뷰의 `commit_id`가 최신 HEAD와 같으면 머지 조건을 확인하도록 보고한다. [독립 승인과 머지 자격](../../docs/adr/ADR-001-review-and-merge.md)은 [게시 도구](../publish/README.md#27-승인된-head의-스쿼시-머지)에서 따로 검사한다.
- 마지막 요청 댓글 시각부터 최신 HEAD에 남긴 승인이나 수정 요청이 없으면 판정 대기로 보고한다. 리뷰어별 마지막 판정이 `DISMISSED`이면 그 리뷰어의 이전 판정은 효력을 잃는다. 취소 자체도 요청에 대한 응답으로 세지 않는다.
- GitHub에 리뷰어 또는 팀 요청이 남아 있어도 판정 대기로 보고한다. 충돌이나 승인도 있으면 한 PR에 함께 표시한다.

## 4. 실행 시점과 게시 절차

1. PR을 머지한 직후 `--merged PR번호`로 연결된 이슈와 그 구현 PR을 점검한다. 이슈를 닫은 직후 `--closed 이슈번호`로 해당 이슈와 구현 PR을 점검한다. 하루에 한 번 `--daily`로 전체 보드를 대조한다. 매번 전체 목록으로 대상과 연결을 확인한다. 실행 시점에 맞춰 명령을 호출해야 한다.
2. 첫 비교 파일은 `--daily`와 `--save`로 만든다. 이후에는 지난 보고에 쓴 파일을 `--previous`로 읽고 `--save`에는 새 경로를 준다. `--merged`와 `--closed`는 지난 보고에서 해당 작업만 갱신해 새 파일에 저장한다. 직후 점검을 할 때 지난 파일이 없으면 `--save`를 빼고 초안만 확인한다.
3. 첫 보고에는 점검한 이슈 전체와 조치가 있는 PR을 싣는다. 이후에는 기준 시각을 빼고 항목별 보고 문장을 비교한다. PR의 점검 사유가 해소돼도 한 번 보고한다. 차이가 없으면 게시하지 않는다.
4. [ADR-008](../../docs/adr/ADR-008-delegation.md)에 따라 Claude와 Codex가 사실관계와 [공개 범위](../../docs/adr/ADR-002-public-records.md)를 확인한다. 원본 사본과 비교 파일은 내부에 둔다. 확인한 초안만 기존 게시 절차로 올린다. M0 동안은 [이슈 #1](https://github.com/binaryloader/autonomous-software-factory/issues/1)에 댓글로 남긴다. M0가 끝나면 현황 보고 전용 이슈로 옮긴다. 게시한 보고와 짝이 맞는 비교 파일을 다음 점검에 쓴다.

### 4.1. 보드 설명에 넣을 문구

보드에는 이슈만 올린다. 등록한 작업은 `Backlog`에 두고 순서와 담당을 정하면 `Ready`로 옮긴다. 착수 뒤에는 `In Progress`에 둔다. 열린 구현 PR에 리뷰를 요청하면 `In Review`로 옮긴다. 진행을 막는 사유가 있으면 `Blocked`로 표시한다. 머지 뒤 검증이나 종료 보고가 남으면 `In Progress`에 둔다. 완료 조건별 근거를 확인하고 이슈를 닫으면 `Done`으로 옮긴다. [점검 기준](https://github.com/binaryloader/autonomous-software-factory/blob/main/tools/coordinator/README.md#3-판정-규칙)과 [M0 현황 보고](https://github.com/binaryloader/autonomous-software-factory/issues/1)를 참고한다.

M0가 끝나면 보드 설명의 보고 링크도 현황 보고 전용 이슈로 바꾼다.

## 5. 실패 조건과 테스트

- 종료 코드 `0`은 조회와 비교를 마쳤다는 뜻이다. 닫힌 이슈에 완료 근거가 부족하거나 남은 작업이 있어 판정을 보류한 경우도 포함한다.
- 종료 코드 `1`이면 초안에 확인하지 못한 범위를 남기고 비교 파일을 만들지 않는다. 입력을 읽지 못했거나 JSON 키가 중복됐거나 보드 형식과 건수, 목록의 종류와 번호, 저장소 링크, 지난 비교 파일 또는 지정한 사건을 확인할 수 없으면 전체 판정을 보류한다.
- 다음 경우에도 종료 코드는 `1`이다. 확인하지 못한 범위만 판정을 보류한다. PR을 확인하지 못하면 연결된 이슈도 보류한다.
  - 조회에 실패했거나 페이지가 빠졌다.
  - 목록에 ID가 중복되거나 건수가 맞지 않거나 100페이지 안에 목록이 끝나지 않았다.
  - 작업 기록이나 필수 응답 필드가 빠졌거나 형식이 다르다.
  - 이슈의 수정 시각이 작업 기록과 다르거나 코드 블록을 닫지 않았거나 구현 PR 표기가 잘못됐다.
  - PR 목록과 상세 조회의 번호, 상태, 링크가 일치하지 않거나 열린 PR이 머지된 것으로 나온다.
  - [3.2절](#32-pr-점검)의 충돌 여부(`mergeable`)가 `null`이다.
  - 보드 사본의 `reviews`에 열린 PR의 기록이나 `request` 필드가 없다. 요청 댓글이 없다고 확인해 `request`에 `null`을 적은 경우는 허용한다.
  - 지정한 요청 댓글을 찾을 수 없거나 일반 댓글의 `issue_url` 또는 리뷰의 `pull_request_url`이 다른 PR을 가리킨다.
  - 알 수 없는 리뷰 상태가 있거나 한 리뷰어의 판정 중 제출 시각이 가장 늦은 판정이 둘 이상이다.
- 종료 코드 `2`는 명령 인자가 잘못됐거나 새 비교 파일을 쓰지 못했다는 뜻이다. `--merged`나 `--closed`에서 `--previous` 없이 `--save`를 지정하면 조회 전에 이 코드로 중단한다. 이미 있는 파일은 덮어쓰지 않는다.

다음 명령으로 가상 자료와 모의 HTTP 응답을 사용하는 테스트를 실행한다.

```sh
python3 -B -m unittest discover -s tools/coordinator
```
