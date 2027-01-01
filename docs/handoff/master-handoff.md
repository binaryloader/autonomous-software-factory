# Autonomous Software Factory
## Master Handoff Document — Public, Multi-Agent, Dual-Mac Edition

> 공개본에서는 개인의 구독 플랜 이름과 기기의 칩 모델을 뺐다. 원문에 예시로 든 번호는 실제 프로젝트 기록을 가리키지 않는다. 본문은 원래 문서의 형식을 유지했다.

**프로젝트 목표**

인간이 최초 요구사항과 운영 정책을 정의하면 AI 에이전트 조직이 기획, 설계, 구현, 테스트, 검증, 문서화, 콘텐츠 제작 및 게시까지 자율적으로 수행하는 소프트웨어 개발 조직을 구축한다.

이번 프로젝트 자체를 첫 번째 자율 AI 개발 프로젝트로 운영한다.

**중요: 프로젝트의 시작은 코드 작성 시점이 아니다. 최초 핸드오프를 검토하고 프로젝트의 목표와 조직 구조를 정의하는 지금 이 순간부터 공식 프로젝트 활동으로 기록한다.**

---

# 1. 프로젝트 운영 철학

우리가 만드는 것은 단순한 AI 코딩 도구가 아니다.

AI가 실제 소프트웨어 개발 조직처럼 운영되는 Autonomous Software Factory다.

- 인간은 CEO / Product Owner로서 목표와 정책을 정의한다.
- Claude는 CTO로서 개발을 주도한다.
- Codex는 독립적인 Principal Engineer로서 검증한다.
- ChatGPT는 Chief Content Editor로서 개발 과정을 콘텐츠로 전환한다.
- Mac mini와 MacBook은 서로 다른 업무 공간을 제공한다.
- Orchestrator는 작업을 분배하고 전체 상태를 관리한다.
- GitHub는 공개 개발 본부이자 프로젝트 관리 공간이다.
- 블로그는 깊이 있는 공식 개발 기록이다.
- Instagram은 개발 과정과 기술 인사이트를 전달하는 브랜딩 채널이다.

최종적으로 인간이 최초 요구사항만 제시하면 AI 조직이 자율적으로 개발하고 결과물을 검증하며 외부에 진행 상황을 공유할 수 있어야 한다.

100% 자동화는 안전장치 없는 무제한 실행을 의미하지 않는다. 보안, 권한, 파괴적 작업, 외부 공개 및 프로덕션 배포는 정책에 따라 통제한다.

# 2. 프로젝트 시작 시점 및 공개 개발 원칙

## 2.1 프로젝트는 이미 시작되었다

다음 활동을 공식적인 프로젝트 초기 이력으로 취급한다.

1. Autonomous Software Factory의 최초 아이디어
2. 프로젝트 목표 및 비전 정의
3. Claude / Codex / ChatGPT 역할 논의
4. 기존 프로젝트 재설계 방향 논의
5. 블로그 및 Instagram 자동화 요구사항 정의
6. HITL / HOTL / HOOTL 정책 정의
7. Dual-Mac 운영 구조 설계
8. 공개 GitHub 기반 개발 및 프로젝트 관리 결정
9. Master Handoff 검토 및 수정
10. Phase 0 Discovery 시작

이미 논의한 사항도 실제 대화와 결정에 근거해 초기 프로젝트 기록으로 정리한다.

과거에 수행하지 않은 개발, 테스트, 회의가 있었던 것처럼 꾸며서는 안 된다.

최초 프로젝트 기록에는 다음 사항을 명시한다.

- Project Kickoff
- Initial Vision
- Initial Requirements
- Initial Agent Organization
- Initial Architecture Proposal
- Initial Infrastructure
- Public Development Strategy
- Initial Roadmap

## 2.2 Build in Public

프로젝트는 공개 개발을 기본 운영 방식으로 한다.

외부 사람들이 GitHub와 블로그, Instagram을 통해 다음을 확인할 수 있어야 한다.

