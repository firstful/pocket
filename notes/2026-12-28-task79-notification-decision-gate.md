# Task 79 (goal 52) — bound NotificationTriggerService decision queue

Commit 1f3604d pushed. CI: static-checks SUCCESS; build-apk/build pending at report — do not claim green. No local JVM/Gradle; CI testDebugUnitTest is first compile evidence for the new gate/test.

## Design
- New pure-JVM `triggers/NotificationDecisionGate.kt`: AtomicBoolean CAS `tryAcquire()` / `release()` / `isInFlight()` (HeadlessRunGate pattern, decision-scoped name).
- Service field `decisionGate` — NotificationTriggerService is a singleton Service instance, so one field bounds all notifications (receivers needed the AgentApp companion in task 75 because they're recreated per broadcast; a Service is not).
- Claim happens on the callback thread BEFORE `scope.launch`. Claiming inside the launched coroutine would NOT bound anything — the launch queue itself is the unbounded structure. Busy claim -> `Log.d` drop + return before launch. Deliberately no TriggerLog/telemetry record per drop: a flood would then force a synchronized file append per notification.
- Release in the launched coroutine's `finally` — only reachable when this notification acquired, so a drop can never clear another decision's hold (same invariant as task 75's conditional release, different shape).
- Gate covers the DECISION only (opt-in read + rule load/decode/regex + dedupe/rate-limit/sessionRunning CAS + startAgentSession launch). It does NOT cover the agent run — `sessionRunning` still does. Later decisions still evaluate while an agent runs, preserving MIN_INTERVAL_MS/dedupe semantics. `decisionMutex` retained (task-66 guard chain still pins launch<mutex<opt-in<rule<CAS<recent).

## Verification
- `NotificationDecisionGateTest.kt`: 5 JUnit4 pure-JVM (exclusivity, release-reacquire, double-release, release-without-acquire, independent instances).
- Guard `check_notification_decision_gate` in scripts/static-checks.py: fallback 1468 pass / 0 fail / 1 warn (was 1446 after task 78). Structural needles: gate CAS/set/API/purity, service field, ordering tryAcquire < busy Log.d+return < scope.launch < handleNotification < exact `} finally { decisionGate.release() }` block, acquire/release count==1 in service file, mutex<CAS preservation, workflow watches (gate path added to static-checks.yaml; service already watched), test needles, README bullet+tree needles.
- 8 mutations on /tmp/mut79 exit 1 (acquire block removed, finally-release removed, busy return removed, CAS gutted to get(), workflow watch dropped, test renamed, README phrase gutted, gate deleted); clean/restored exit 0. Restore in copies = cp from real repo (copy's .git HEAD is pre-fix; git checkout there would revert the fix — task 73 lesson).

## Next
Goal 52 all-done (78 tar caps, 79 this) -> complete. Future planner: create goal 53 fresh from a gap scan; do NOT resurrect 52. On-device first-launch validation remains device-gated (don't fake).
