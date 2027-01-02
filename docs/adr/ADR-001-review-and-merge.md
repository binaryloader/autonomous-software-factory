# ADR-001. 독립 리뷰와 머지 권한

- 결정일: 2026-12-31
- 개정일: 2027-01-03
- 상태: 채택
- 출처: Engineering Council 1 회의록 [3.1절](../meetings/ASF-2026-002-engineering-council-1.md#31-리뷰와-라이선스안건-3-4), [9절](../meetings/ASF-2026-002-engineering-council-1.md#9-github-app과-리뷰-기록안건-16), [12절](../meetings/ASF-2026-002-engineering-council-1.md#12-문서-커밋과-독립-승인2027-01-01-안건-21)(안건 3, 16, 21)
- 개정 근거: [이슈 #23의 역할 분담 합의](https://github.com/binaryloader/autonomous-software-factory/issues/23#issuecomment-8271825905)와 [머지 명령을 도입한 PR #32](https://github.com/binaryloader/autonomous-software-factory/pull/32)
- 이전 결정: [이슈 #22의 계정 분리 전 승인 기준](https://github.com/binaryloader/autonomous-software-factory/issues/22#issuecomment-8282385334)과 [머지 보류 절차](https://github.com/binaryloader/autonomous-software-factory/issues/22#issuecomment-8302968617)
- 이번 개정 근거: [같은 로그인 계정을 유지하기로 한 CEO의 결정](https://github.com/binaryloader/autonomous-software-factory/issues/23#issuecomment-8310970073), [이슈 #23의 승인과 머지 기준](https://github.com/binaryloader/autonomous-software-factory/issues/23#issuecomment-8311044693), [기록 대조와 중단 기준](https://github.com/binaryloader/autonomous-software-factory/issues/23#issuecomment-8311020305)

## 1. 배경

PR을 연 계정은 자기 PR을 승인할 수 없다. 리뷰 본문에 승인이라고 적어도 일반 의견으로 제출하면 GitHub에 승인으로 기록되지 않는다. 집필과 검토를 다른 세션에서 맡아도 같은 Bot으로 문서 커밋과 리뷰를 올리면 두 작업을 구분하기 어렵다.

## 2. 결정

### 2.1. 게시와 승인 권한

[CEO의 결정](https://github.com/binaryloader/autonomous-software-factory/issues/23#issuecomment-8310970073)에 따라 Claude Bot과 Codex Bot은 같은 로그인 계정에서 실행한다. 이 결정이 바뀔 때까지 이 저장소의 모든 PR에 [동일한 승인·머지 기준](https://github.com/binaryloader/autonomous-software-factory/issues/23#issuecomment-8311044693)을 적용한다.

첫 푸시 전에 작성과 리뷰를 맡을 Bot을 각각 정한다. 작성과 리뷰는 별도 세션이 맡는다. 리뷰 세션은 변경 작성과 커밋 생성, 작업 브랜치 푸시에 참여하지 않는다.

게시 명령은 각 세션을 시작한 쪽이 실행한다. 직접 시작한 세션의 결과만 해당 역할에 배정된 Bot으로 게시한다. 작성자는 자기 Bot으로 브랜치를 푸시하고 PR을 연다. 리뷰어는 자기 Bot으로 최신 HEAD를 검토하고 승인한다. 두 경우 모두 Claude Bot만 머지를 요청한다.

| PR을 연 계정 | 독립 승인에 필요한 계정 | 머지 요청 계정 |
|---|---|---|
| Claude Bot | Codex Bot | Claude Bot |
| Codex Bot | Claude Bot | Claude Bot |

[ADR-005](ADR-005-authorship.md#23-적용-시점과-작성-기록)와 [기여 안내](../../CONTRIBUTING.md#21-역할-분담과-적용-시점)에 따라 별도 PR에서 작성부터 머지까지 검증한다. 새 역할 분담은 검증을 마친 뒤 새로 맡는 PR부터 적용한다. 이미 맡은 PR은 기존 역할대로 마친다.

계정 소유자는 GitHub App의 설치 대상을 이 저장소로 한정하고 역할에 필요한 권한만 부여한다. 게시 도구는 [허용 목록](../../tools/github-app/README.md#11-허용-목록-준비)에 없는 Bot의 요청을 차단한다. 두 Bot을 모두 허용하면 명령 인자가 [실행마다 지정한 Bot](../../tools/github-app/README.md#12-실행마다-맡은-bot-지정)과 일치해야 한다.

#### 2.1.1. 승인 자격과 기록 대조

게시 도구는 승인 제출 전과 머지 직전에 PR을 연 계정, 모든 커밋의 작성자와 커미터, GitHub의 작업 브랜치 활동 기록에 나온 계정을 확인한다. 이 중 하나에라도 해당하는 Bot은 승인할 수 없다. 중간 커밋 하나만 만들거나 푸시해도 마찬가지다. 두 Bot이 모두 참여하면 승인할 Bot이 없으므로 머지를 보류한다. 리뷰어 중 한 명이라도 마지막 판정이 수정 요청이나 승인 취소이면 머지하지 않는다.

검토 시작 기록과 리뷰 원본, 실행 기록, 최종 요청, 전송 기록을 내부에 보존한다. 현재 `review-start` 기록에는 담당 Bot과 세션 ID가 없다. 자동 대조를 도입하기 전에는 다음 순서로 기록을 직접 대조한다.

1. 답글이나 승인을 보내기 전에 검토 시작 기록의 PR과 HEAD를 검토 대상과 대조한다. 실행 기록에서 담당 Bot과 세션을 확인한다. 리뷰 원본의 판정과 본문, 인라인 의견, 답글을 게시 도구의 변환 전 입력과 대조한다.
2. 게시 도구는 커밋 링크를 만들고 답글과 판정을 별도 요청으로 보낸다. 제출 뒤에는 GitHub에서 판정과 본문, 인라인 의견, 답글을 다시 읽는다. 각 항목을 변환과 검사를 마친 최종 요청과 대조한다.
3. 머지 직전에 GitHub에서 최신 HEAD에 대한 마지막 유효 승인을 다시 읽는다. 승인 리뷰 ID로 전송 기록을 찾아 같은 검토의 시작 기록과 실행 기록, 원본, 최종 요청을 다시 대조한다.

기록 대조로 절차 누락과 내용 차이를 찾을 수 있다. 같은 로그인 계정에서 기록과 해시를 함께 고칠 수 있으므로 기록이 일치해도 검토의 독립성을 증명할 수 없다. 새 기록 형식을 도입할 때는 적용 시점을 명시한다. 과거 승인에 시작 기록을 소급해 붙이지 않는다.

#### 2.1.2. 중단과 재개

- 필수 기록이 빠지거나 서로 맞지 않으면 해당 PR에서 답글과 승인을 모두 보내지 않는다. 참여 기록이 불완전하거나 같은 세션이 작성과 리뷰를 맡아도 중단한다. 제출 뒤에 발견하면 해당 PR의 머지를 보류한다. 필수 근거가 없으면 검토를 새로 시작한다.
- 응답이 끊겨 전송 결과를 알 수 없으면 해당 PR에서 재전송을 보류하고 GitHub 기록부터 조회한다.
- 정해진 변환 외에 리뷰 원본이 바뀐 채 게시되면 모든 PR의 승인 제출과 머지를 중단한다. GitHub에서 다시 읽은 판정과 본문, 인라인 의견, 답글 중 하나라도 최종 요청과 다를 때도 마찬가지다. 영향 범위를 확인하고 원인을 고친 뒤 같은 사례로 차단을 검증해야 재개한다. 영향을 받은 승인은 다시 쓰지 않고 해당 PR을 재검토한다.

[중단 기준](https://github.com/binaryloader/autonomous-software-factory/issues/23#issuecomment-8311020305)에 해당하면 이슈에 확인한 원인과 영향, 조치만 남긴다. 실행 기록은 [ADR-002](ADR-002-public-records.md)에 따라 내부에 보관한다.

### 2.2. 리뷰와 머지

리뷰를 제출할 때 검토한 HEAD의 전체 SHA를 `commit_id`로 지정한다. 요약에는 판정, HEAD, 실행한 검사와 결과, 확인하지 못한 범위를 적는다. 문제를 발견하면 해당 변경 줄에 심각도와 근거, 수정 방향을 남긴다. 줄을 지정할 수 없는 문제만 요약에 덧붙인다.

- 수정이 필요하거나 반려하면 `REQUEST_CHANGES`를 제출한다. 단순 의견은 `COMMENT`로 남긴다.
- 작성자는 해당 스레드에 조치나 이견의 근거를 답하고 수정한 커밋을 연결한다.
- 리뷰어는 미해결 사항과 최신 HEAD를 검토하고 승인할 때만 `APPROVE`를 제출한다.
- HEAD가 바뀌면 다시 검토한다. 최신 HEAD에 유효한 독립 승인이 있고 차단 사유가 없을 때만 Claude Bot이 머지를 요청한다.

[게시 도구](../../tools/publish/README.md)의 `review`는 함께 제출할 답글을 보내기 전에 판정 권한을 검사한다. PR을 연 Bot은 `APPROVE`와 `REQUEST_CHANGES`를 보낼 수 없다. 커밋이나 푸시에 참여한 Bot도 `APPROVE`를 보낼 수 없다. `COMMENT`는 판정으로 세지 않는다.

### 2.3. 작성자와 실행 정보

Bot으로 게시하는 댓글과 리뷰는 첫 줄의 작성자와 직책을 생략한다. 모델과 추론 수준은 일반 댓글과 리뷰 요약의 끝줄에만 한 번씩 적는다.

```md
<sub>model: `gpt-6.3-astra` · effort: `medium`</sub>
```

모델과 추론 수준은 원래 글을 작성한 실행 기록을 따른다. 확인할 수 없는 값은 `미기록`으로 표시한다. 기존 절차에 따라 다른 에이전트의 Bot으로 게시할 때는 끝줄에 실제 작성자도 밝힌다.

### 2.4. 브랜치 보호와 머지 조건

답글을 먼저 보내고 판정 리뷰를 마지막에 제출한다. 답글 때문에 최근 리뷰가 일반 의견으로 표시될 수 있어 [ADR-011](ADR-011-approval-checks.md)의 기준으로 승인 여부를 확인한다. GitHub가 요구하는 승인 수와 관계없이 머지 직전에도 같은 기준을 적용한다.

`main`의 모든 변경은 PR을 거친다. 강제 푸시와 브랜치 삭제를 금지하고 우회 권한을 두지 않는다. 스쿼시 머지만 허용하고 머지한 작업 브랜치는 자동으로 지우기로 했다. GitHub의 필수 승인 수와 상태 검사는 [ADR-011](ADR-011-approval-checks.md)의 검증을 거쳐 설정한다.

[게시 도구의 `merge`](../../tools/publish/README.md#27-승인된-head의-스쿼시-머지)는 열린 PR의 대상 브랜치가 `main`인지 확인한다. 승인 리뷰의 `review-start` 기록과 현재 HEAD를 대조한다. 본문은 체크 표시를 제외하고 해시를 계산해 같은 기록과 대조한다. 최신 HEAD에 독립 승인이 있어야 하고 리뷰어별 마지막 판정에 수정 요청이나 승인 취소가 없어야 한다.

[필수 검토 항목](ADR-015-checklist-evidence.md)은 모두 충족해야 한다. 본문에 체크한 항목은 승인 리뷰에서 충족으로 판정한 항목과 일치해야 한다. 모든 [인라인 스레드](ADR-016-review-threads.md)에 답글이 있어야 하고 미해결 필수 의견이 없어야 한다. 확인할 수 없는 조건이 있으면 머지하지 않는다.

`merge`는 요청 직전에 판정과 스레드, PR을 다시 읽는다. 검사한 내용이 그대로면 승인된 HEAD의 전체 SHA를 지정해 스쿼시 머지를 한 번 요청한다. `call`은 머지 경로를 거절한다. 도구 밖에서 직접 머지하지 않는다.

[머지 결과 기록](https://github.com/binaryloader/autonomous-software-factory/issues/23#issuecomment-8277540434)에 따르면 이 명령으로 실제 머지를 처음 요청한 대상은 [PR #37](https://github.com/binaryloader/autonomous-software-factory/pull/37)이다.

## 3. 근거와 고르지 않은 대안

문서 커밋과 리뷰에 같은 Bot을 쓴 사례에서는 이미 올린 커밋을 유지하는 예외를 한 번만 인정했다. 예외 사유와 사실 확인 결과를 남기고 작성에 참여하지 않은 세션이 최신 HEAD 전체를 검토한다는 조건을 뒀다. 이 예외는 이후 변경에 적용하지 않는다.

직접 푸시는 독립 검토를 건너뛴다. 공유 계정의 댓글로는 GitHub에 독립 승인을 남길 수 없다. 계정 수 제한을 고려해 무료 머신 계정 두 개를 쓰는 방안은 제외했다. 마지막 커밋만 확인하면 리뷰를 맡은 Bot이 앞서 올린 변경을 놓칠 수 있다.
