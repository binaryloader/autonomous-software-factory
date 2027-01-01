# PR과 리뷰 형식 검사기

`asf_formats.py`는 [형식 정의](../../formats/README.md)에 따라 글 한 건을 읽고 어긋난 위치와 조건을 알려 준다. Python 3 표준 라이브러리만 쓴다. GitHub에서 자료를 조회하거나 본문을 고치거나 게시하지 않는다.

## 1. 명령

저장소 루트에서 실행한다. 기본 정의는 [formats/v1](../../formats/v1)에 있다. 다른 정의를 쓰려면 명령 앞에 `--formats`로 버전 폴더를 지정한다.

```sh
python3 -B tools/formats/asf_formats.py cases
python3 -B tools/formats/asf_formats.py --formats formats/v1 cases
```

`cases`는 가상 사례 135건을 하나씩 검사한다. 검사에서 나온 조건 이름과 `expected`에 적힌 조건 이름을 집합으로 비교한다. 모두 일치하면 전체 사례 수와 불일치 수를 JSON으로 출력한다. 차단해야 하는 글이 예상대로 차단돼도 사례는 통과한다.

### 1.1. 본문만 검사하기

`check` 뒤에 종류와 UTF-8 본문 파일을 지정한다. `--body-only`와 `--facts` 중 하나를 골라야 한다.

예를 들어 `request.md`에 다음 본문이 있다고 가정한다.

```md
## 1. 리뷰 요청

- [x] R1 | 필수 | 변경 위치를 대조한다.
```

```sh
python3 -B tools/formats/asf_formats.py check pr_checklist request.md --body-only
```

이 글은 제목과 항목의 형식이 맞아 통과한다. R1을 체크할 근거가 있는지는 이 단계에서 알 수 없다.

### 1.2. 사실과 대조하기

검토 결과로 확인한 항목과 사용을 중단한 ID가 모두 없다면 `facts.json`은 다음과 같다.

```json
{
  "checked_ids": [],
  "retired_ids": []
}
```

```sh
python3 -B tools/formats/asf_formats.py check pr_checklist request.md --facts facts.json
```

본문에서 R1을 체크했지만 `checked_ids`에 R1이 없어 검사기는 종료 코드 1을 반환한다. 표준 오류에는 다음 내용이 나온다.

```text
  facts | invalid_mark
blocked: 1 place(s) do not follow the format
```

`--facts`를 쓰면 JSON 파일을 읽고 본문을 먼저 검사한다. 본문에서 오류가 나오면 사실 대조는 생략한다. 대조할 때 필요한 값이 빠졌거나 자료형이 맞지 않으면 `facts_missing`을 낸다. 조회하지 못한 목록을 빈 배열로 채우면 항목이 없다고 확인한 것으로 읽히므로 해당 키를 생략한다.

## 2. 종류별 대조 자료

요청에 담긴 값과 별도로 확인한 값을 구분해 JSON 객체에 넣는다. 예를 들어 `commit_id`는 제출할 요청에서 가져오고 `head`는 대상 PR에서 확인한다. 두 값을 본문에서 복사하면 오래된 HEAD를 가려낼 수 없다.

| 종류 | 대조할 값 |
| --- | --- |
| `pr_checklist` | 체크할 ID 목록 `checked_ids`와 삭제한 ID 목록 `retired_ids` |
| `review` | ID별 정책 객체 `policies`, 제출할 `event`와 `commit_id`, 검토한 `reviewed_head`, 현재 `head` |
| `inline` | `commit_id`와 `head`, 요청 위치 `location`과 허용 위치 목록 `locations` |
| `author_reply` | 스레드 정보와 반영한 커밋이 속한 PR의 `commits` 또는 이관할 이슈를 확인할 `issues` |
| `reviewer_reply` | 스레드 정보와 `reviewed_head`, `head`, 이관에 동의할 때는 `proposed_issue`와 `issues` |

- 두 답글 모두 요청한 PR 번호 `pr`과 원래 스레드의 `thread_pr`, 답글 대상 `reply_to`와 최초 의견의 `root_id`, 게시 주체 `actor`와 해당 역할의 `role_actor`를 각각 대조한다.
- `author_reply`에서 미반영 사유를 적을 때는 스레드 정보만 필요하다. `commits`는 전체 SHA의 배열이다.
- 리뷰 판정이 `APPROVE`에 대응할 때만 머지 전에 고쳐야 할 의견이 남았는지 `blocking`으로 확인한다. 값이 `true`면 `approval_blocked`를 낸다. 값이 없거나 불리언이 아니면 `facts_missing`을 낸다.
- 리뷰 요약에서 이관한 항목이 있으면 `issues`가 필요하다. `issues`는 PR을 제외하고 확인한 이슈 번호의 배열이다. `proposed_issue`는 작성자가 제안한 번호이며 제안이 없음을 확인했다면 `null`이다.
- 위치는 파일 경로와 양의 정수 줄 번호, `LEFT` 또는 `RIGHT`를 담은 배열이다. 예를 들어 `["README.md", 9, "RIGHT"]`는 변경 후 9줄을 가리킨다.