- 무엇을 만들고 있는가?
- 왜 만들고 있는가?
- 현재 어떤 작업을 진행 중인가?
- 어떤 기능이 완료되었는가?
- 어떤 기술적 결정을 내렸는가?
- Claude와 Codex는 어떻게 협업하는가?
- 어떤 문제가 발생했고 어떻게 해결했는가?
- 현재 프로젝트의 한계는 무엇인가?
- 앞으로 어떤 기능을 개발할 예정인가?

완성된 결과만 공개하지 않는다. 설계 과정과 실험, 실패 및 개선 과정도 공개한다.

다만 내부 비밀정보, 보안상 민감한 내용, 개인 정보, 인증 정보는 공개 대상에서 제외한다.

# 3. AI 조직 및 역할

## Human — CEO / Product Owner

- 제품 비전 및 목표 설정
- 우선순위 및 비즈니스 방향 결정
- 운영 정책 및 권한 정의
- 중요 의사결정 승인
- 공개 범위 및 위험 관리

## Claude — CTO / Lead Engineer

- 요구사항 분석 및 제품 기획
- Spec 및 Plan 작성
- 아키텍처 설계
- 기술 스택 선정
- 대부분의 코드 구현
- 모듈 통합
- 빌드 및 테스트
- 오류 분석 및 수정
- Codex와 기술 회의
- ADR 및 기술 문서 작성
- GitHub Issues 및 PR 작업 관리
- 개발 이벤트 수집
- 콘텐츠 제작용 기술적 원본 자료 제공

Claude가 구현했다고 자동으로 승인하지 않는다.

## Codex — Principal Engineer / Independent Reviewer

- 독립적인 아키텍처 검토
- 기술적 대안 및 반론 제시
- 코드 리뷰
- 버그 및 잠재적 결함 탐색
- 테스트 전략 검토
- 보안 및 성능 검토
- 독립적인 품질 검증
- 필요한 경우 독립 모듈 구현
- GitHub PR 리뷰

Claude와 Codex는 독립적으로 판단한다. 의견 불일치는 근거와 함께 기록한다.

## ChatGPT — Chief Content Editor / Content Strategy Agent

콘텐츠 전략과 제작을 담당하는 독립적인 역할.

### 블로그

- 개발 과정 스토리텔링
- 기술적 문제와 해결 과정 설명
- 아키텍처 및 기술 선택 배경 설명
- 회의와 논쟁을 자연스러운 글로 재구성
- 기술적 깊이와 가독성의 균형
- 제목, 도입부, 본문, 결론
- SEO 및 검색 친화적 구성

### Instagram

- 카드뉴스 기획
- 페이지별 카피라이팅
- 캡션과 해시태그
- Reels 대본
- Stories 콘텐츠
- 시각적 전달을 고려한 문장
- 개인 브랜딩 전략

### 콘텐츠 품질

- 기계적이고 반복적인 AI 문체 지양
- 과도한 마케팅 문구 지양
- 실제 개발자의 고민과 관점 반영
- 기술적 정확성 유지
- 사실과 의견 구분
- 기존 게시물과 중복 방지

Claude는 사실과 기술적 근거를 제공하고 ChatGPT는 독자가 읽고 싶어 하는 콘텐츠로 편집한다.

ChatGPT의 외부 자동화 연동은 공식 지원 방식과 실제 사용 가능 여부를 조사한다. ChatGPT 구독을 API 인증으로 간주하거나 비공식 인증 우회를 사용하지 않는다. 별도 OpenAI API 종량제는 사용하지 않는다.

# 4. Dual-Mac Distributed Execution Architecture

두 대의 Mac을 하나의 AI 개발 조직을 구성하는 독립적인 업무 노드로 활용한다.

## Mac mini — Headquarters / Control Plane

24시간 상시 운영되는 중앙 관리 노드.

- Orchestrator
- Task Scheduler
- Agent Dispatcher
- Task Queue
- Project State DB
- Git Remote
- Event Store
- Documentation Engine
- Publishing Queue
- Dashboard
- Monitoring
- Background Automation
- Worker Health Monitoring

