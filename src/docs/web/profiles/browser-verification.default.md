---
title: "브라우저 검증 프로젝트 프로필 (기본값)"
domain: [web]
kind: profile
status: current
related:
  - ../browser-verification.md
---

# 브라우저 검증 프로젝트 프로필 (기본값)

[브라우저 검증](../browser-verification.md)이 프로젝트마다 달라지는 값을 읽는 자리입니다. 프로젝트 저장소에 `docs/profiles/browser-verification.md`가 있으면 그 문서가 이 기본값을 대체합니다. 프로젝트 프로필은 아래 절 제목을 그대로 쓰고, 정하지 않은 절은 기본값을 따릅니다.

## dev server

로컬에서 띄우는 명령과 주소입니다. 기본값은 `package.json`의 `dev` 스크립트와 그 출력에 나온 주소입니다. 연결되는 backend 환경을 정하는 파일도 적습니다. 예: `pnpm dev`, `http://localhost:3000`, `.env`.

## 로그인

로그인 경로와 인증 방식입니다. 기본값은 없음이며, 처음 확인할 때 사용자에게 묻습니다. 테스트 계정 자체는 여기 적지 않고 사용자에게 받습니다. 예: `/sign-in`, 휴대폰 번호 + 인증번호.

## Playwright 위치

Playwright 스크립트가 `createRequire`로 불러올 `package.json`의 경로입니다. 기본값은 저장소 루트의 `package.json`입니다. 모노레포에서는 Playwright가 설치된 앱 패키지를 적습니다.

## 프로젝트 고유 함정

가이드의 문제 해결 표에 더할 프로젝트 고유 증상과 해결입니다. 기본값은 없음입니다. 예: 로그인 직후 뜨는 특정 팝업을 닫는 버튼 이름, 스트리밍 완료를 뜻하는 프레임.