입력에 쓸 값과 자료형은 [공통 정의](../../formats/v1/common.json)의 `fact_types`와 [종류별 사례](../../formats/v1/cases)에서 확인한다. 검사기는 전달받은 자료의 완전성이나 근거 문장의 사실 여부까지 확인하지 않는다.

### 2.1. 게시 도구에서 본문 읽기

[게시 도구](../publish/README.md)는 `Formats.load()`로 읽은 정의를 검토 시작부터 판정 제출까지 다음과 같이 사용한다.

- `Formats.read_body(kind, body)`는 사실 대조 없이 본문에서 찾은 오류 목록과 읽어 낸 필드를 돌려준다. 오류가 있으면 일부 필드가 빠질 수 있으므로 결과를 판정에 쓰지 않는다. `pr_checklist`에서는 ID별 체크 표시인 `marks`와 정책인 `policies`를 얻는다.
- `Formats.without_marks(body)`는 리뷰 요청 절에서 항목으로 읽은 줄의 체크 표시를 지운다. `[ ]`와 `[x]`는 모두 `[]`가 된다. 다른 절이나 코드 블록, 인용문에 있는 상자는 그대로 둔다. 줄바꿈은 LF로 통일하고 마지막 줄바꿈 하나와 각 줄 끝의 공백은 무시한다.
- `fenced(body)`는 `body.split("\n")`의 각 줄에 불리언 하나를 돌려준다. 코드 블록의 시작 줄과 끝 줄을 포함해 블록 안에서만 참이다. 닫는 줄이 없으면 본문 끝까지 참이다.

인라인 의견의 `required_blocking`은 머지 전 수정이 필수인 값을 지정한다. 리뷰어 답글의 `settled_resolution`은 해결을 뜻하는 값을 지정한다. 이 값이 `transfer_resolution`과 같으면 정의를 읽을 때 중단한다.

## 3. 결과와 종료 코드

| 코드 | 의미 |
| --- | --- |
| `0` | 요청한 검사를 통과했다. 표준 출력에 JSON으로 결과를 쓴다. |
| `1` | 본문이나 대조 자료에서 문제를 찾았거나 사례의 결과가 예상과 다르다. |
| `2` | 명령줄 인자가 잘못됐다. 예를 들어 두 검사 옵션을 함께 지정했다. |
| `3` | 검사할 수 없어 중단했다. 예를 들어 종류를 모르거나 파일을 읽지 못했거나 정의가 서로 맞지 않는다. |

`check`가 차단한 경우 표준 오류에서 `line N`은 본문의 줄 번호를 가리킨다. `body`는 본문 전체에 해당하는 오류이고 `facts`는 사실 대조에서 나온 오류다. 일치하지 않은 본문은 출력하지 않는다. `cases`가 차단한 경우에는 종류와 사례 순번, 예상한 조건과 실제 조건을 출력한다.

리뷰 요약에서 절 번호나 제목의 순서가 처음 어긋난 줄에 `section_order`를 표시한다. 예를 들어 [리뷰 사례](../../formats/v1/cases/review.json) 9번은 3절과 4절의 제목이 뒤바뀌어 `line 10 | section_order`가 나온다.

## 4. 테스트

```sh
python3 -B -m unittest discover -s tools/formats -p 'test_asf_formats.py'
```

단위 테스트 44개는 전체 사례 외에 오류가 표시되는 위치와 정의 사이의 관계, 명령줄 결과를 확인한다. 값 목록 여섯 개의 순서를 하나씩 뒤집고 각 변경 뒤에 전체 사례를 다시 실행한다.

PR의 첫 검토 항목 앞과 리뷰 요약 5절에서 `[X](README.md)`로 시작하는 문단은 허용한다. `[X] 설명`처럼 목록 기호 없이 체크 상자를 쓰면 `unexpected_line`을 낸다. 두 위치에서 각각 통과 사례와 차단 사례를 한 쌍으로 시험한다.
