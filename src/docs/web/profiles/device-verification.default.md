---
title: "모바일 기기 검증 프로젝트 프로필 (기본값)"
domain: [web]
kind: profile
status: current
related:
  - ../device-verification.md
---

# 모바일 기기 검증 프로젝트 프로필 (기본값)

[모바일 기기 검증](../device-verification.md)이 프로젝트마다 달라지는 값을 읽는 자리입니다. 프로젝트 저장소에 `docs/profiles/device-verification.md`가 있으면 그 문서가 이 기본값을 대체합니다. 프로젝트 프로필은 아래 절 제목을 그대로 쓰고, 정하지 않은 절은 기본값을 따릅니다.

## 실행 명령

보조 스크립트를 부르는 명령입니다. 기본값은 스킬 번들의 스크립트를 직접 실행하는 `node <skill-dir>/scripts/device.mjs`입니다. 프로젝트가 스크립트를 저장소에 두고 package script로 감쌌다면 그 명령을 적습니다. 예: `npm run device --`.

## 앱 ID

검증 대상 앱의 빌드 종류별 식별자입니다. 기본값은 없음이며, 없으면 모바일 Safari·Chrome 탭만 검증하거나 실행할 때 직접 지정합니다.

| 빌드 종류 | iOS bundle ID | Android application ID |
|---|---|---|
| (없음) | 예: `com.example.app.dev` | 예: `com.example.app.dev` |

`doctor`에서 Android 앱 버전을 함께 보려면 Android application ID를 `--android-app`에 쉼표로 이어 넘깁니다.

## iOS runner 서명

`agent-device`의 XCTest runner를 실물 iPhone에 설치할 때 쓰는 값입니다. 기본값은 지정하지 않음이며, 이때는 `agent-device`의 기본 서명 동작을 따릅니다.

| 항목 | 값 |
|---|---|
| 서명 팀 ID | (없음). `--team` 또는 `AGENT_DEVICE_IOS_TEAM_ID` |
| runner bundle ID | (없음). `--runner-bundle-id` 또는 `AGENT_DEVICE_IOS_BUNDLE_ID`. 예: `com.example.agentdevice.runner` |
| 기기 등록 절차 | (없음). 팀 계정에 기기 UDID를 추가하는 담당과 확인 절차 |

runner bundle ID를 바꾸면 runner를 다시 빌드해야 하므로 한 번 정한 값은 유지합니다. 팀 계정에 기기를 추가하는 일은 계정 변경이므로 사용자 확인 뒤 진행합니다.

## WebView 검사를 허용하는 빌드

앱 WebView를 WebKit 원격 연결이나 CDP로 검사할 수 있는 빌드 종류입니다. 기본값은 debug 빌드만 허용입니다. 출시 채널 빌드에도 검사를 허용하는 종류가 있으면 그 이름과 허용 정책을 소유한 문서를 적습니다.

## 계정과 부작용

기기 검증에 쓰는 계정과, 누르면 서버에 기록이 남는 동작입니다. 기본값은 개발 환경의 테스트 계정이며, 기록이 남는 동작은 검증 대상일 때만 실행하고 실행했으면 작업 보고에 적습니다.

## 근거 기록

기기 검증 근거를 남기는 자리입니다. 기본값은 작업 보고이며, 보고에는 기기 모델, OS 버전, 앱 빌드 종류와 버전, 연결 방식을 함께 적습니다. 프로젝트가 검증 기록 문서나 PR 템플릿을 따로 두면 그 경로를 적습니다.