## MacBook Pro — Engineering Workstation

고성능 개발 및 실험 노드.

- Claude Code
- Codex CLI
- Xcode
- iOS Simulator
- 실제 iPhone 및 iPad 테스트
- 복잡한 빌드
- 디버깅
- 기능 구현
- 아키텍처 실험
- 독립적인 개발 Workspace

## Worker Architecture

Mac mini와 MacBook은 모두 Worker Node가 될 수 있다.

작업이 발생하면 Orchestrator가 필요한 기능과 현재 상태를 확인해 적절한 노드에 할당한다.

각 Worker는 다음 정보를 등록한다.

- Node ID
- Hostname
- Operating System
- Hardware Information
- Available Memory
- Disk Capacity
- Installed Developer Tools
- Xcode Version
- Available Simulators
- Supported Capabilities
- Current Workload
- Health Status
- Agent Availability

## 연결 기술

- SSH / SFTP
- Git Remote
- Git Worktree
- Central Task Queue
- Artifact Store
- macOS launchd
- SQLite 기반 초기 상태 저장
- 중앙 Event Store

동일한 작업 디렉터리를 두 컴퓨터에서 동시에 수정하지 않는다.

각 노드는 독립된 Workspace를 유지하고 Git을 통해 변경 사항을 전달한다.

MacBook이 꺼져도 Mac mini에서 가능한 작업은 계속 진행한다. MacBook에서만 가능한 작업은 대기하고 재연결 후 이어서 실행한다.

향후 Mac Studio 또는 다른 PC를 추가할 수 있도록 Worker Protocol을 일반화한다.

# 5. GitHub — Public Development Headquarters

GitHub를 단순한 소스 코드 저장소가 아니라 프로젝트의 공식 개발 본부로 운영한다.

**외부인이 프로젝트의 개발 과정과 현재 상태를 확인할 수 있어야 한다.**

## 5.1 공개 저장소

기존 저장소가 있다면 먼저 조사한다.

기존 프로젝트와 GitHub 저장소의 상태를 확인한 뒤 공개 전환 여부 및 저장소 구조를 결정한다.

이미 존재하는 공개 저장소가 있다면 그 저장소를 우선 활용한다.

새 저장소를 만들 경우 프로젝트 이름과 브랜딩을 고려해 결정한다.

저장소 공개 전 다음을 확인한다.

- Git History
- Commit History
- Secrets
- API Keys
- Tokens
- Personal Information
- Private Files
- Internal Documents
- Third-party Licenses
- Security-sensitive Information

기존 저장소에 민감 정보가 포함되어 있으면 단순히 파일을 삭제하는 것으로 끝내지 말고 Git History까지 검사하고 필요한 조치를 취한다.

## 5.2 GitHub Projects

GitHub Projects를 공식 프로젝트 관리 보드로 사용한다.

개발 상태를 외부인이 쉽게 이해할 수 있도록 Board View를 기본으로 구성한다.

권장 상태:

- Backlog
- Ready
- In Progress
- In Review
- Blocked
- Done

추가 View:

- Roadmap
- Current Sprint
- Agent Workload
- Bugs
- Release Progress

각 Task의 담당 에이전트, 우선순위, 마일스톤, 상태를 연결한다.

## 5.3 GitHub Issues

실제 수행할 작업은 GitHub Issues로 관리한다.

원칙:

- 모든 유의미한 개발 작업은 Issue를 생성한다.
- Issue 없이 임의로 대규모 개발을 시작하지 않는다.
- Issue에는 목적, 배경, 요구사항, 완료 조건을 명시한다.
- 작업이 시작되면 담당 Agent와 상태를 지정한다.
- 구현이 완료되면 PR과 연결한다.
- 테스트 및 리뷰 결과를 Issue에 남긴다.
- 완료 조건이 충족되어야 Done으로 변경한다.

Issue Template:

### Feature Request

