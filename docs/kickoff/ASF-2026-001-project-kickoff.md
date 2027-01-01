---
document_id: ASF-2026-001
project_version: 0.0.0
epic: "M0: Project Kickoff & Discovery"
document_type: Kickoff
author: Codex
status: Proposed
created_at: 2026-12-31
updated_at: 2027-01-01
related_adr:
related_spec:
related_milestone: "M0: Project Kickoff & Discovery"
---

# Project Kickoff: Autonomous Software Factory

2026-12-31에 Claude가 [핸드오프](../handoff/master-handoff.md)를 검토하면서 프로젝트를 시작했다. 같은 날 Phase 0 조사에 착수했다.

## 1. 기록의 근거

| 근거 | 내용과 위치 | 비고 |
|---|---|---|
| [핸드오프 공개본](../handoff/master-handoff.md) | 초기 요구사항과 설계 제안 | 공개본의 편집 범위는 첫머리에 표시 |
| 추가 요구사항과 운영 결정 | 이 문서 5절 | 2026-12-31 기준 |
| 킥오프 이후의 논의 | [Engineering Council 1 회의록](../meetings/ASF-2026-002-engineering-council-1.md) | 이 문서 12절의 미결 사항과 후속 판단 |

3절은 핸드오프 2.1절을 근거로 정리했다. 별도로 확인하지 못한 활동 날짜는 적지 않았다.

## 2. Project Kickoff

| 항목 | 내용 |
|---|---|
| 시작일 | 2026-12-31 |
| 시작 활동 | Master Handoff 검토, Phase 0 Discovery |
| 킥오프 당시 마일스톤 | M0: Project Kickoff & Discovery |

킥오프에 참여한 에이전트는 Claude뿐이었다. Codex는 이후 독립 리뷰와 이 공개 기록의 작성을 맡았다.

## 3. 초기 이력

핸드오프 2.1절은 다음 열 가지 활동을 프로젝트의 초기 이력으로 정했다.

| 번호 | 활동 | 근거 |
|---|---|---|
| 1 | Autonomous Software Factory의 최초 아이디어 | 핸드오프 2.1절 |
| 2 | 프로젝트 목표와 비전 정의 | 핸드오프 2.1절 |
| 3 | Claude, Codex, ChatGPT 역할 논의 | 핸드오프 2.1절 |
| 4 | 기존 프로젝트 재설계 방향 논의 | 핸드오프 2.1절 |
| 5 | 블로그와 Instagram 자동화 요구사항 정의 | 핸드오프 2.1절 |
| 6 | HITL, HOTL, HOOTL 정책 정의 | 핸드오프 2.1절 |
| 7 | Dual-Mac 운영 구조 설계 | 핸드오프 2.1절 |
| 8 | 공개 GitHub 기반 개발과 프로젝트 관리 결정 | 핸드오프 2.1절 |
| 9 | Master Handoff 검토와 수정 | 수정은 핸드오프에 적혀 있다. 검토는 2026-12-31에 했다. |
| 10 | Phase 0 Discovery 시작 | 2026-12-31에 시작했다. |

## 4. Initial Vision

최초 요구사항과 운영 정책을 바탕으로 소프트웨어를 기획하고 설계하는 AI 에이전트 조직을 만든다. 이 조직은 구현과 테스트, 독립 검증을 맡고 개발 과정을 문서와 콘텐츠로 만들어 게시한다.

- 첫 적용 대상으로 이 프로젝트를 택했다.
- 개발 자동화, 분산 실행, 공개 프로젝트 관리, 콘텐츠 자동화를 하나로 연결한다.
- 권한 변경과 삭제, 배포, 외부 공개에는 보안 정책을 적용한다.
- 설계와 실험에서 실패한 이유와 이후에 고친 내용도 기록한다.

## 5. 핸드오프 검토 뒤의 요구사항과 결정

2026-12-31에 정리한 추가 요구사항과 운영 기준이다. 1번과 2번은 당시의 기능 요구사항이다. 구체적인 구현 범위는 확정되지 않았다.

| 번호 | 내용 |
|---|---|
| 1 | Higgsfield로 제작한 영상을 Instagram에 게시할 수 있도록 연동한다. |
| 2 | 기존 비공개 프로젝트에서 계획한 iOS 디버깅과 개발 도구의 기능을 모두 지원한다. |
| 3 | 기존 비공개 프로젝트 자체는 필요하지 않으면 넣지 않아도 된다. |
| 4 | Instagram 공식 API가 지원하지 않는 게시 기능은 브라우저에서 직접 조작해도 된다. |
| 5 | 에이전트가 작업에 맞는 모델과 추론 수준(`effort`)을 고른다. 선택 기준을 설계에 반영한다. |
| 6 | 프로젝트의 저장소 이름은 `autonomous-software-factory`로 정했다. |
| 7 | 개발 초기부터 저장소와 프로젝트 보드를 공개한다. |
| 8 | 문서와 이슈, PR은 한국어로 작성한다. README는 영어판도 제공한다. |

