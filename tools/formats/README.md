# PR과 리뷰 형식 검사기

`asf_formats.py`는 [형식 정의](../../formats/README.md)에 따라 글 한 건을 읽고 어긋난 위치와 조건을 알려 준다. Python 3 표준 라이브러리만 쓴다. GitHub에서 자료를 조회하거나 본문을 고치거나 게시하지 않는다.

## 1. 명령

저장소 루트에서 실행한다. 기본값인 `--formats formats`는 [형식 정의 폴더](../../formats)의 버전을 `v1`부터 차례로 읽는다. 각 버전은 바뀐 종류만 정의하고 나머지는 앞 버전에서 가져온다.

```sh
python3 -B tools/formats/asf_formats.py cases
python3 -B tools/formats/asf_formats.py --formats formats/v1 cases
```

첫 명령은 v1 사례 135건과 v2 사례 238건을 각 버전의 정의로 검사한다. 검사에서 나온 조건 이름과 `expected`에 적힌 조건 이름을 집합으로 비교한다. 오류의 순서와 반복 횟수는 비교하지 않는다. 차단할 글을 예상대로 차단한 경우도 일치한 것으로 센다.

```json
{
  "cases": 373,
  "differing": 0
}
```

두 번째 명령은 v1만 읽어 135건을 검사한다. 버전 폴더를 직접 지정하면 다른 버전을 읽지 않는다. `--formats formats/v2`만 지정하면 리뷰 요약에 필요한 v1의 `pr_checklist` 정의가 없어 종료 코드 `3`으로 중단한다.

### 1.1. 본문과 버전 확인하기

`check` 뒤에 종류와 UTF-8 본문 파일을 지정한다. `--body-only`와 `--facts` 중 하나를 고른다. 두 방식 모두 `--new`를 붙일 수 있다.

```sh
python3 -B tools/formats/asf_formats.py check inline comment.md --body-only
python3 -B tools/formats/asf_formats.py check inline comment.md --body-only --new
```

첫 명령은 `inline`을 직접 정의한 버전마다 본문을 검사한다. 한 버전만 통과하면 그 버전으로 읽는다. 둘 이상이면 `3`으로 중단한다. 어느 버전에도 맞지 않으면 오류가 가장 적은 버전의 진단을 보여 주고 `1`로 끝낸다. 오류 수가 같으면 더 최신 버전의 진단을 보여 준다.

두 번째 명령은 새로 게시할 글을 검사한다. `--new`는 불러온 정의 중 해당 종류의 최신 버전만 쓴다. 기본 설정에서 v1 인라인 의견은 첫 명령만 통과한다. 새 인라인 의견, 작성자 답글, 리뷰어 답글, 리뷰 요약은 v2로 검사하고 PR 검토 항목은 v1로 검사한다.

성공하면 JSON의 `version`에 적용한 버전 번호가 나온다. v2 인라인 의견을 본문만 검사한 결과는 다음과 같다.

```json
{
  "kind": "inline",
  "version": 2,
  "layers": [
    "body"
  ],
  "findings": 0
}
```

예를 들어 `comment.md`에 다음 인라인 의견을 넣고 `--body-only --new`로 검사한다.

```md
머지 전 수정 필수 | 심각도 높음

- 문제: 비교할 값의 순서가 바뀌었어요.
- 근거: 조건식이 `a<b`로 바뀌었어요.
- 제안: 두 값을 비교하는 순서를 확인해 주세요.
```

4번 줄의 `<` 바로 뒤에 영문자가 있으므로 종료 코드 `1`과 함께 표준 오류에 다음 내용이 나온다.

```text
  line 4 | unexpected_line
blocked: 1 place(s) do not follow the format
```

