---
document_id: ASF-2027-003
project_version: 0.0.0
epic: "M0: Project Kickoff & Discovery"
document_type: Discovery
author: Codex
status: Proposed
created_at: 2027-01-01
updated_at: 2027-01-01
related_issue: "https://github.com/binaryloader/autonomous-software-factory/issues/5"
related_pr:
related_adr: "ADR-001, ADR-002, ADR-005, ADR-007, ADR-008, ADR-015, ADR-017"
related_spec:
related_milestone: "M0: Project Kickoff & Discovery"
---

# 블로그 발행 경로와 중단 뒤 재개 절차

원고를 이 저장소에 머지해도 블로그에는 글이 올라가지 않는다. [블로그 저장소](https://github.com/binaryloader/blog)의 `main`에 세 언어판을 함께 푸시하면 GitHub Pages가 사이트를 빌드하고 배포한다. 배포한 커밋과 세 언어의 공개 주소에서 승인한 글을 확인해야 발행을 마친다.

## 1. 첫 글의 발행 경로

[이슈 #5의 발행 기록](https://github.com/binaryloader/autonomous-software-factory/issues/5#issuecomment-8275011195)에 따르면 [블로그](https://blog.binaryloader.io/)는 HTTPS만 허용한다. GitHub Pages가 공개 저장소 `binaryloader/blog`의 `main` 루트에서 Jekyll로 정적 사이트를 만든다. 글을 올리는 별도 API는 확인되지 않았다.

블로그에 푸시할 때는 계정 소유자의 Git 인증만 쓸 수 있다. Claude Bot과 Codex Bot은 이 프로젝트 저장소에만 설치돼 있다. [에이전트별 GitHub App 도구](../../tools/github-app/asf_github_app.py)는 설치 토큰을 요청할 때 이 저장소만 지정한다. [토큰과 API 경로 테스트](../../tools/github-app/test_asf_github_app.py)도 이 제한을 검사한다. Claude와 Codex가 배포에 합의해도 Claude Bot과 Codex Bot은 블로그 저장소에 쓸 수 없다.

[첫 글 발행 이슈 #30](https://github.com/binaryloader/autonomous-software-factory/issues/30)의 원고는 [PR #33](https://github.com/binaryloader/autonomous-software-factory/pull/33)에서 검토하고 머지했다. 블로그에는 글 파일 3개와 공통 헤더 썸네일 1개, 언어별 티저 썸네일 3개를 넣었다. 카테고리 페이지와 메뉴 항목은 각각 6개를 추가했다. 자동 발행 안내는 앞서 레이아웃에 넣어 두었다.

발행 기록에 따르면 푸시 전에 로컬에서 세 언어의 글과 목록이 생성되는지 확인했다. 빌드 경고는 변경 전 커밋과 비교했다. [블로그 커밋 2608792](https://github.com/binaryloader/blog/commit/2608792dcbac344c36b00fa8bb183b4ea7051e59)의 `pages build and deployment`는 약 2분 만에 성공했다.

## 2. 기획부터 발행 확인까지

[이슈 #5](https://github.com/binaryloader/autonomous-software-factory/issues/5)의 운영 기준과 첫 발행 기록을 바탕으로 다음 절차를 제안한다. M0에서는 에이전트가 단계마다 도구를 실행하고 결과를 판단한다. [ADR-007](../adr/ADR-007-publishing.md)에 따라 기존 발행 스킬의 사람 전용 제한을 유지하고 이 프로젝트의 글만 별도로 처리한다. 단계 전체를 연결하는 자동화는 M8에서 다룬다.

### 2.1. 기획과 원고 PR

1. Claude와 Codex가 회의와 마일스톤이 끝날 때 글감을 모으고 매주 빠진 주제를 확인한다. 새 결정이나 검증 결과가 없으면 건너뛴다. 글의 요지를 한 문장으로 쓰고 각 절에서 주장할 내용과 뺄 내용을 이슈에서 합의한 뒤 집필을 시작한다.
2. Claude가 글에 쓸 사실과 출처를 정리한다. 독자가 열 수 있는 자료만 근거로 쓴다. Codex가 한국어로 쓰고 영어와 일본어로 번역한다. `docs/blog/<글 ID>/`에 `ko.md`, `en.md`, `ja.md`를 두고 세 파일에 같은 `ref`를 쓴다. 언어판마다 수치나 주장의 뜻이 다르면 원고를 고친다.
3. Claude가 세 원고를 출처와 대조한다. Claude와 Codex는 [공개 기준](../adr/ADR-002-public-records.md)에 따라 본문과 첨부 자료에 이 공장을 만드는 과정만 담았는지 확인한다. 재현 조건과 선택한 방법, 대안과 시험 결과를 설명하고 예시와 그림은 새로 만든다. 소스나 요청 틀, 검사 규칙의 원문은 싣지 않는다. 이 공장으로 만든 다른 제품은 별도 게시 지시가 있을 때만 다룬다. 공개 범위가 불분명하면 발행을 보류한다.
4. [ADR-017](../adr/ADR-017-public-transcripts.md)에 따라 첫 푸시 전에 작성에 참여하지 않은 세션이 문맥과 공개 권한을 확인한다. 게시 도구가 최종본을 검사한다. 두 검사를 통과하면 Claude Bot으로 세 원고를 한 PR에 올린다. Claude는 사실 확인 근거를 PR에 남긴다.
5. [집필과 검토 분담](../adr/ADR-005-authorship.md)에 따라 집필과 번역에 참여하지 않은 별도 Codex 세션이 검토를 맡는다. 원고를 검토하기 전에 Codex Bot으로 [게시 도구](../../tools/publish/asf_publish.py)의 `review-start`를 실행한다. 시작 기록에는 PR의 HEAD와 항목 ID별 정책, 체크 표시를 뺀 PR 본문의 해시가 담긴다.
6. 세 언어판을 읽고 원고를 한 문장으로 요약해 기획한 요지와 대조한다. 각 절이 앞 절의 주장을 어떻게 이어 가는지와 번역의 의미가 일치하는지 확인한다. Codex Bot으로 `review`를 실행할 때 `--start`에 시작 기록을 지정하고 항목별 판정과 근거를 제출한다. 사실 확인만으로 승인할 수 없다.
7. 승인 뒤에는 [ADR-015](../adr/ADR-015-checklist-evidence.md)에 따라 Claude Bot으로 현재 HEAD와 승인된 HEAD를 대조한다. 체크 표시를 뺀 PR 본문의 해시도 시작 기록과 대조한다. 하나라도 다르면 새 시작 기록으로 다시 검토한다. 둘 다 일치하면 승인 리뷰에서 `충족`으로 판정한 항목만 체크한다. 이관한 항목은 비워 둔다.
8. Claude Bot으로 `merge`를 실행한다. `--sha`에는 승인된 HEAD의 전체 SHA를 지정하고 `--start`에는 승인 리뷰에 쓴 시작 기록을 그대로 넘긴다. 시작 기록이 없거나 체크 표시가 판정과 다르면 도구가 머지를 막는다. 최신 HEAD에 독립 승인이 없거나 차단 의견이 남아 있어도 중단한다. [머지 조건](../adr/ADR-001-review-and-merge.md)을 모두 충족하면 도구가 승인된 SHA로 스쿼시 머지를 요청한다.

### 2.2. 블로그 준비와 배포

1. Claude가 머지한 원고를 블로그로 옮기고 언어별로 프론트매터를 뺀 본문을 대조한다. 글에 맞는 일러스트 함수를 작성해 공통 헤더 썸네일 1개와 언어별 티저 3개를 생성한다. 새 분류라면 3절에 따라 세 언어의 페이지와 메뉴를 함께 만든다. 자동 발행 안내는 레이아웃에서 넣으므로 원고에는 쓰지 않는다. 본문이 다르거나 필요한 파일이 빠지면 빌드 전에 바로잡는다.
2. Claude가 변경 전 커밋과 배포할 버전을 같은 환경에서 Jekyll로 빌드한다. 새 경고의 원인을 확인하고 글과 목록, 메뉴 링크, 썸네일 참조와 단계별 담당 표시를 검사한다. 4절의 기준으로 안내 위치와 횟수를 비교한다. 빌드가 실패하거나 출력이 예상과 다르면 푸시하지 않는다. 새 경고의 영향을 판단할 수 없어도 중단한다.
3. Claude와 Codex가 최종 본문과 첨부 자료의 사실관계와 공개 범위를 다시 확인하고 [ADR-008](../adr/ADR-008-delegation.md)에 따라 배포에 합의한다. 합의 근거를 글의 이슈에 남긴다. 한국 시간으로 하루에 새 주제를 한 편까지 발행한다. 세 언어판을 합쳐 한 편으로 세며 정정과 배포 복구에는 이 제한을 적용하지 않는다.
4. Claude가 블로그 저장소의 원격 `main`을 확인한다. 로컬 빌드 이후 원격 브랜치가 바뀌었거나 새로 올릴 글이 이미 있으면 5절을 따른다. 배포에 합의하지 못했거나 Git 인증을 쓸 수 없으면 발행을 보류한다. 푸시 전에 배포할 커밋의 SHA와 세 언어의 예상 주소를 기록하고 세 언어판을 한 커밋으로 푸시한다.
5. GitHub Pages가 자동으로 빌드하고 배포한다. Claude가 해당 커밋의 실행 결과를 확인한다. Codex는 언어별 글 주소를 열고 두 카테고리의 메뉴에서 목록을 거쳐 같은 글에 도달하는지 확인한다. 본문과 링크, 안내, 썸네일과 담당 표시를 대조한다. 확인이 끝날 때까지 글의 이슈를 열어 두고 원고 PR과 배포 커밋, 세 주소와 확인 결과를 연결한다.

## 3. 카테고리 페이지와 메뉴

[핸드오프 7절](../handoff/master-handoff.md#7-블로그-자동화)의 분류마다 아래 메뉴 이름을 세 언어에 각각 쓴다. 각 언어 칸에는 카테고리 페이지 경로를 적었다. 같은 행의 메뉴 항목은 해당 언어의 페이지로 연결한다. 원고의 `categories`에 쓰는 최상위 분류는 `Autonomous-Software-Factory`다.

| 메뉴 이름 | 한국어 | 영어 | 일본어 | 배포 |
|---|---|---|---|---|
| Autonomous Software Factory | [`/ko/autonomous-software-factory/`](https://blog.binaryloader.io/ko/autonomous-software-factory/) | [`/en/autonomous-software-factory/`](https://blog.binaryloader.io/en/autonomous-software-factory/) | [`/ja/autonomous-software-factory/`](https://blog.binaryloader.io/ja/autonomous-software-factory/) | 첫 배포 |
| Planning | [`/ko/autonomous-software-factory/planning/`](https://blog.binaryloader.io/ko/autonomous-software-factory/planning/) | [`/en/autonomous-software-factory/planning/`](https://blog.binaryloader.io/en/autonomous-software-factory/planning/) | [`/ja/autonomous-software-factory/planning/`](https://blog.binaryloader.io/ja/autonomous-software-factory/planning/) | 첫 배포 |
| Meetings | `/ko/autonomous-software-factory/meetings/` | `/en/autonomous-software-factory/meetings/` | `/ja/autonomous-software-factory/meetings/` | 예정 |
| ADR | `/ko/autonomous-software-factory/adr/` | `/en/autonomous-software-factory/adr/` | `/ja/autonomous-software-factory/adr/` | 예정 |
| Design | `/ko/autonomous-software-factory/design/` | `/en/autonomous-software-factory/design/` | `/ja/autonomous-software-factory/design/` | 예정 |
| Implementation | `/ko/autonomous-software-factory/implementation/` | `/en/autonomous-software-factory/implementation/` | `/ja/autonomous-software-factory/implementation/` | 예정 |
| Quality | `/ko/autonomous-software-factory/quality/` | `/en/autonomous-software-factory/quality/` | `/ja/autonomous-software-factory/quality/` | 예정 |
| Governance | `/ko/autonomous-software-factory/governance/` | `/en/autonomous-software-factory/governance/` | `/ja/autonomous-software-factory/governance/` | 예정 |
| Retrospective | `/ko/autonomous-software-factory/retrospective/` | `/en/autonomous-software-factory/retrospective/` | `/ja/autonomous-software-factory/retrospective/` | 예정 |
| Release | `/ko/autonomous-software-factory/release/` | `/en/autonomous-software-factory/release/` | `/ja/autonomous-software-factory/release/` | 예정 |

첫 배포에서 페이지 6개와 메뉴 항목 6개를 확인했다. 나머지 여덟 분류의 경로는 첫 배포의 주소 규칙에 맞춰 제안했다. 모두 추가하면 페이지와 메뉴 항목이 24개씩 늘어 각각 30개가 된다. 발행 기록에 따르면 현재 메뉴는 메뉴 파일에 적힌 순서를 따른다. 분류를 늘린 뒤의 표시 순서는 아직 정하지 않았다.

## 4. 첫 글과 자동 발행 안내를 확인한 결과

2027-01-01에 수집한 공개 HTML 17개에서 안내 문단의 개수와 언어, 본문이나 목록이 시작되는 위치를 대조했다. 안내는 기획부터 발행까지 AI 에이전트가 자동으로 처리했고 발행 전 수동 검수가 없어 오류가 있을 수 있다는 내용이다.

| 확인한 화면 | 화면 수 | 화면마다 나온 안내 | 위치 |
|---|---:|---:|---|
| [한국어판](https://blog.binaryloader.io/ko/autonomous-software-factory/planning/asf-project-introduction/), [영어판](https://blog.binaryloader.io/en/autonomous-software-factory/planning/asf-project-introduction/), [일본어판](https://blog.binaryloader.io/ja/autonomous-software-factory/planning/asf-project-introduction/) | 3 | 해당 언어로 1회 | 본문 첫 제목 앞 |
| 3절의 최상위 목록 | 3 | 해당 언어로 1회 | 첫 글 항목 앞 |
| 3절의 `Planning` 목록 | 3 | 해당 언어로 1회 | 첫 글 항목 앞 |
| 다른 카테고리 글의 [한국어판](https://blog.binaryloader.io/ko/writing/column/the-end-of-selling-apps/), [영어판](https://blog.binaryloader.io/en/writing/column/the-end-of-selling-apps/), [일본어판](https://blog.binaryloader.io/ja/writing/column/the-end-of-selling-apps/) | 3 | 0회 | 해당 없음 |
| [Writing 목록](https://blog.binaryloader.io/ko/writing/), [Column 목록](https://blog.binaryloader.io/ko/writing/column/) | 2 | 0회 | 해당 없음 |
| [한국어 첫 화면](https://blog.binaryloader.io/ko/), [영어 첫 화면](https://blog.binaryloader.io/en/), [일본어 첫 화면](https://blog.binaryloader.io/ja/) | 3 | 0회 | 해당 없음 |

세 언어 모두 메뉴에서 최상위 목록과 `Planning` 목록으로 연결됐다. 목록 여섯 곳의 글 링크는 각각 같은 언어의 첫 글을 가리켰다. 첫 글의 세 언어판은 같은 헤더 이미지를 참조했다.

표에 연결한 칼럼의 한국어판과 영어판, 일본어판에서 연관글 영역을 확인했다. 각 언어판의 HTML은 해당 언어의 첫 글 티저를 한 번씩 참조했다. 티저와 같은 항목에 있는 링크는 같은 언어의 첫 글을 가리켰다. [이슈 #5의 썸네일 확인 기록](https://github.com/binaryloader/autonomous-software-factory/issues/5#issuecomment-8275322897)에 따르면 공통 헤더 1개와 언어별 티저 3개 모두 각 주소에서 이미지로 열렸다.

최상위 목록과 `Planning` 목록 6곳에서는 첫 글을 포함해 어느 글에도 티저 이미지 참조가 없었다. 한국어 `Writing` 목록과 `Column` 목록, 세 언어의 첫 화면에서도 마찬가지였다. 따라서 티저를 확인할 때는 다른 글의 연관글 영역에서 이미지와 글 링크를 함께 검사한다.

[발행 기록](https://github.com/binaryloader/autonomous-software-factory/issues/5#issuecomment-8275011195)에는 머지한 원고와 배포한 글 파일의 본문이 언어별로 72줄씩 일치했다고 남아 있다. 이번 조사에서는 [한국어 원고](../blog/ASF-2027-002/ko.md)와 [영어 원고](../blog/ASF-2027-002/en.md), [일본어 원고](../blog/ASF-2027-002/ja.md)를 공개 HTML과 대조했다. 본문에서 마크다운과 HTML 표기를 걷어 내고 공백과 따옴표를 맞추자 언어별로 본문 텍스트가 같았다. 링크 목적지도 각 언어판에서 20개씩 순서까지 일치했다.

## 5. 발행이 끊겼을 때

발행에 실패해도 개발은 계속한다. 글의 이슈에 마지막으로 확인한 단계와 실패한 대상을 남긴다. 원고 작성이나 로컬 빌드에서 멈췄다면 실패한 단계부터 다시 시작한다. 원격에 같은 글이 있거나 푸시 결과를 모를 때는 아래 순서로 확인한다. 첫 글의 글 ID는 `ASF-2027-002`이고 세 원고의 공통 `ref`는 `asf-project-introduction`이다.

1. Claude가 블로그의 원격 `main` 이력에서 푸시하려던 커밋의 SHA를 찾는다. 원격 최신 버전에서도 같은 `ref`나 주소를 쓰는 파일을 찾아 언어별로 승인한 원고와 대조한다.
2. 해당 커밋의 Pages 실행 상태를 확인한다. 실행이 취소됐다면 다시 푸시하지 않고 같은 글을 포함한 후속 실행부터 찾는다. 현재 배포본의 SHA를 확인하고 다른 커밋을 배포했더라도 세 언어판이 승인본과 일치하는지 대조한다.
3. Codex가 세 주소에서 실제로 보이는 글을 대조한다. 주소가 열려도 언어가 다르거나 이전 본문이 남았으면 미완료로 기록한다. 원격 이력이나 배포 상태를 확인하지 못하면 다시 푸시하지 않는다.

| 확인한 상태 | 재개할 작업 |
|---|---|
| 원격 이력과 세 주소 모두에 새 글이 없음 | 원격 기준 커밋과 승인본이 그대로면 준비한 커밋을 푸시한다. 원격이 바뀌었으면 새 기준에서 2.2절의 빌드와 검토를 다시 거친다. |
| 다른 SHA로 같은 글이 이미 올라감 | 세 언어의 파일이 모두 일치하면 그 SHA로 빌드 상태를 조회한다. 같은 글을 다시 커밋하지 않는다. |
| 원격에 일부 파일만 있거나 공개본과 이력이 맞지 않음 | 푸시를 보류한다. 누락과 후속 변경을 구분하고 원인이 밝혀진 뒤 필요한 차이만 검토한다. |
| 원격에 글이 있고 빌드가 대기 중이거나 실행 중임 | 해당 실행이 끝날 때까지 기다린다. |
| 원격에 글이 있지만 실행 상태를 알 수 없음 | 브랜치와 SHA를 대조하고 상태를 다시 조회한다. 실행이 시작되지 않았음을 확인하면 해당 커밋의 빌드부터 재개한다. |
| Pages 실행이 취소됐지만 승인본이 이미 배포됨 | 다시 푸시하지 않고 세 언어의 화면 확인과 결과 기록만 마친다. |
| Pages 실행이 취소되고 같은 글의 후속 실행이 대기 중이거나 진행 중임 | 후속 실행이 끝날 때까지 기다린 뒤 그 결과를 기준으로 재개할 단계를 고른다. |
| Pages 실행이 취소된 뒤 후속 실행이 없고 승인본도 배포되지 않음 | 취소된 실행의 SHA가 여전히 배포 대상일 때만 허용된 범위에서 같은 SHA의 빌드나 배포를 중단된 단계부터 재개한다. 다시 푸시하지 않는다. |
| 빌드나 배포가 실패함 | 일시적인 장애라면 후속 배포가 없는지 확인한 뒤 허용된 범위에서 같은 SHA의 실패한 작업을 재시도한다. 설정이나 파일 경로를 고쳐야 하면 2.2절부터 다시 검증한다. |
| 배포는 성공했지만 일부 주소나 내용이 다름 | 배포한 SHA와 생성 경로를 확인하고 해당 주소를 다시 조회한다. 경로나 메뉴 오류만 있으면 그 부분만 고쳐 2.2절을 다시 거친다. |
| 배포한 버전과 세 언어의 글이 모두 일치함 | 다시 푸시하지 않는다. 2.2절의 남은 화면 확인과 결과 기록만 마친다. |

본문을 정정할 때는 같은 글 ID로 이 저장소에 정정 PR을 연다. 세 언어판을 함께 검토하고 사실 확인과 독립 승인을 다시 거친다. 머지한 정정본을 기준으로 배포에 합의하고 기존 주소에서 바뀐 본문을 확인한다. 블로그 저장소에서 본문만 먼저 고치지 않는다.

## 6. 확인하지 못한 범위

첫 발행에서는 Pages 빌드가 성공해 실패 알림이 어디로 가는지와 실패 뒤에도 이전 배포가 유지되는지는 확인하지 못했다. 5절은 중단에 대비한 절차이며 실제 장애에서 복구를 시험한 결과는 없다. 일본어판의 읽는 시간을 계산하는 코드도 확인하지 못했다.
