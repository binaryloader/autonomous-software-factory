---
title: "[Planning] AI 개발 조직에서 구현과 검증을 나눈 이유"
ref: asf-independent-review
excerpt: "Autonomous Software Factory에서 Claude가 구현하고 Codex가 독립적으로 검증하는 이유를 초기 리뷰 사례로 설명한다."
published: true
categories:
  - Autonomous-Software-Factory
  - Planning
tags:
  - Autonomous Software Factory
  - Claude
  - Codex
  - ChatGPT
  - GitHub App
  - Code Review
depth:
  - title: "Autonomous Software Factory"
    url: /ko/autonomous-software-factory/
  - title: "Planning"
    url: /ko/autonomous-software-factory/planning/
---

# 개요

Autonomous Software Factory에서 Claude가 구현하고 Codex가 독립적으로 검증하는 이유를 초기 리뷰 사례로 설명한다.

첫 조사에서 설계만 있다고 본 기능에 이미 테스트까지 있었다. 기본 브랜치만 살펴본 탓에 다른 브랜치에 있던 코드를 놓쳤다.

초기 문서 리뷰에서는 검토하는 쪽이 비슷한 실수를 했다. 선택지 이름만 보고 빠졌다고 판단한 내용이 상세 설명에 있었다.

조사 결과를 바꿀 근거는 코드에서 찾았고 리뷰 의견을 거둘 근거는 문서에서 찾았다. 구현과 검증을 나눈 이유도 여기에 있다. 서로의 결론이 타당한지 코드와 문서를 직접 읽고 판단할 수 있어야 한다.

# 첫 개발 대상은 이 프로젝트 자체다