비교식을 `a < b`로 고치고 같은 명령을 실행하면 본문 검사를 통과한다. [형식 안내의 예시](../../formats/README.md#14-v2에서-판정과-근거가-가려지지-않게-쓰기)에서 링크와 이미지를 고치는 방법도 확인할 수 있다.

### 1.2. 사실과 대조하기

예를 들어 `request.md`에 다음 본문이 있다고 가정한다.

```md
## 1. 리뷰 요청

- [x] R1 | 필수 | 변경 위치를 대조한다.
```

```sh
python3 -B tools/formats/asf_formats.py check pr_checklist request.md --body-only
```

이 글은 제목과 항목의 형식이 맞아 통과한다. R1을 체크할 근거가 있는지는 이 단계에서 알 수 없다.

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

`--facts`를 쓰면 JSON 파일을 읽고 본문을 먼저 검사한다. 본문으로 버전을 정한 뒤 그 버전으로만 사실을 대조한다. 본문에서 오류가 나오면 사실 대조는 생략한다. 대조할 때 필요한 값이 빠졌거나 자료형이 맞지 않으면 `facts_missing`을 낸다. 조회하지 못한 목록을 빈 배열로 채우면 항목이 없다고 확인한 것으로 읽히므로 해당 키를 생략한다.

## 2. 종류별 대조 자료

요청에 담긴 값과 별도로 확인한 값을 구분해 JSON 객체에 넣는다. 예를 들어 `commit_id`는 제출할 요청에서 가져오고 `head`는 대상 PR에서 확인한다. 두 값을 본문에서 복사하면 오래된 HEAD를 가려낼 수 없다.

| 종류 | 대조할 값 |
| --- | --- |
| `pr_checklist` | 체크할 ID 목록 `checked_ids`와 삭제한 ID 목록 `retired_ids` |
| `review` | ID별 정책 객체 `policies`, 제출할 `event`와 `commit_id`, 검토한 `reviewed_head`, 현재 `head` |
| `inline` | `commit_id`와 `head`, 요청 위치 `location`과 허용 위치 목록 `locations` |
| `author_reply` | 스레드 정보와 반영한 커밋이 속한 PR의 `commits` 또는 이관할 이슈를 확인할 `issues` |
| `reviewer_reply` | 스레드 정보와 `reviewed_head`, `head`, 이관에 동의할 때는 `proposed_issue`와 `issues` |

v2 리뷰 요약의 대조 자료에는 아래 두 값을 더 넣는다. 본문 검사에서는 1절의 검토 항목 수와 접기 블록 제목의 수를 2절의 판정별 항목 수와 대조한다. 수가 다르면 `count_mismatch`를 낸다. 미충족, 미확인, 이관 순서나 충족 항목의 위치가 틀리면 `row_order`를 낸다.

| v2 대조 자료 | 값 | 불일치 조건 |
| --- | --- | --- |
| `requested` | PR 본문에 적힌 순서대로 나열한 ID 배열 | 같은 판정 안에서 순서가 다르면 `request_order` |
| `blocking_comments` | 이번 리뷰의 수정 필수 인라인 의견 수를 나타내는 0 이상의 정수 | 요약과 다르면 `comment_count_mismatch` |

`requested`에는 `policies`의 모든 ID가 한 번씩 있어야 한다. 중복이나 누락이 있거나 다른 ID가 들어가면 대조 자료가 불완전하므로 `facts_missing`을 낸다. 요약 본문은 접기 블록 안팎을 합쳐 같은 ID를 두 번 쓰면 `duplicate_id`를 낸다. 본문 검사를 통과해도 ID 집합이 `policies`와 다르면 `id_set_mismatch`를 낸다.

다음 조건에 쓰는 값은 해당할 때만 넣는다.

- 두 답글 모두 요청한 PR 번호 `pr`과 원래 스레드의 `thread_pr`, 답글 대상 `reply_to`와 최초 의견의 `root_id`, 게시 주체 `actor`와 해당 역할의 `role_actor`를 각각 대조한다.
- `author_reply`에서 미반영 사유를 적을 때는 스레드 정보만 필요하다. `commits`는 전체 SHA의 배열이다.
- 리뷰 판정이 `APPROVE`에 대응할 때만 머지 전에 고쳐야 할 의견이 남았는지 `blocking`으로 확인한다. 값이 `true`면 `approval_blocked`를 낸다. v2에서는 요약 1절에만 남긴 수정 요청도 승인을 막는다. `blocking`이 없거나 불리언이 아니면 `facts_missing`을 낸다.
- 리뷰 요약에서 이관한 항목이 있으면 `issues`가 필요하다. `issues`는 PR을 제외하고 확인한 이슈 번호의 배열이다. `proposed_issue`는 작성자가 제안한 번호이며 제안이 없음을 확인했다면 `null`이다.
- 위치는 파일 경로와 양의 정수 줄 번호, `LEFT` 또는 `RIGHT`를 담은 배열이다. 예를 들어 `["README.md", 9, "RIGHT"]`는 변경 후 9줄을 가리킨다.

입력에 쓸 값과 자료형은 [v1](../../formats/v1/common.json)과 [v2](../../formats/v2/common.json)의 `fact_types`와 버전별 사례([v1](../../formats/v1/cases), [v2](../../formats/v2/cases))에서 확인한다. 검사기는 전달받은 자료의 완전성이나 근거 문장의 사실 여부까지 확인하지 않는다.

### 2.1. 게시 도구에서 본문 읽기

[게시 도구](../publish/README.md)는 `Library.load()`로 읽은 정의를 검토 시작부터 판정 제출까지 다음과 같이 사용한다.

- `Library.of(kind, body)`는 본문에 맞는 버전의 `Formats`를 돌려준다. 맞는 버전이 없으면 `None`을 돌려주고 여럿이면 `Undecided`를 낸다. `call`은 이 방법으로 기존 글을 고칠 때 쓸 정의를 찾는다.
- `Library.check()`와 `Library.read_body()`에 `new=True`를 주면 해당 종류의 최신 정의로만 검사한다.
- `Library.read_body(kind, body)`는 사실 대조 없이 본문에서 찾은 오류 목록과 읽어 낸 필드를 돌려준다. 오류가 있으면 일부 필드가 빠질 수 있으므로 결과를 판정에 쓰지 않는다. `pr_checklist`에서는 ID별 체크 표시인 `marks`와 정책인 `policies`를 얻는다.
- `Library.without_marks(body)`는 리뷰 요청 절에서 항목으로 읽은 줄의 체크 표시를 지운다. `[ ]`와 `[x]`는 모두 `[]`가 된다. 다른 절이나 코드 블록, 인용문에 있는 상자는 그대로 둔다. 줄바꿈은 LF로 통일하고 마지막 줄바꿈 하나와 각 줄 끝의 공백은 무시한다.
- `fenced(body)`는 `body.split("\n")`의 각 줄에 불리언 하나를 돌려준다. 코드 블록의 시작 줄과 끝 줄을 포함해 블록 안에서만 참이다. 닫는 줄이 없으면 본문 끝까지 참이다.

인라인 의견의 `required_blocking`은 머지 전 수정이 필수인 값을 지정한다. 리뷰어 답글의 `settled_resolution`은 해결을 뜻하는 값을 지정한다. 이 값이 `transfer_resolution`과 같으면 정의를 읽을 때 중단한다.

## 3. 결과와 종료 코드

| 코드 | 의미 |
| --- | --- |
| `0` | 요청한 검사를 통과했다. 표준 출력에 JSON으로 결과를 쓴다. |
| `1` | 본문이나 대조 자료에서 문제를 찾았거나 사례의 결과가 예상과 다르다. |
| `2` | 명령줄 인자가 잘못됐다. 예를 들어 두 검사 옵션을 함께 지정했다. |
| `3` | 검사할 수 없어 중단했다. 예를 들어 종류를 모르거나 파일을 읽지 못했거나 정의가 서로 맞지 않는다. |

`check`가 차단한 경우 표준 오류에서 `line N`은 본문의 줄 번호를 가리킨다. `body`는 본문 전체에 해당하는 오류이고 `facts`는 사실 대조에서 나온 오류다. 일치하지 않은 본문은 출력하지 않는다. `cases`가 차단한 경우에는 버전과 종류, 사례 순번, 예상한 조건과 실제 조건을 출력한다. 버전 폴더를 직접 지정하면 버전 표시는 뺀다.

리뷰 요약에서 절 번호나 제목의 순서가 처음 어긋난 줄에 `section_order`를 표시한다. 예를 들어 [v1 리뷰 사례](../../formats/v1/cases/review.json) 9번은 3절과 4절의 제목이 뒤바뀌어 `line 10 | section_order`가 나온다.

### 3.1. v2 본문과 끝줄의 오류

[v2 공통 정의](../../formats/v2/common.json)의 `forbidden`은 이 버전에서 직접 정의한 `review`, `inline`, `author_reply`, `reviewer_reply`에 적용한다. 원문이 다음 정규식에 걸리면 해당 줄에 `unexpected_line`을 낸다. 이미 다른 본문 오류를 보고한 줄에는 이 오류를 덧붙이지 않는다.

- `anywhere`는 줄 어디서든 `<` 다음에 영문자나 `/`, `!`, `?`가 오는 표기와 대괄호 안이 비었거나 공백뿐인 링크와 이미지를 찾는다. `[` 뒤의 공백을 건너뛴 자리가 줄 끝이거나 역슬래시 하나만 남아 있어도 차단한다. 예를 들어 `결과는 ![`에서 줄을 바꾸면 다음 줄에 대체 텍스트가 있어도 첫 줄에서 차단한다.
- `opening`은 줄 앞의 공백과 탭, 목록 기호, 인용 기호를 차례로 건너뛴 뒤 검사한다. 남은 글이 `[`로 시작하면 역슬래시로 이스케이프하지 않은 첫 `]`가 그 줄에 없거나 그 바로 뒤에 `:`이 올 때 차단한다. 이름을 닫기 전에 역슬래시 하나로 줄을 끝내도 차단한다. 줄 중간에 쓴 `회의록 [메모]: README.md`는 이 조건에 걸리지 않는다.

인라인 코드와 인용문, 코드 블록 안도 검사한다. 리뷰 요약의 [접기 블록](../../formats/README.md#12-리뷰-요약)은 여는 줄과 제목 줄, 닫는 줄만 제외한다. 기존 접기 검사도 유지하므로 다른 위치에 `< details>`처럼 공백을 넣거나 태그의 대소문자를 바꾸거나 속성을 붙여도 차단한다.

인라인 의견의 [제안 코드 블록](../../formats/README.md#14-v2에서-판정과-근거가-가려지지-않게-쓰기) 하나는 형식을 따로 확인한다. 여는 펜스의 들여쓰기에 따라 표기 검사를 생략할지 정한다.

- 공백이 없거나 한 칸이면 목록 밖에서 연 블록이다. 닫는 펜스까지 표기 검사를 생략한다.
- 공백이 두 칸이나 세 칸이면 `- 제안:` 항목 안에서 연 블록이다. 빈 줄은 건너뛴다. 내용이나 닫는 펜스 중 한 줄이라도 두 칸 미만으로 들여 쓰면 블록 전체에서 금지한 표기를 찾는다. 들여쓰기가 줄었다는 이유만으로 오류를 내지는 않는다.

리뷰 요약 끝줄은 본문과 분리한다. 일반 게시의 모델과 추론 수준 값에 `anywhere`를 적용하고 대리 게시라면 작성자 값도 검사한다. 각 값의 끝을 줄 끝처럼 검사하므로 `[`로 끝나는 값도 `invalid_footer`를 낸다. 바깥의 `sub` 태그는 끝줄 형식에 포함된다.

`forbidden`을 생략하면 이 표기 검사를 하지 않는다. 정의할 때는 `anywhere`와 `opening` 중 하나 이상을 키로 쓴다. 각 값은 비어 있지 않은 정규식 문자열을 하나 이상 담은 배열이다. `opening`은 목록 기호와 인용 기호 등을 처리하는 패턴 뒤에 붙여 컴파일한다. 예를 들어 전역 플래그를 정규식 맨 앞에서만 허용하는 환경에서는 `(?i)abc`를 단독으로 쓰면 컴파일에 성공하지만 `opening`에 넣으면 `(?i)`가 패턴 중간에 놓여 컴파일에 실패한다. `forbidden`에 `null`을 쓰거나 알 수 없는 키, 빈 배열, 컴파일할 수 없는 정규식을 넣으면 `FormatError`가 나고 명령은 종료 코드 `3`으로 끝난다.

## 4. 테스트

```sh
python3 -B -m unittest discover -s tools/formats -p 'test_asf_formats.py'
```

단위 테스트 68개는 전체 사례 외에 오류가 표시되는 위치와 정의 사이의 관계, 명령줄 결과를 확인한다. 두 버전에 모두 정의한 네 종류의 통과 사례를 다른 버전으로도 검사한다. 다른 버전의 본문 검사까지 통과하는 사례가 있으면 테스트가 실패한다.

PR의 첫 검토 항목 앞과 리뷰 요약 5절에서 `[X](README.md)`로 시작하는 문단은 허용한다. `[X] 설명`처럼 목록 기호 없이 체크 상자를 쓰면 `unexpected_line`을 낸다. 두 위치에서 각각 통과 사례와 차단 사례를 한 쌍으로 시험한다.
