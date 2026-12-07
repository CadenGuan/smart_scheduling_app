---
id: agent-preference-pivot-sync
title: Sync preference changes between Edit Preferences and the agent
sprint: 2
story: "As an interactor with the agent, I want coherent answers."
assignee: srhsenth
estimate_hours: 6
pr: https://github.com/CadenGuan/smart_scheduling_app/pull/5
---

# Sync preference changes between Edit Preferences and the agent

## Description

Students can change their scheduling preferences in two places: the **Edit Preferences** modal on the dashboard, and by asking the agent in chat (the `update_schedule_preferences` tool). Today these two paths do not agree. A large change such as a new target term or credit load (a "macro pivot") can leave the calendar showing a stale schedule, and the agent is never told that the student's preferences changed, so its next answer is out of date. The agent tool also sends every field on every call, so a small change like "keep Fridays free" resets credits to 15 and wipes the schedule.

This task routes both paths through one service, tells the agent when a pivot happens, and has the agent rebuild the schedule. Implemented in PR #5 (https://github.com/CadenGuan/smart_scheduling_app/pull/5).

## Specs

As of sprint 2, preference changes should do the following:

1. Both `PUT /api/users/:id` (and `PUT /api/users/:id/preferences`) and the agent's `update_schedule_preferences` tool go through `PreferenceSyncService` (`server/src/services/preferenceSync.service.ts`), so both follow the same macro-pivot rules.
2. `handleMacroHardPivot` returns a change summary (which fields changed, whether pinned courses were cleared, and whether the schedule needs a rebuild). The preference routes return it to the client as `meta.schedulePivot`.
3. On a macro pivot, the server records a `SYSTEM` notice in the conversation history that names each changed field and says whether pinned courses were cleared.
4. In mock-agent mode the server rebuilds the schedule itself. In real-agent mode the server clears the stale schedule and the client asks the agent to rebuild it, exactly once, with no follow-up loops. If the agent already proposed replacement courses in the same turn, no rebuild is requested.
5. A soft adjustment (for example free days) keeps the current schedule, records no notice and requests no rebuild.
6. The chat shows `SYSTEM` notices as inline notices, not as agent message bubbles.

Agent changes:

1. Every field of the `update_schedule_preferences` tool is optional, and the tool accepts `target_term`. Only the fields the student asked to change are sent.
2. `SYSTEM` history entries are given to the LLM as app notices, not as assistant turns (`agent_service/agent_api/prompt_builder.py`).

## Requirements

- A soft preference change must never reset target credits or clear the schedule.
- The client must request at most one agent rebuild per pivot. A rebuild requested while a message is in flight is queued, not dropped or duplicated.
- Messages written in the same second must keep their insertion order in the conversation history.
- CI runs on Node 22 and 24 and starts the mock agent before the server tests.

## Acceptance criteria

The following types of tests should be in the test suite, and the code must pass all of them without lowering current coverage.

- Server: the pivot notice describes each changed field and mentions cleared pinned courses (`server/tests/preferenceSync.test.ts`).
- Server: through Edit Preferences, a credit change in mock mode rebuilds server-side and records a `SYSTEM` notice; a term change in real-agent mode clears the schedule and asks the client to rebuild; a free-days change keeps the schedule and records no notice.
- Server: through the agent tool, a term change clears the stale schedule and requests a rebuild, unless the agent proposed replacement courses in the same turn; a soft adjustment returns no pivot.
- Server: messages written in the same second keep insertion order.
- Client: the rebuild prompt names the changed fields, a rebuild is sent exactly once, a rebuild requested mid-message is queued, and `SYSTEM` messages render as notices (`client/tests/agentWorkspace.test.ts`).
- Client: after saving preferences the dashboard asks the agent to rebuild only when the server says so, only refreshes history in mock mode, and leaves the agent alone for soft adjustments (`client/tests/dashboardIntegration.test.ts`).
- Agent: `update_schedule_preferences` sends only the requested fields, and history presents `SYSTEM` notices as app context (`agent_service/tests/test_agent_api.py`).