[Autonomous Software Factory](https://github.com/binaryloader/autonomous-software-factory/blob/main/README.md)의 목표는 요구사항과 운영 정책에 따라 소프트웨어를 기획하고 구현한 뒤 검증하는 AI 개발 조직을 만드는 일이다. 개발 과정을 기록하고 그 기록을 게시하는 일까지 맡긴다.

먼저 이 방식을 Autonomous Software Factory 자체를 개발하는 데 적용한다. 요구사항 하나를 골라 개발 기록을 따라가면 어떤 코드를 왜 바꿨는지 알 수 있어야 한다. 그 변경을 승인한 근거까지 찾을 수 있어야 한다.

| 역할 | 목표 | 지금 하는 일 |
|---|---|---|
| 운영 방향 결정 | 목표와 우선순위를 정하고 허용할 작업의 범위를 정한다. | 승인 범위와 공개 기준을 정했다. |
| 설계와 구현 | Claude가 요구사항 분석부터 설계와 구현, 테스트와 통합까지 주도한다. | 기존 구현을 조사하고 도구를 만들어 통합한다. 문서의 사실관계도 확인한다. |
| 독립 검증 | Codex가 설계와 구현을 독립적으로 검증한다. | 코드와 문서를 검토하고 기술 문서를 쓴다. |
| 콘텐츠 편집 | ChatGPT에 블로그와 Instagram 콘텐츠의 기획과 편집을 맡길 계획이다. | 공식 연동 방식을 조사하는 동안에는 Codex CLI로 글을 쓴다. |

Codex가 글을 쓸 때는 집필과 검토를 세션 단위로 나눈다. [문서 작성 원칙](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-005-authorship.md)에 따라 Claude가 사실과 출처를 제공하고 Codex CLI가 원고를 쓴다. Claude가 원고를 출처와 대조한다. 독립 리뷰는 집필에 참여하지 않은 별도 Codex 세션이 맡는다.

# 리뷰에서 판단이 바뀐 근거

[핸드오프 공개본 3절](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/handoff/master-handoff.md)에서 정한 원칙에 따르면 Claude가 구현을 마쳐도 승인 여부는 따로 판단한다. Claude와 Codex가 각자 근거를 검토하고 결론이 다르면 어느 대목에서 왜 의견이 갈렸는지 기록한다. [첫 회의록](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/meetings/ASF-2026-002-engineering-council-1.md)에는 이 원칙을 조사 초안과 문서, 도구 변경에 적용한 과정이 남아 있다.

## 1. 다른 브랜치에 있던 구현과 테스트

처음에 재사용할 코드를 찾을 때는 기본 브랜치만 살펴봤다. 조사 초안에서는 Spec Kit 내보내기와 확장 기능을 설계 단계로 분류했다. 그 판단대로라면 이미 만든 기능을 다시 만들 뻔했다.

Codex는 다른 브랜치에서 두 기능의 구현과 테스트를 찾아 조사 초안을 반려했다. Claude도 해당 브랜치에서 코드를 직접 확인한 뒤 재사용 가능성을 잘못 판단했다고 인정했다. 기본 브랜치에 아직 머지하지 않은 기능을 미구현으로 분류한 게 문제였다.

## 2. 상세 설명을 읽고 철회한 리뷰 의견

초기 문서는 작성에 참여하지 않은 별도 Codex 세션이 검토했다. 리뷰에서 나온 지적 여덟 건 가운데 일곱 건을 반영해 브랜치 보호 방침과 API 인증 원칙 등을 고쳤다.

남은 한 건은 이슈와 풀 리퀘스트(PR)를 어떤 언어로 쓰는지에 관한 지적이었다. 처음 검토할 때는 선택지 이름만 읽었다. 상세 설명까지 읽어 보니 이슈와 PR의 작성 언어가 이미 명시돼 있었다. 이번에는 문서를 그대로 두고 리뷰 의견을 철회했다.

## 3. 네 번째 리뷰에서 남긴 후속 작업

GitHub App 등록 도구는 App을 등록하기 전에 검토했다. 이와 별개로 도구의 변경 사항을 네 차례 독립적으로 검토했다. 처음 세 차례는 모두 수정을 요청했다. 변경한 줄에 새로 남긴 인라인 의견은 첫 번째에 9건, 두 번째에 4건, 세 번째에 2건이었다.

네 번째 리뷰에서는 키체인에 키를 저장한 직후 검증에 실패하는 경우도 사용 안내에 넣자는 의견이 나왔다. 이 일은 후속 작업으로 넘겼다. 앞서 문서 언어에 관한 의견을 철회했을 때와 달리 이번에는 고칠 부분이 남았다. 그래서 이관을 수정 완료로 세지 않았다.

# GitHub App 이름으로 알 수 있는 것

[GitHub에서 PR을 올릴 때](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-001-review-and-merge.md)는 첫 푸시 전에 게시할 App과 리뷰할 App을 정한다. PR을 열거나 커밋을 올린 App은 그 PR을 승인하지 않는다. 리뷰를 맡은 App은 해당 브랜치에 푸시하지 않는다.

GitHub에 표시된 이름으로는 어떤 App이 리뷰를 제출했는지 알 수 있다. 한 실행 환경에서 두 App의 키를 모두 쓸 수 있다면 서로 다른 이름이 찍혀도 작성과 검토를 독립적으로 했는지 알 수 없다.

그래서 작성과 리뷰를 서로 다른 세션에 맡기고 리뷰 원본과 제출 기록을 보관한다. 각자 상대 App의 키를 쓸 수 없도록 실행 환경도 분리하기로 했다.

# M0에서 만든 도구와 남은 검증

현재는 기존 구현을 조사하고 요구사항과 비교하는 M0 단계다. 지금까지 GitHub 작업에 쓰는 도구 세 가지를 만들었다.

- GitHub App 등록 도구로 Claude와 Codex가 쓸 App을 등록하고 설치 상태를 확인한다.
- 게시 도구는 글과 작업 브랜치를 GitHub에 올리기 전에 공개 범위를 검사한다.
- 형식 검사기는 PR의 검토 항목과 리뷰 요약, 인라인 의견, 스레드 답글이 정해진 형식에 맞는지 확인한다.

이슈와 PR의 작성 언어에 관한 지적이 타당했는지는 형식 검사로 알 수 없다. 그 판단을 하려면 선택지의 상세 설명까지 읽어야 한다.

작업 자동 배정과 분산 실행은 아직 구현하지 않았다. 요구사항을 입력받아 작업을 분산 실행하고 개발 과정을 콘텐츠로 만들어 게시하기까지 전체 흐름도 아직 검증하지 못했다.

# 참고

- <https://github.com/binaryloader/autonomous-software-factory/blob/main/README.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-001-review-and-merge.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-005-authorship.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/handoff/master-handoff.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/meetings/ASF-2026-002-engineering-council-1.md>