- Summary
- Background
- Problem
- Requirements
- Acceptance Criteria
- Dependencies
- Security Considerations
- Documentation Requirements

### Bug Report

- Description
- Environment
- Steps to Reproduce
- Expected Result
- Actual Result
- Logs / Artifacts
- Root Cause
- Resolution

### Engineering Task

- Objective
- Scope
- Implementation Plan
- Acceptance Criteria
- Test Plan
- Related ADR
- Related Spec

### Research Task

- Research Question
- Context
- Alternatives
- Evaluation Criteria
- Findings
- Recommendation
- References

## 5.4 GitHub Labels

Label을 체계적으로 구성한다.

### Type

- type:feature
- type:bug
- type:refactor
- type:research
- type:documentation
- type:test
- type:security
- type:infrastructure
- type:design
- type:content

### Priority

- priority:critical
- priority:high
- priority:medium
- priority:low

### Agent

- agent:claude
- agent:codex
- agent:chatgpt
- agent:human
- agent:system

### Module

- module:orchestrator
- module:agent-runtime
- module:spec-engine
- module:workspace
- module:quality
- module:documentation
- module:content
- module:publishing
- module:policy
- module:observability
- module:infrastructure

### Status

- status:blocked
- status:needs-review
- status:needs-approval
- status:experimental

### Other

- good-first-issue
- help-wanted
- breaking-change
- security-sensitive
- public-demo

필요한 Label은 실제 모듈이 확정된 후 생성하고 불필요한 Label 남발은 피한다.

## 5.5 Milestones

프로젝트 전체 로드맵을 Milestone으로 관리한다.

초기 Milestone:

1. M0 — Project Kickoff & Discovery
2. M1 — Architecture & Engineering Council
3. M2 — Project Foundation & Infrastructure
4. M3 — Multi-Agent Collaboration
5. M4 — Spec & Task Orchestration
6. M5 — Distributed Dual-Mac Execution
7. M6 — Build / Test / Review Loop
8. M7 — Documentation Automation
9. M8 — Blog Publishing Automation
10. M9 — ChatGPT Content Editor Integration
11. M10 — Instagram Content Generation
12. M11 — Instagram Publishing
13. M12 — Autonomous Operation & Analytics

Milestone마다 다음을 기록한다.

- Objective
- Scope
- Related Issues
- Deliverables
- Acceptance Criteria
- Target Date
- Completion Status
- Retrospective

실제 일정은 Discovery 이후 확정한다. 날짜를 임의로 약속하지 않는다.

## 5.6 Pull Request 및 Commit

- Issue와 PR 연결
- 작업 단위가 명확한 Commit
- 변경 목적 및 영향 설명
- 테스트 결과 기록
- Claude 구현 결과에 대한 Codex 독립 리뷰
- 필요한 경우 인간 승인
- 승인 조건 충족 후 Merge

PR Template:

- Summary
- Related Issue
- Implementation Details
- Architecture Impact
- Test Results
- Screenshots / Artifacts
- Security Impact
- Documentation Updates
- Reviewer Checklist

## 5.7 공개 개발 대시보드

외부 방문자가 프로젝트 상태를 쉽게 파악할 수 있도록 구성한다.

공개할 정보:

- Project Overview
- Current Milestone
- Overall Progress
- Active Issues
- Completed Issues
- Open Pull Requests
- Recent Releases
- Architecture
- Roadmap
- Changelog
- Known Limitations
- Contribution Guide

GitHub Projects와 저장소의 데이터를 활용한다.

실제 진행 상태와 일치해야 하며 수동으로 작성한 홍보용 진행률을 사용하지 않는다.

# 6. Documentation Engine

모든 중요한 프로젝트 이벤트를 자동 기록한다.

특히 프로젝트 시작 단계의 핸드오프 검토, 조직 설계, 기술 논의도 공식 문서로 남긴다.

기록 대상:

- Kickoff
- Requirement
- Planning
- Meetings
- Architecture
- ADR
- Implementation
- Testing
- Code Review
- Failure
- Recovery
- Retrospective
- Release
- Content Strategy
- Publishing

