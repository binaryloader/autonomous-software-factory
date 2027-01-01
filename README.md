# Autonomous Software Factory

[English](README.en.md)

Autonomous Software Factory는 요구사항과 운영 정책에 따라 소프트웨어를 스스로 기획하고 구현해 검증한 뒤 개발 과정을 기록하고 게시하는 AI 개발 조직을 만든다.

이 조직의 첫 개발 대상은 프로젝트 자체다. 요구사항 하나에서 출발해 어떤 코드를 왜 바꿨고 무엇을 근거로 승인했는지 개발 기록에서 추적할 수 있어야 한다.

현재 단계는 M0(Project Kickoff & Discovery)다. GitHub 작업을 지원하는 도구 세 가지를 구현했다. 이제 Phase 0의 남은 조사를 마치고 요구사항과 기존 구현의 차이를 분석할 계획이다. 이 분석을 바탕으로 Phase 1에서 아키텍처를 검토한다.

## 1. 역할과 구성

| 역할 | 목표 | 현재 |
|---|---|---|
| CEO, Product Owner | 목표와 우선순위, 허용할 작업의 범위 결정 | [승인 범위](docs/adr/ADR-008-delegation.md)와 [공개 기준](docs/adr/ADR-002-public-records.md) 정의 |
| Claude(CTO, Lead Engineer) | 요구사항 분석부터 통합까지 개발 주도, Codex의 변경 검토 | 조사, 도구 구현과 통합, 문서의 사실 확인 |
| Codex(Principal Engineer, Independent Reviewer) | 개발과 문서 작성, Claude의 변경 검토 | 코드와 문서 검토, 기술 문서 작성 |
| ChatGPT(Chief Content Editor, Content Strategy Agent) | 블로그와 Instagram 콘텐츠 기획과 편집 | 공식 연동 방식 조사 중, Codex CLI로 집필 |