4번은 운영 정책상 허용한 범위다. 브라우저 자동 조작이 서비스 약관에 맞는지는 당시 확인하지 못했다. Claude는 공식 API를 우선 사용하고 대체 경로에는 감독이 필요한 등급(HOTL)을 적용하자고 제안했다. 킥오프 당시 이 제안은 승인 대기 상태였고 M11에서 검토할 예정이었다.

이후 [Engineering Council 1 회의록](../meetings/ASF-2026-002-engineering-council-1.md) 3.2절과 4절, 5절에서 대체 경로의 검토 조건을 정했다. 공식 API로 충족할 수 없는 요구가 실제로 확인될 때까지 브라우저 자동 조작을 구현하지 않기로 했다.

## 6. Initial Requirements

근거 열에서 문서 이름을 생략한 절 번호는 핸드오프를 가리킨다.

| 영역 | 요구 | 근거 |
|---|---|---|
| 조직 | 개발을 주도하는 역할과 검증, 콘텐츠 편집을 구분한다. | 3절 |
| Dual-Mac 실행 | Mac mini가 작업을 관리한다. 두 Mac은 각자 실행할 수 있는 작업을 맡는다. | 4절, 10절 |
| GitHub | 이슈에서 시작한 작업을 PR과 연결하고 보드에 진행 상황을 표시한다. | 5절 |
| Documentation Engine | 각 기록에 작성자, 상태와 관련 작업을 남긴다. | 6절 |
| 블로그 | 개발 과정과 기술 선택의 근거를 기존 블로그에 게시한다. | 7절 |
| Instagram 자동화 | Meta 공식 API로 게시한다. Higgsfield 영상 연동은 추가 요구사항이다. | 8절, 이 문서 5절의 1번 |
| 통합 공개 전략 | 하나의 개발 사건에서 나온 게시물을 공통 식별자로 연결한다. | 9절 |
| Quality Engine | iOS부터 지원하고 Android로 확장한다. iOS 개발 도구는 추가 요구사항이다. | 11절, 이 문서 5절의 2번 |
| Policy Engine | 승인이나 감독이 필요한 작업과 자동 실행할 작업을 구분한다. | 12절 |
| 보안 | 공개 금지 항목과 저장소 보호 수단을 정한다. | 13절 |
| 라이선스 | 의존성의 이용 조건을 검토하고 SBOM과 고지 자료를 남긴다. | 14절 |
| 비용 | Claude와 Codex를 공식 구독 범위에서 사용하고 API 종량제 전환을 막는다. | 15절 |
| 관측 | 작업 진척도와 빌드 결과, 게시 실적과 사용량을 추적한다. | 16절 |
| 모델과 추론 수준 | 작업에 맞는 모델과 추론 수준을 고른다. | 이 문서 5절의 5번 |

## 7. Initial Agent Organization

| 담당 | 역할 | 맡는 일 |
|---|---|---|
| 제품 기획 | CEO, Product Owner | 목표와 우선순위, 운영 정책과 권한 범위 설정, 주요 결정의 승인 |
| Claude | CTO, Lead Engineer | 기획부터 구현과 시험까지 주도하고 기술 문서와 GitHub 작업 관리 |
| Codex | Principal Engineer, Independent Reviewer | 설계와 코드 검토, 결함 탐색과 품질 검증 |
| ChatGPT | Chief Content Editor, Content Strategy Agent | 채널별 콘텐츠 기획과 편집 |

위 표는 핸드오프 당시의 역할 분담이다. Claude의 구현은 Codex가 별도로 검증하고 의견이 다르면 각자의 근거를 기록하기로 했다.

Claude가 제공한 기술 자료를 ChatGPT가 편집하는 방안을 제안했다. 공식 연동을 조사하되 ChatGPT 구독을 API 인증으로 간주하거나 인증 절차를 우회하지 않기로 했다.

이후 문서와 콘텐츠 집필은 Codex와 ChatGPT가 맡기로 했다. [문서 작성과 사실 확인의 분담](../adr/ADR-005-authorship.md)에 따라 공식 연동을 조사하는 동안 Codex CLI로 글을 쓴다. Claude가 사실관계를 확인하고 작성에 참여하지 않은 별도 Codex 세션이 검토한다.

## 8. Initial Architecture Proposal

핸드오프 18절은 M1의 Architecture Council에서 아래 제안을 검토하도록 했다. Claude가 아키텍처 초안을 작성하고 Codex가 독립적으로 검토한다. ChatGPT는 콘텐츠 전략과 공개 개발 아키텍처를 검토한다.