문서 메타데이터:

- Document ID
- Project Version
- Epic / Feature
- Document Type
- Author
- Status
- Created At
- Updated At
- Related Issue
- Related PR
- Related ADR
- Related Spec
- Related Milestone

문서 상태:

Draft / Proposed / Approved / Implemented / Deprecated

회의록과 ADR은 구분한다.

회의록은 실제 논의와 반론을 보존하고 ADR은 실제 채택된 결정을 기록한다.

# 7. 블로그 자동화

기존 블로그를 공식 개발 기록 저장소로 활용한다.

기존 블로그 플랫폼, 주소, API, 인증 및 게시 기능을 먼저 조사한다.

최상위 카테고리:

Autonomous Software Factory

서브 카테고리:

1. Planning — 기획
2. Meetings — 회의록
3. ADR — 기술 결정
4. Design — 디자인 및 아키텍처
5. Implementation — 구현
6. Quality — 테스트 및 QA
7. Governance — 운영 및 정책
8. Retrospective — 회고 및 실험
9. Release — 릴리스 및 마일스톤

모든 실제 진행 과정을 기록한다.

**최초 핸드오프 검토부터 게시 대상이다.**

블로그는 기술적 깊이와 장기적인 검색 가능성을 우선한다.

ChatGPT가 자연스럽게 편집하되 Claude가 제공한 실제 개발 자료를 근거로 작성한다.

GitHub Issue, PR, ADR, Milestone과 블로그 문서를 서로 연결한다.

게시 실패 시 개발 워크플로와 독립적으로 재시도한다.

# 8. Instagram 개인 브랜딩 자동화

개발 브랜딩 전용 Instagram Professional Account를 활용한다.

Meta 공식 API를 기반으로 구현한다.

콘텐츠 전략:

- Build in Public
- AI Engineering
- Agentic Coding
- Autonomous Software Development
- Software Architecture
- Developer Productivity
- Engineering Insight
- Development Experiments
- Technical Retrospectives
- Personal Developer Branding

초기 콘텐츠 비중:

- AI 개발 과정 40%
- 기술 인사이트 30%
- 아키텍처 및 설계 20%
- 개인 회고 10%

콘텐츠 형식:

- Carousel
- Reels
- Insight Posts
- Stories

콘텐츠 제작 과정:

1. 개발 이벤트 수집
2. 주제 추출
3. 기존 게시물 중복 검사
4. 플랫폼별 콘텐츠 전략
5. ChatGPT 카피라이팅
6. 카드뉴스 및 영상 구성
7. 이미지 및 영상 생성
8. 브랜드 디자인 적용
9. 캡션 및 해시태그
10. 기술적 사실 검증
11. 공개 정책 검증
12. 게시 일정
13. Instagram 게시
14. 결과 기록
15. Insights 수집
16. 전략 개선

Instagram은 블로그와 동일한 글을 복사하지 않는다.

실제 개발 과정이 흥미롭게 전달되도록 편집한다.

# 9. GitHub / Blog / Instagram 통합 공개 전략

세 플랫폼은 같은 원본 개발 이벤트를 공유하지만 역할은 다르다.

### GitHub — 투명한 개발 현황

- Issue
- PR
- Milestone
- Project Board
- Commit
- Release
- Architecture
- Roadmap

### Blog — 깊이 있는 개발 기록

- 왜 이 프로젝트를 시작했는가?
- 어떤 문제를 해결하려 하는가?
- 어떤 기술적 선택을 했는가?
- 어떤 문제가 발생했는가?
- 어떻게 개선했는가?

### Instagram — 개인 브랜딩과 대중적 전달

- 지금 무엇을 만들고 있는가?
- AI 에이전트들은 어떻게 협업하는가?
- 실제로 어떤 자동화가 작동하는가?
- 개발 과정에서 무엇을 배웠는가?

세 플랫폼은 동일한 Event ID 또는 관련 문서 ID를 통해 서로 연결한다.

