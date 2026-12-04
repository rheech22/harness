---
title: "Rex 탭 정리와 미루기"
domain: [common]
kind: guide
status: current
related:
  - delegation.md
  - fork.md
---

# Rex 탭 정리와 미루기

## 언제 쓰는가

사용자가 Rex 탭을 정리(은퇴, retire)하거나 미뤄(재우기, snooze) 달라고 할 때 씁니다. 예를 들어 "이 탭 은퇴시켜 줘", "내일까지 재우자", "두 시간 뒤에 다시 띄워 줘", "아까 은퇴시킨 리뷰 탭 다시 꺼내 줘" 같은 요청입니다. 이 가이드는 현재 세션이 Rex pane 안에서 실행되는 경우(`REX_BLOCK`이 설정됨)에만 적용합니다.

세 가지 동작은 Rex 설정이 제공하는 액션입니다.

| 동작 | 액션 | 하는 일 |
| --- | --- | --- |
| 정리(retire) | `retire` | 탭의 진행 표시를 지우고, 실행 중인 그대로 `retired` 세션으로 옮깁니다 |
| pane만 정리 | `retire_pane` | 탭을 공유하는 pane 하나만 떼어 정리합니다 |
| 미루기(snooze) | `snooze` | 탭을 `snoozed` 세션으로 옮겼다가 정한 시각에 원래 세션으로 되돌립니다 |
| 되돌리기 | `unretire` | 정리했거나 미룬 탭을 원래 세션으로 바로 되돌립니다 |

액션이 없으면 사용자에게 알리고 멈춥니다. `rex actions`에 이름이 있는지로 확인합니다.

## 절차

### 대상 탭 고르기

액션은 대상 pane이 속한 탭 전체에 적용됩니다. 대상은 `-s`와 `-b`에 같은 pane ID로 넘깁니다.

- 지금 대화 중인 탭: `$REX_BLOCK`. 이 탭을 정리하거나 미루면 지금 대화도 함께 옮겨집니다. 대화는 그대로 이어지며, 사용자는 해당 세션에서 탭을 찾아야 합니다.
- 다른 탭: `rex api call -s "$REX_BLOCK" session.view`의 창과 pane 목록(`label`, 탭 제목)에서 찾습니다. 정리된 탭은 `retired`, 미룬 탭은 `snoozed` 세션에 있으므로 `rex api call -s retired session.view`처럼 그 세션을 봅니다.
- 어느 탭인지 둘 이상으로 읽히면 추측하지 않고 사용자에게 묻습니다.

### 실행하기

```bash
rex do retire -s "$BLOCK" -b "$BLOCK"
rex do retire_pane -s "$BLOCK" -b "$BLOCK"
rex do snooze -s "$BLOCK" -b "$BLOCK" at=2h
rex do unretire -s "$BLOCK" -b "$BLOCK"
```

`snooze`의 `at`은 다음을 받습니다. `at`을 빼면 Rex 앱에 시각 선택 창이 떠서 사람이 골라야 하므로, 에이전트는 항상 넘깁니다.

| 형식 | 예 | 뜻 |
| --- | --- | --- |
| 숫자와 단위 | `20m`, `3h30m`, `1d` | 지금부터 그만큼 뒤 |
| 숫자만 | `45` | 그만큼의 분 뒤 |
| 시각 | `14:30` | 오늘 그 시각. 이미 지났으면 내일 그 시각 |
| 이름 | `evening`, `tomorrow`, `next_week` | 오늘 18시, 내일 9시, 다음 주 월요일 아침 |

이미 미룬 탭에 다시 `snooze`를 부르면 깨어날 시각만 바뀝니다.

정리했거나 재운 탭에서 사용자가 대화를 이어 가면, Rex 설정의 데몬이 몇 초 안에 그 탭을 원래 세션으로 되돌리고 snooze 예약을 지웁니다. 그래서 대화를 다시 시작하려고 `unretire`를 먼저 부를 필요는 없습니다. 작업 중에 정리한 탭은 그 작업이 끝나도 정리된 채 남습니다.

## 검증

각 명령은 JSON으로 결과를 돌려줍니다. `snooze`는 `until`에 깨어날 시각을, `retire`와 `unretire`는 옮겨 간 세션 ID를 줍니다. 탭이 실제로 옮겨졌는지는 대상 pane의 세션 이름으로 확인합니다.

```bash
rex api call -s "$BLOCK" session.view | jq -r .label   # retired, snoozed, 또는 원래 세션
```

사용자에게는 어느 탭을 어디로 옮겼는지와, 미룬 경우 깨어날 시각을 알립니다.

## 관련 문서

- [다른 프로바이더 에이전트에 작업 맡기기](delegation.md): 위임 pane은 끝나면 `retire_pane`으로 정리됩니다
- [대화를 새 Rex pane으로 fork하기](fork.md)
