---
title: "[Planning] Why We Separate Implementation and Verification on an AI Development Team"
ref: asf-independent-review
excerpt: "The first reviews at Autonomous Software Factory show why Claude leads implementation and Codex verifies the work independently."
published: true
lang: en
permalink: /en/:categories/:title/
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
    url: /en/autonomous-software-factory/
  - title: "Planning"
    url: /en/autonomous-software-factory/planning/
---

# Overview

The first reviews at Autonomous Software Factory show why Claude leads implementation and Codex verifies the work independently.

Our initial survey put some features in the design stage even though they already had tests. We had checked only the default branch and missed the code on other branches.

A reviewer made a similar mistake with the early documentation. After reading only the option labels, the reviewer flagged a detail as missing. It was there in the full description.

In the first case, the code gave us reason to revise the survey. In the second, the document gave us reason to withdraw the comment. That's why we separate implementation and verification. Each side needs to be able to check the other's conclusions against the source.

# The Factory Is Its Own First Project

The goal of [Autonomous Software Factory](https://github.com/binaryloader/autonomous-software-factory/blob/main/README.md) is to build a team of AI agents that can plan, implement, and verify software based on a set of requirements and operating policies. The team will also document the development process and publish that account.

The team's first assignment is to build Autonomous Software Factory itself. You should be able to pick a requirement and follow the development record to see which code changed and why. You should also be able to find the evidence behind the approval.

| Role | Goal | Current Work |
|---|---|---|
| Project direction | Set goals, priorities, and limits on what the team can do. | The project now has rules for what the team can approve and what it can make public. |
| Design and implementation | Claude leads requirements analysis, design, implementation, testing, and integration. | Claude surveys existing code, builds and integrates tools, and checks facts in the documentation. |
| Independent verification | Codex independently evaluates designs and implementations. | Codex reviews code and documents and writes technical documentation. |
| Content editing | We intend to put ChatGPT in charge of planning and editing blog and Instagram content. | Codex CLI handles the writing while we investigate official integration options. |

When Codex [writes a post](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-005-authorship.md), we split drafting and review across sessions. Claude supplies the facts and sources, Codex CLI drafts the post, and Claude checks the draft against the sources. A separate Codex session that took no part in drafting reviews the post independently.

# What Changed Our Minds in Review

[Section 3 of the public handoff](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/handoff/master-handoff.md) makes approval a separate decision after Claude finishes implementing a change. Claude and Codex each assess the evidence. When they disagree, they record where their conclusions diverge and why. The [minutes of the first engineering council meeting](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/meetings/ASF-2026-002-engineering-council-1.md) show how this worked for a draft survey, early documentation, and changes to a tool.

## 1. Code and Tests on Other Branches

Our first search for reusable code covered only the default branch. The draft survey classified Spec Kit export and extensions as still in design. Acting on that assessment could have led us to build the same features twice.

Codex found implementations and tests for both features on other branches and rejected the draft. Claude inspected the code on those branches and acknowledged the mistake in the reuse assessment. We had treated code that hadn't yet reached the default branch as code that nobody had written.

## 2. A Review Comment Withdrawn After Reading the Details

A separate Codex session reviewed the early documents without having helped write them. We acted on seven of the eight findings. The edits covered branch protection and API authentication, among other topics.

The remaining comment concerned which language to use for issues and pull requests (PRs). The first review had covered only the option labels. The detailed description already specified the language for both issues and PRs. This time the reviewer withdrew the comment and the text stayed as it was.

## 3. Work Deferred in the Fourth Review

We reviewed the GitHub App registration tool before registering the apps. Separately, changes to the tool went through four rounds of independent review. The first three rounds all called for changes. The reviewer left 9 new inline comments in the first round, 4 in the second, and 2 in the third.

The fourth review suggested adding a note to the usage guide about what happens if verification fails right after the tool saves a key to the keychain. We left the update for a follow-up. Unlike the earlier comment about language, this one still called for an edit. We didn't count the deferral as a fix.

# What a GitHub App Name Tells Us

Our [PR review policy](https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-001-review-and-merge.md) requires us to choose the publishing app and the reviewing app before the first push. An app that opens a PR or pushes commits to its branch must never approve that PR. The reviewing app must never push to that branch.

The name on GitHub tells us which app submitted the review. If one environment has access to both apps' keys, seeing two different names doesn't establish that the review was independent.

We use separate sessions for writing and reviewing and keep both the original review and the submission record. We also decided to isolate the execution environments so neither session can use the other app's key.

# What We've Built in M0 and What Remains to Verify

We're in M0, the stage where we survey existing implementations and compare them with the requirements. We've built three tools for working with GitHub.

- The GitHub App registration tool registers the apps for Claude and Codex and checks their installation status.
- The publishing tool checks what we can disclose before we publish text or push a working branch to GitHub.
- The format checker validates the structure of PR review items, review summaries, inline comments, and thread replies.

The format checker can't tell us whether the comment about language was justified. To judge that, we had to read the option's full description.

We haven't implemented automatic task assignment or distributed execution yet. We also haven't verified the entire workflow from receiving a requirement through distributed execution to publishing content.

# References

- <https://github.com/binaryloader/autonomous-software-factory/blob/main/README.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-001-review-and-merge.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/adr/ADR-005-authorship.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/handoff/master-handoff.md>
- <https://github.com/binaryloader/autonomous-software-factory/blob/main/docs/meetings/ASF-2026-002-engineering-council-1.md>
