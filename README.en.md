# Autonomous Software Factory

[한국어](README.md)

Autonomous Software Factory aims to build a team of AI agents that can independently plan, implement, and verify software under a given set of requirements and operating policies, then publish an account of how they built it.

The team's first project is the factory itself. Starting from a single requirement, readers should be able to trace which code changed, why it changed, and what evidence supported approval.

We're in M0 (Project Kickoff & Discovery). We've built three tools for working with GitHub. Next we'll finish the remaining Phase 0 research and compare the existing implementation with the requirements. That gap analysis will inform the Phase 1 architecture review.

## 1. Roles and Components

| Role | Goal | Today |
|---|---|---|
| CEO, Product Owner | Set goals, priorities, and limits on what agents can do | Defined [approval limits](docs/adr/ADR-008-delegation.md) and [disclosure rules](docs/adr/ADR-002-public-records.md) |
| Claude (CTO, Lead Engineer) | Lead development from requirements analysis through integration and review Codex's changes | Research, tool development and integration, fact-checking |
| Codex (Principal Engineer, Independent Reviewer) | Develop software, write documentation, and review Claude's changes | Code and document reviews, technical writing |
| ChatGPT (Chief Content Editor, Content Strategy Agent) | Plan and edit blog and Instagram content | Research into official integration, with Codex CLI handling the writing for now |

The [new division of responsibilities](CONTRIBUTING.md#21-역할-분담과-적용-시점) applies to PRs assigned after we merge the revised policy and verify the workflow in a separate PR.

The agent responsible for a change writes the deliverables, commit messages, and PR description. That agent uses its own Bot to push the branch, open the PR, and reply to review threads. Codex Bot reviews and approves PRs opened by Claude Bot. Claude Bot reviews and approves PRs opened by Codex Bot. Only Claude Bot requests merges in either case.

When writing is a separate task, Codex writes the issue description, ADR, meeting minutes, research report, or blog draft. Claude checks the facts.

[Section 8 of the kickoff record](docs/kickoff/ASF-2026-001-project-kickoff.md#8-initial-architecture-proposal) describes the proposed architecture.

| Component | Proposed design | Current implementation |
|---|---|---|
| Orchestrator and task queue | Schedule work and assign it to workers on two Macs | No automated dispatch or distributed execution yet |
| Quality Engine and Policy Engine | Collect build and test results and check permissions and approvals for each task | Tests for the tools themselves and checks before publishing to GitHub |
| Documentation Engine and publishing queue | Turn development records into documentation and channel-specific content and retry failed posts separately | Format checks and publishing for GitHub posts |
| Dashboard and monitoring | Show node availability and task progress | No integrated dashboard yet |

## 2. Roadmap

| Stage | Goal |
|---|---|
| M0 | Survey existing software and environments and compare the implementation with the requirements |
| M1-M2 | Choose the architecture and set up development infrastructure |
| M3-M6 | Coordinate agents, assign work from specifications, distribute execution, and verify results |
| M7-M11 | Automate documentation, content editing, and publishing to the blog and Instagram |
| M12 | Run autonomously and analyze results |

[Section 11 of the kickoff record](docs/kickoff/ASF-2026-001-project-kickoff.md#11-initial-roadmap) lists all 13 stages.

Our first end-to-end test is Phase 3 in section 18 of the [handoff](docs/handoff/master-handoff.md). Claude will write a specification for one requirement and Codex will review it. Claude will implement and test the change. Codex will review the change and the evidence. The agents will document the results, update the GitHub issue and pull request, and write about the work on the [blog](https://blog.binaryloader.io). The agents will publish ChatGPT's Instagram content only after it passes the disclosure checks.

We haven't yet verified the entire workflow from the initial requirement through distributed execution and publication.

## 3. Available Tools

- The [GitHub App registration tool](tools/github-app/README.md) for macOS registers separate GitHub Apps for Claude and Codex and checks their installation status for this repository. Its `api` command accepts only `GET` requests for repository data.
- The [publishing tool](tools/publish/README.md) checks what can be disclosed before posting text and pushing working branches to GitHub. It also runs the format checker before submitting new PRs, reviews, and thread replies. Use `sync` to align the local branch with the commits published by `push`.
- The [format checker](tools/formats/README.md) checks PR review items, review summaries, inline comments, and thread replies against the [format definitions](formats/README.md). If you supply a JSON file with `--facts`, the checker compares details such as the reviewed commit and item IDs against that file after the text passes the format checks.

We plan to [automate tests and format checks with GitHub Actions](docs/adr/ADR-011-approval-checks.md).

Run the format examples from the repository root with Python 3. This check works without a GitHub connection.

```sh
python3 -B tools/formats/asf_formats.py cases
```

A `differing` count of zero means the results matched expectations for both accepted and rejected examples.

## 4. Project Records and Contributions

The [first council minutes](docs/meetings/ASF-2026-002-engineering-council-1.md) cover roles and review authority. The [second council minutes](docs/meetings/ASF-2027-001-engineering-council-2.md) cover work handovers and how to verify review outcomes. The [17 architecture decision records (ADRs)](docs/adr/README.md) explain each decision and the alternatives considered.

A separate session that didn't author the change independently reviews the latest revision. The [contribution guide](CONTRIBUTING.md) covers the workflow and how to report vulnerabilities.

## 5. License

Copyright 2026-2027 binaryloader

[Apache-2.0](LICENSE) covers the project's own materials in this repository. These include code, tests, format definitions, examples, and documentation such as the [public handoff](docs/handoff/master-handoff.md). The unpublished original and external materials linked from the documentation are outside the scope of this license.

The license applies only to rights the project holds or is authorized to license. It grants no rights to use third-party trademarks.

See [NOTICE](NOTICE) for the copyright notice.