| 구성 요소 | 제안된 역할 |
|---|---|
| Orchestrator | 작업을 배정하고 진행 상황을 추적한다. |
| Task Queue, Task Scheduler, Agent Dispatcher | 대기 중인 작업의 실행 순서와 담당 노드를 정한다. |
| Project State DB, Event Store | 초기에는 SQLite에 작업 상태와 변경 이력을 남긴다. |
| Worker | 각 노드가 실행할 수 있는 작업을 등록하고 배정받은 작업을 실행한다. |
| Policy Engine | 작업별 승인 조건을 검사하고 에이전트의 자체 권한 확대를 막는다. |
| Quality Engine | 빌드와 테스트를 실행하고 기기에서 검증 자료를 수집한다. |
| Documentation Engine | 개발 이벤트를 관련 작업과 연결해 문서를 만든다. |
| Publishing Queue | 게시가 실패하면 개발 작업과 별도로 재시도한다. |
| Dashboard, Monitoring | 노드의 가용 여부와 작업 현황을 표시한다. |

핸드오프 5.4절의 모듈 후보는 `orchestrator`, `agent-runtime`, `spec-engine`, `workspace`, `quality`, `documentation`, `content`, `publishing`, `policy`, `observability`, `infrastructure`이다. M1에서 모듈을 정한 뒤 필요한 라벨을 만들기로 했다.

## 9. Initial Infrastructure

| 노드 | 제안된 역할 | 킥오프 시점에 확인한 것 |
|---|---|---|
| Mac mini | 작업 배정과 상태 관리 | 환경을 조사하지 못했다. |
| MacBook Pro | 구현, 빌드, iOS 테스트 | 개발 도구와 시뮬레이터의 준비 상태를 점검했다. |

노드마다 작업 디렉터리를 분리하고 Git으로 변경을 전달한다. 핸드오프 4절은 노드 연결과 작업 관리에 SSH와 SFTP, Git Remote, Git Worktree, 중앙 작업 큐, 산출물 저장소, macOS의 `launchd`, SQLite 기반 초기 상태 저장, 중앙 이벤트 저장소를 제시했다.

MacBook이 꺼지면 Mac mini가 처리할 수 있는 작업은 계속한다. 나머지는 재연결 뒤에 재개한다. 다른 컴퓨터도 같은 절차로 등록할 수 있게 Worker Protocol을 설계한다.

## 10. Public Development Strategy

| 채널 | 역할 | 킥오프 시점의 상태 |
|---|---|---|
| GitHub | 이슈와 PR을 연결해 작업 상태 추적 | 이슈와 보드로 진행 상황을 관리하기로 했다. |
| 블로그 | 기술 선택과 시행착오 기록 | [기존 블로그](https://blog.binaryloader.io)에 프로젝트 글을 올리기 전이었다. |
| Instagram | 개발 장면과 배운 점 공유 | 계정과 앱의 준비 여부를 확인하지 못했다. |

실제 이슈와 PR, 문서 ID를 기준으로 세 채널의 기록을 연결한다. 진행률은 GitHub에서 확인할 수 있는 작업 결과로 계산한다.

블로그와 Instagram에는 이 프로젝트의 개발 과정을 게시한다. 이후 [게시 정책](../adr/ADR-007-publishing.md)에서 다른 제품은 별도의 게시 지시가 있을 때만 다루기로 했다. 개인 정보와 인증 정보, 공개 권한이 없는 자료는 제외한다. 취약점은 비공개로 접수한다.

## 11. Initial Roadmap

| 마일스톤 | 이름 |
|---|---|
| M0 | Project Kickoff & Discovery |
| M1 | Architecture & Engineering Council |
| M2 | Project Foundation & Infrastructure |
| M3 | Multi-Agent Collaboration |
| M4 | Spec & Task Orchestration |
| M5 | Distributed Dual-Mac Execution |
| M6 | Build / Test / Review Loop |
| M7 | Documentation Automation |
| M8 | Blog Publishing Automation |
| M9 | ChatGPT Content Editor Integration |
| M10 | Instagram Content Generation |
| M11 | Instagram Publishing |
| M12 | Autonomous Operation & Analytics |

킥오프에서는 목표 날짜를 정하지 않았다. 조사 결과를 바탕으로 일정을 잡기로 했다.

## 12. 킥오프 당시 미결 사항과 후속 논의

킥오프에서 확정하지 못한 항목과 당시 검토 계획을 정리했다. 후속 논의는 [Engineering Council 1 회의록](../meetings/ASF-2026-002-engineering-council-1.md)의 절 번호로 연결했다.

| 미결 사항 | 당시 계획 | 후속 논의 |
|---|---|---|
| 프로젝트 라이선스 | M0에서 결정 | 3.1절과 8절 |
| 기존 비공개 프로젝트의 재사용 범위 | M1에서 ADR 작성 | 3.2절과 8절 |
| 에이전트의 PR 머지 권한 | M1에서 정책 설계 | 3.1절과 9절, 12절 |
| Mac mini 연결 방법 | M0에서 환경 조사 | 3.2절의 단일 노드 시험 제안 |
| Instagram 계정과 Meta 앱 준비 | M0에서 준비 상태 조사 | 3.2절의 계정 조사 |
| Loop Engineering의 의미와 조사 범위 | M0에서 명칭의 출처 조사 | 3.2절의 기능별 분석 제안 |
