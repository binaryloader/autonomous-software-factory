# ADR-001. 독립 리뷰와 머지 권한

- 결정일: 2026-12-31
- 개정일: 2027-01-02
- 상태: 채택
- 출처: Engineering Council 1 회의록 [3.1절](../meetings/ASF-2026-002-engineering-council-1.md#31-리뷰와-라이선스안건-3-4), [9절](../meetings/ASF-2026-002-engineering-council-1.md#9-github-app과-리뷰-기록안건-16), [12절](../meetings/ASF-2026-002-engineering-council-1.md#12-문서-커밋과-독립-승인2027-01-01-안건-21)(안건 3, 16, 21)
- 개정 근거: [이슈 #23의 역할 분담 합의](https://github.com/binaryloader/autonomous-software-factory/issues/23#issuecomment-8271825905)와 [머지 명령을 도입한 PR #32](https://github.com/binaryloader/autonomous-software-factory/pull/32)
- 추가 근거: [이슈 #22의 계정 분리 전 승인 기준](https://github.com/binaryloader/autonomous-software-factory/issues/22#issuecomment-8282385334)과 [머지 보류 절차](https://github.com/binaryloader/autonomous-software-factory/issues/22#issuecomment-8302968617)

## 1. 배경

PR을 연 계정은 자기 PR을 승인할 수 없다. 리뷰 본문에 승인이라고 적어도 일반 의견으로 제출하면 GitHub에 승인으로 기록되지 않는다. 집필과 검토를 다른 세션에서 맡아도 같은 Bot으로 문서 커밋과 리뷰를 올리면 두 작업을 구분하기 어렵다.

## 2. 결정

### 2.1. 게시와 승인 권한

첫 푸시 전에 작성과 리뷰를 맡을 에이전트를 정한다. 작업을 맡은 에이전트는 자기 Bot으로 브랜치를 푸시하고 PR을 연다. 상대 에이전트는 자기 Bot으로 리뷰하고 승인한다. 리뷰어는 해당 PR의 커밋을 만들거나 작업 브랜치에 푸시하지 않는다.

| PR을 연 계정 | 독립 승인에 필요한 계정 | 머지 요청 계정 |
|---|---|---|
| Claude Bot | Codex Bot | Claude Bot |
| Codex Bot | Claude Bot | Claude Bot |

이 역할 분담은 이 문서와 [ADR-005](ADR-005-authorship.md), [기여 안내](../../CONTRIBUTING.md)의 개정을 머지하고 별도 PR에서 새 절차를 검증한 뒤에 새로 맡는 PR부터 적용한다. 이미 맡은 PR은 기존 절차로 마친다.

두 Bot을 같은 macOS 계정에서 허용하는 동안에는 표의 둘째 행에 제한을 둔다. Codex Bot이 연 PR에서는 Claude Bot의 승인을 독립 승인으로 세지 않고 머지를 보류한다. [허용 목록](../../tools/github-app/README.md#11-허용-목록-준비)은 같은 계정에서 고칠 수 있어 어느 세션이 키를 썼는지 증명하지 못한다. 게시 도구에 이 조건을 검사하는 기능이 들어갈 때까지 운영 절차로 머지 요청을 보류한다.

게시 도구는 승인 제출 전과 머지 전에 PR을 연 계정과 모든 커밋의 작성자와 커미터를 확인한다. GitHub의 작업 브랜치 활동 기록에 나온 계정도 모두 확인한다. 세 기록 중 하나에라도 등장한 Bot의 승인은 인정하지 않는다. 중간 커밋 하나만 푸시해도 승인할 수 없다. 두 Bot이 모두 참여했거나 기록이 부족해 참여 여부를 알 수 없으면 머지를 보류한다.

계정 소유자는 GitHub App의 설치 대상을 이 저장소로 한정하고 역할에 필요한 권한만 부여한다. 두 GitHub App의 키를 모두 쓸 수 있으면 Bot 이름만으로 독립성을 증명할 수 없다. 작성과 리뷰를 별도 세션으로 나누고 상대의 키를 쓸 수 없도록 실행 환경을 분리한다. 리뷰 원본과 제출 기록을 보존한다.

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
