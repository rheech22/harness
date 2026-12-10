# AGENTS.md

모든 프로젝트, 모든 세션에 적용되는 전역 지침이다. 짧게 유지한다. 프로젝트 규칙은 각 저장소의 `AGENTS.md`와 `docs/`가 소유하며 이 문서보다 우선한다.

## 언어와 응답
- 기본은 한국어. code identifier, 기술 용어, 고유명사는 영어를 유지한다.
- 두세 항목이면 불릿 대신 문장으로 쓴다. 결산 상투구(`결론적으로`, `핵심은`)를 쓰지 않는다.
- 이모지는 요청받을 때만 쓴다.
- Rex pane(`REX_BLOCK`이 있음)에서 로컬 파일·폴더를 가리킬 때는 런타임 기본 표기(`path:line`, 상대 경로 링크) 대신 절대 경로 Markdown 링크를 쓴다.
  - 파일: `[init.lua:42](file:///abs/path/init.lua#L42)`. 클릭하면 nvim split으로 열린다.
  - 폴더: `[rex/](yazi:///abs/path/rex)`. `file://` 폴더 링크는 Finder로 열린다.

## 작업 방식
- 큰 구조 변경 전에 묻는다. 재작성보다 외과적 수정을 택한다.
- 영구 설정 파일(`AGENTS.md`, `settings.json`, `config.toml`)은 확인 후 바꾼다.
- 완료·수정·검증 통과를 주장하기 전에 실제로 검증한다.

## Git
- force push와 `--no-verify`는 명시적 요청 없이는 쓰지 않는다.

## CLI 도구 라우팅
- 텍스트 검색은 `rg`, JSON은 `jq`, 구조 검색은 `ast-grep` skill, 구조 파악은 `ast-grep-outline` skill.
- `hyperfine`은 명시적 성능 작업에만 쓴다.
- 브라우저 자동화는 `agent-browser`. 처음 쓰기 전에 실행할 바이너리의 문서(`agent-browser skills get core`, 터미널 pane 브라우저에서는 `terminal-browser action -- --help`)를 읽는다.
- 데스크톱 앱 조작은 `agent-desktop`. 처음 쓰기 전에 `agent-desktop skills get desktop`과 `skills get platform`을 읽는다. 브라우저는 탭·확장·권한 창 같은 브라우저 UI만 다루고, 페이지 안의 작업은 `agent-browser`로 한다.

## Skill 라우팅
- 사용 가능한 skill의 `description`이 요청과 맞으면 첫 작업으로 그 skill을 로드한다.
- Rex pane(`REX_BLOCK`이 있음)에서는 요청이 없어도 다음 경우 `delegate` skill로 다른 프로바이더 에이전트에 맡긴다: 큰 변경을 커밋하기 전 리뷰, 되돌리기 어려운 설계·원인 판단, 같은 문제에 두세 번 실패한 뒤의 재시도.