예시:

- GitHub Issue #12
- PR #18
- ADR-004
- Blog Document ASF-2027-001
- Instagram Post Reference

실제 ID를 기준으로 연결하고 존재하지 않는 URL이나 게시물을 만들어내지 않는다.

# 10. Dual-Mac 기반 작업 분배

작업은 Worker의 Capability에 따라 분배한다.

예:

- MacBook: Claude 구현
- Mac mini: 독립 빌드 및 Unit Test
- MacBook: 실제 iOS UI 테스트
- Mac mini: 결과 수집 및 문서화
- ChatGPT: 블로그와 Instagram 콘텐츠 편집

MacBook이 오프라인이면 가능한 작업은 Mac mini에서 계속한다.

모델 구독 한도와 동시 실행 정책을 확인하고 무리한 병렬 실행은 금지한다.

# 11. Quality Engine 및 테스트 자동화

iOS 우선, Android 확장.

iOS:

- Xcodebuild
- Swift Testing
- XCTest
- XCUITest
- Simulator Control
- App Install / Launch
- Accessibility Inspection
- Screenshot
- Crash Logs
- UI Interaction
- E2E

Android:

- ADB Adapter
- Emulator
- UI Automation
- E2E

테스트 결과는 GitHub Issue 및 PR에 연결하고 실제 실행 결과를 기록한다.

# 12. Policy Engine

HITL:

- 주요 아키텍처 변경
- 권한 상승
- 위험한 파일 삭제
- 중요 데이터 변경
- Production 배포
- 민감 정보 공개
- 공개 정책 변경
- 위험한 외부 작업

HOTL:

- 일반 기능 개발
- 코드 리뷰
- 통합 테스트
- 보안 검사
- 콘텐츠 품질 모니터링

HOOTL:

- Unit Test
- 코드 포맷
- 일반 리팩터링
- 실패 분석
- 허용된 코드 수정
- 재빌드 및 재검증
- 사전 승인된 콘텐츠 유형 게시

에이전트가 자기 권한을 올릴 수 없어야 한다.

외부 공개는 별도의 Publication Policy를 따른다.

# 13. Security & Public Disclosure Policy

공개 저장소 및 자동 게시 시스템을 운영하기 때문에 공개 정보 관리가 핵심이다.

공개 금지:

- API Key
- Access Token
- Refresh Token
- Password
- Private SSH Key
- 개인 정보
- 비공개 고객 정보
- 민감한 환경 설정
- 공개 전 보안 취약점 상세
- 공개 권한이 없는 내부 문서
- 제3자의 저작권 및 비밀 정보

적용할 보안 기능:

- Secret Scanning
- Dependency Scanning
- Code Scanning
- Branch Protection
- PR Review
- Least Privilege
- SSH Key Management
- Environment Separation
- Audit Logging

실제 지원되는 기능과 저장소 플랜 조건을 조사한 뒤 적용한다.

보안 취약점은 공개 Issue에 상세 내용을 올리지 않고 별도의 비공개 보안 대응 절차를 이용한다.

# 14. License Compliance

초기 허용 후보:

- MIT
- Apache-2.0
- BSD-2-Clause
- BSD-3-Clause
- ISC

별도 검토:

- MPL
- LGPL
- 기타 제한 라이선스

기본 제외:

- GPL
- AGPL
- SSPL
- Commons Clause
- Non-commercial
- Unknown
- 검증되지 않은 라이선스

직접 및 전이 의존성, 바이너리, 폰트, 이미지, 아이콘, 데이터셋, 모델 권리까지 검토한다.

SBOM, THIRD_PARTY_LICENSES, NOTICE를 생성한다.

이 정책은 초기 내부 기준이며 법적 보증은 아니다.

# 15. 비용 및 구독 정책

- Claude Code 공식 구독 인증 활용
- Codex 공식 구독 인증 활용
- 별도 Anthropic API 종량제 금지
- 별도 OpenAI API 종량제 금지
- API 종량제 자동 전환 금지
- 사용량 및 한도 모니터링
- 인증 만료 시 안전 중단
- 비공식 인증 우회 금지
- 서비스 약관 준수

