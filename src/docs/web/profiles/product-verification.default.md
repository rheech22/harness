---
title: "제품 변경 검증 프로젝트 프로필 (기본값)"
domain: [web]
kind: profile
status: current
related:
  - ../product-change-verification.md
  - ../interaction-implementation.md
---

# 제품 변경 검증 프로젝트 프로필 (기본값)

[제품 변경 검증](../product-change-verification.md)과 [상호작용·로딩·콘텐츠 구현 규칙](../interaction-implementation.md)이 프로젝트마다 달라지는 값을 읽는 자리입니다. 프로젝트 저장소에 `docs/profiles/product-verification.md`가 있으면 그 문서가 이 기본값을 대체합니다. 프로젝트 프로필은 아래 절 제목을 그대로 쓰고, 정하지 않은 절은 기본값을 따릅니다.

## 지원 플랫폼

검증 대상 플랫폼 목록입니다. 기본값은 데스크톱·모바일 브라우저입니다. native 앱이 같은 화면을 WebView로 띄우면 iOS·Android 앱을 추가하고, 지원하는 최소 OS 버전을 적습니다.

## 추가 시나리오

가이드의 시나리오 표에 더할 프로젝트 고유 행입니다. 기본값은 없음입니다. 예: 결제 수단별 실패, 오프라인 저장 후 동기화.

## 근거 기록 위치

검증 기록을 남기는 자리입니다. 기본값은 PR 본문입니다. PR이 없는 작업은 작업 보고에 남깁니다.

## 대표 과제

지침을 바꾼 뒤 연결을 확인할 대표 과제 목록입니다. 기본값은 없음이며, 프로젝트에서 반복해서 피드백을 받은 사례로 채웁니다. 예: 낙관적 표시의 확정 전후 비교, 목록의 마지막 항목 삭제, 캐시된 화면 재진입, 처리 중 이탈·복귀, OS 뒤로가기.

## 프로젝트 문서 위치

구현 규칙이 역할 이름으로 가리키는 프로젝트 문서입니다. 기본값은 없음이며, 문서가 없으면 해당 규칙은 코드에서 직접 확인합니다.

| 역할 | 경로 |
| --- | --- |
| 아키텍처(로직 배치) 규칙 | (없음). 예: `docs/architecture/fsd.md` |
| 앱 셸(스크롤 소유자·safe-area) | (없음). 예: `docs/architecture/app-shell.md` |
| native 브릿지 계약 | (없음). 예: `docs/contracts/bridge.md` |
| 실시간 연결 정책 | (없음). 예: `docs/architecture/websocket.md` |
