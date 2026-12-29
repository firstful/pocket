# 2026-12-29 planner — goal 78 / task 110 (session file IO off Main dispatcher)

Evidence (verified on disk today):
- ChatScreen `rememberCoroutineScope().launch` (Main) -> performSend -> AgentSessionManager.run()
  -> saveCurrentSession() (:241/258/270/354/365/424) -> saveSession() (:75) does
  SessionPolicy.trimToFit (JSON encode per dropped message) + encodeToString + AtomicFileWrite
  file IO synchronously on the Main dispatcher after every round/tool call.
- listSessions/listArchivedSessions (decodeListedSessions, up to 50 files <=4MiB) called from
  ChatScreen Main contexts: :162, :561 (pick latest), :569 (auto-archive sweep), plus loadSession
  at :397/:460/:501/:559 (397/460 presumably in launches). Tool execute got IO dispatch in task 56;
  session persistence IO did not. Jank/ANR risk on slow storage during streaming + resume.
- HEAD 2d8e210 (task 109) CI green; static-checks fallback today 1845 pass/0 fail/1 warn.

Task 110: move AgentSessionManager session file IO off caller dispatcher:
- Preferred: make saveSession/loadSession/listSessions/listArchivedSessions/archive/unarchive/pin/unpin
  suspend with internal withContext(Dispatchers.IO) around encode+trim+decode+write, updating all
  callers (ChatScreen launches/LaunchedEffect, AgentBridgeService, any others — grep first).
  Narrower acceptable variant: wrap run()'s saveCurrentSession calls + list decode in IO at call sites,
  but internal dispatch protects future callers; executor judges, document choice.
- Keep CE rethrows (task 90) + quarantine (37/38) + atomic writes (72) semantics; withContext(IO)
  must not swallow CancellationException.
- Static guard: structural needles (withContext(Dispatchers.IO) in save/list segments, suspend
  signatures), workflow watch (AgentSessionManager.kt already watched), README note.
  Watch segment windows (tasks 52/53/89 lessons) + indentation-pinned needles.
- No Gradle/device claims; CI first compile evidence (all call sites must compile — grep exhaustively).