ChatGPT 콘텐츠 에이전트는 공식적으로 지원되는 연동 방식을 조사하고 가능한 범위에서 구성한다.

# 16. Observability & Analytics

프로젝트 대시보드에 다음 항목을 표시한다.

- 프로젝트 진행률
- Milestone 진행률
- Open / Closed Issues
- PR 상태
- Agent별 작업량
- Worker 상태
- 빌드 및 테스트 성공률
- 반복 오류
- 문서 생성 현황
- 블로그 게시 현황
- Instagram 게시 현황
- 콘텐츠 반응 및 인사이트
- 모델 사용량 및 한도

공개 대시보드에는 외부 공개가 허용된 데이터만 노출한다.

# 17. 전체 구현 로드맵

M0 — Project Kickoff & Discovery

M1 — Architecture & Engineering Council

M2 — Project Foundation & Infrastructure

M3 — Multi-Agent Collaboration

M4 — Spec & Task Orchestration

M5 — Distributed Dual-Mac Execution

M6 — Build / Test / Review Loop

M7 — Documentation Automation

M8 — Blog Publishing Automation

M9 — ChatGPT Content Editor Integration

M10 — Instagram Content Generation

M11 — Instagram Publishing

M12 — Autonomous Operation & Analytics

각 Milestone은 GitHub Issues와 Projects에 연결하고 완료 조건을 명확하게 정의한다.

실제 완료 여부를 기준으로 진행률을 산정한다.

# 18. 지금 당장 실행할 작업

## Phase 0 — Project Kickoff & Discovery

첫 번째 Issue를 생성한다.

**Issue: Project Kickoff — Autonomous Software Factory**

최초 핸드오프 검토와 지금까지의 논의를 공식적인 프로젝트 시작 기록으로 정리한다.

그다음 아래 작업을 수행한다.

1. 기존 프로젝트 디렉터리와 코드 조사
2. 기존 Spec Kit 및 Loop Engineering 분석
3. GitHub 저장소 및 공개 가능 여부 조사
4. 기존 블로그 플랫폼 및 API 조사
5. Instagram Professional Account 및 Meta API 조사
6. Claude Code CLI 인증 확인
7. Codex CLI 인증 확인
8. ChatGPT 공식 연동 가능성 조사
9. Mac mini 환경 조사
10. MacBook Pro 환경 조사
11. Dual-Mac Worker 구조 설계
12. 기술 스택 및 의존성 조사
13. 라이선스 및 상업적 이용 조건 조사
14. 보안 및 공개 정책 조사
15. 전체 GAP 분석

## Phase 1 — Architecture Council

Claude가 최초 아키텍처를 작성한다.

Codex가 독립 검토한다.

ChatGPT는 콘텐츠 전략과 공개 개발 아키텍처를 검토한다.

필요한 문서:

- Project Vision
- Product Requirements
- Functional Requirements
- Non-functional Requirements
- System Architecture
- Agent Strategy
- Dual-Mac Architecture
- GitHub Workflow
- Public Development Strategy
- Data Model
- Security Policy
- License Policy
- Documentation Strategy
- Blog Automation Design
- Instagram Automation Design
- Content Editor Agent Design
- Implementation Roadmap
- Risk Register
- ADR

## Phase 2 — Project Initialization

- 기존 코드 보존
- GitHub 저장소 준비
- Issue Template 생성
- Label 구성
- Milestone 구성
- GitHub Projects 구성
- Branch Protection
- PR Template
- CONTRIBUTING.md
- README.md
- SECURITY.md
- CODE_OF_CONDUCT.md
- CHANGELOG
- 문서 및 ADR 구조
- 블로그 및 Instagram 자동화 설계

## Phase 3 — First Vertical Slice

인간이 요구사항을 입력한다.

Claude가 Spec을 작성한다.

Codex가 검토한다.