[새 역할 분담](CONTRIBUTING.md#21-역할-분담과-적용-시점)은 개정안을 머지하고 별도 PR에서 검증한 뒤 새로 맡는 PR부터 적용한다.

작업을 맡은 에이전트가 산출물과 커밋 메시지, PR 본문을 직접 쓴다. 자기 Bot으로 브랜치를 푸시하고 PR을 열어 스레드에 답한다. Claude Bot이 연 PR은 Codex Bot이 리뷰하고 승인한다. Codex Bot이 연 PR은 Claude Bot이 리뷰하고 승인한다. 두 경우 모두 Claude Bot만 머지를 요청한다.

어느 한쪽의 작업에 딸리지 않은 이슈 본문, ADR, 회의록, 조사 문서, 블로그 원고는 Codex가 쓰고 Claude가 사실관계를 확인한다.

[킥오프 8절](docs/kickoff/ASF-2026-001-project-kickoff.md#8-initial-architecture-proposal)의 구성은 설계안이다.

| 구성 요소 | 설계안 | 현재 구현 범위 |
|---|---|---|
| Orchestrator와 작업 큐 | 두 Mac의 Worker에 작업을 배정하고 실행 순서 관리 | 자동 배정과 분산 실행은 미구현 |
| Quality Engine과 Policy Engine | 빌드와 테스트 결과를 수집하고 작업별 권한과 승인 조건 검사 | 도구 자체의 테스트와 GitHub 게시 전 검사 |
| Documentation Engine과 게시 큐 | 개발 기록을 문서와 채널별 콘텐츠로 만들고 게시 실패 시 별도 재시도 | GitHub에 올릴 글의 형식 검사와 게시 |
| 대시보드와 모니터링 | 노드 상태와 작업 진행 상황 표시 | 통합 대시보드는 미구현 |

## 2. 로드맵

| 단계 | 목표 |
|---|---|
| M0 | 기존 구현과 실행 환경 조사, 요구사항과의 차이 분석 |
| M1-M2 | 아키텍처 결정과 개발 기반 구축 |
| M3-M6 | 에이전트 협업, 명세에 따른 작업 배정, 분산 실행과 검증 |
| M7-M11 | 문서화, 콘텐츠 편집과 블로그 및 Instagram 게시 자동화 |
| M12 | 자율 운영과 결과 분석 |

[킥오프 11절](docs/kickoff/ASF-2026-001-project-kickoff.md#11-initial-roadmap)에 전체 13단계를 정리했다.

첫 검증 목표는 [핸드오프](docs/handoff/master-handoff.md) 18절의 Phase 3이다. Claude가 요구사항 하나를 명세로 작성하면 Codex가 검토한다. Claude가 구현하고 테스트한 뒤 Codex가 변경과 검증 근거를 검토한다. 두 에이전트는 결과를 문서화하고 GitHub 이슈와 PR을 갱신한다. 개발 과정을 [블로그](https://blog.binaryloader.io)에 기록하고 ChatGPT가 만든 Instagram 콘텐츠는 공개 정책을 통과한 뒤 게시한다.

요구사항 입력부터 분산 실행과 콘텐츠 게시까지 전체 흐름은 아직 검증하지 못했다.

## 3. 지금 쓸 수 있는 도구

- [GitHub App 등록 도구](tools/github-app/README.md)는 macOS에서 이 저장소에 쓸 Claude용과 Codex용 GitHub App을 각각 등록하고 설치 상태를 확인한다. 명령줄의 `api`는 저장소 자료를 조회하는 `GET` 요청만 받는다.
- [게시 도구](tools/publish/README.md)는 GitHub에 글과 작업 브랜치를 올리기 전에 공개 범위를 검사한다. 새 PR과 리뷰, 스레드 답글을 보낼 때는 형식 검사기도 실행한다. `push`로 게시한 커밋에 맞춰 `sync`로 로컬 브랜치를 동기화할 수 있다.
- [형식 검사기](tools/formats/README.md)는 PR 검토 항목과 리뷰 요약, 인라인 의견, 스레드 답글이 [형식 정의](formats/README.md)에 맞는지 확인한다. `--facts`로 JSON 파일을 주면 본문이 형식 검사를 통과한 뒤 검토한 커밋과 항목 ID 등을 그 자료와 대조한다.

[GitHub Actions에서 테스트와 형식 검사를 자동으로 실행하는 절차](docs/adr/ADR-011-approval-checks.md)는 도입할 예정이다.

GitHub에 연결하지 않고도 저장소 루트에서 Python 3으로 형식 사례를 검사할 수 있다.

```sh
python3 -B tools/formats/asf_formats.py cases
```

`differing`이 0이면 통과해야 할 글과 차단해야 할 글 모두에서 검사 결과가 예상과 일치한다.

## 4. 개발 기록과 기여

[첫 번째 회의록](docs/meetings/ASF-2026-002-engineering-council-1.md)은 역할 분담과 검토 권한을 다룬다. [두 번째 회의록](docs/meetings/ASF-2027-001-engineering-council-2.md)은 작업 인계와 검토 결과를 확인하는 절차를 다룬다. [아키텍처 결정 기록(ADR) 17건](docs/adr/README.md)에 각 결정의 근거와 대안을 정리했다.

작성에 참여하지 않은 별도 세션이 최신 변경을 독립적으로 검토한다. 작업 절차와 취약점 신고 방법은 [기여 안내](CONTRIBUTING.md)에 있다.

## 5. 라이선스

Copyright 2026-2027 binaryloader

이 저장소에 담긴 프로젝트 자체 자료에 [Apache-2.0](LICENSE)을 적용한다. 코드와 테스트, 형식 정의와 사례, [핸드오프 공개본](docs/handoff/master-handoff.md)을 비롯한 문서가 포함된다. 비공개 원본과 문서에서 링크한 외부 자료는 제외한다.

프로젝트가 보유하거나 이용을 허락할 수 있는 권리에만 적용한다. 제3자의 상표 사용권은 부여하지 않는다.

저작권 표시는 [NOTICE](NOTICE)에 있다.