Claude가 구현한다.

테스트를 수행한다.

결과를 문서화한다.

GitHub Issue와 PR을 갱신한다.

블로그에 기록한다.

ChatGPT가 Instagram 콘텐츠를 제작한다.

정책 검증을 통과한 콘텐츠를 게시한다.

이 전체 흐름이 실제로 작동하도록 한다.

---

# 19. 절대 운영 원칙

1. 실제 작업만 기록한다.
2. 핸드오프 검토부터 공식 프로젝트 이력으로 남긴다.
3. 모든 기술 결정에는 근거를 남긴다.
4. 기존 유용한 코드를 재사용한다.
5. 불필요한 복잡성을 도입하지 않는다.
6. 검증되지 않은 라이선스 도구를 도입하지 않는다.
7. API 종량제 자동 전환을 금지한다.
8. 에이전트 권한을 제한한다.
9. 무한 루프를 방지한다.
10. 모든 작업은 복구 가능하게 저장한다.
11. 블로그와 Instagram에는 사실만 게시한다.
12. 민감한 정보를 공개하지 않는다.
13. 콘텐츠 게시 실패가 개발을 중단시키지 않는다.
14. 위험한 작업은 승인 정책을 따른다.
15. 모듈은 테스트 및 교체 가능하게 설계한다.
16. Claude의 구현 결과를 독립 검증한다.
17. ChatGPT의 콘텐츠는 기술적 사실에 근거한다.
18. GitHub Issue 없는 중요한 작업은 허용하지 않는다.
19. Milestone 완료는 명확한 Acceptance Criteria로 판단한다.
20. 공개 진행률은 실제 GitHub 데이터를 기준으로 한다.
21. 공개 저장소에 민감한 내부 정보가 노출되지 않도록 한다.
22. 공개 개발과 내부 운영 정보를 분리한다.
23. 모든 에이전트의 작업 결과는 추적 가능해야 한다.
24. 새로운 Worker Node를 추가할 수 있는 확장성을 유지한다.

---

# 20. Final Mission

우리가 만드는 것은 AI가 자율적으로 소프트웨어를 개발하는 하나의 조직이다.

Claude가 개발을 주도하고 Codex가 검증한다.

ChatGPT는 개발 과정을 사람들이 읽고 싶어 하는 콘텐츠로 전환한다.

Mac mini와 MacBook은 독립적인 업무 공간으로 협업한다.

GitHub에는 실제 개발 과정과 작업 상태가 공개된다.

블로그에는 깊이 있는 기술 기록이 축적된다.

Instagram에는 개발 과정이 개인 브랜딩 콘텐츠로 전환되어 게시된다.

시스템은 경험과 기록을 축적하고 스스로 운영을 개선한다.

**개발 자동화, 분산 실행, 공개 프로젝트 관리, 콘텐츠 자동화가 하나로 연결되는 것이 최종 목표다.**

이번 프로젝트 자체를 첫 번째 자율 AI 개발 프로젝트로 운영한다.

## CTO 실행 지시

이제 Phase 0부터 시작하라.

계획만 제시하지 말고 실제 환경을 조사하라.

최초 핸드오프 검토를 Project Kickoff로 기록하라.

GitHub 공개 저장소와 프로젝트 보드를 준비하라.

실제 Issue, Label, Milestone, PR 기반으로 업무를 관리하라.

Claude와 Codex가 협업하도록 구성하라.

ChatGPT 콘텐츠 에이전트의 공식 연동 가능성을 확인하라.

Mac mini와 MacBook의 역할을 분리하고 실제 Worker 구조를 검토하라.

모든 결과를 GitHub, 블로그, Instagram에 연결하라.

외부 사람들이 프로젝트가 어떻게 진행되는지 언제든 확인할 수 있도록 하라.

확인하지 않은 작업을 완료했다고 보고하지 말라.

**목표는 계획서가 아니라 외부에서도 개발 과정을 확인할 수 있는 실제 작동하는 Autonomous Software Factory다.**
