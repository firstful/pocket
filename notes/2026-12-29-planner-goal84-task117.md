# 2026-12-29 planner — goal 84 / task 117 (fs_write torn overwrite)

Evidence (verified on disk today):
- HEAD 9bee75c (diary over a8b9ebc, task 116). CI a8b9ebc: static-checks + versions success, build-apk/build pending at check — do not claim green.
- Static-checks fallback today: 1977 pass / 0 fail / 1 warn. Goals 1-83 complete, next_task null.
- Last direct truncating user-data writes: fs_write in BOTH implementations uses
  `java.io.FileWriter(file, append).use { it.write(content) }` — AndroidTools.kt:812 and ToolRegistry.kt:202 (only 2 FileWriter sites in main code, grep-verified). On overwrite (append=false) FileWriter truncates in place: process death/battery mid-write leaves a torn workspace file and loses the previous complete content. The JSON stores fixed exactly this class in task 72 via tools/AtomicFileWrite.kt (unique sibling tmp + renameTo + delete-rename fallback + finally cleanup, pure JVM, AtomicFileWriteTest), and ProotManager markers in task 96; fs_write was missed.
- Remaining ChatScreen/Triggers/Invocations/Permissions rememberCoroutineScope uses re-audited: only loads (composition-scope correct, tasks 108/111/114), stream/flush/edit (58/110/112 deliberate), exportSession (116 deliberate exclusion: clipboard side-effect, re-tap cheap), network/scroll UI state. No further composition-scope writes to task.

Task 117: make fs_write overwrites atomic in both implementations:
- append=false -> AtomicFileWrite.writeTextAtomic(file, content) (file is the SandboxPath-resolved canonical File; mkdirs parent first as today). append=true -> keep FileWriter(file, true) append (atomic rewrite would require reading the existing file unbounded and would break long-running append workflows; a torn append only loses the appended tail, previous content intact). Document both + the mode/symlink caveat (rename replaces the resolved target path, losing custom file mode; symlink-to-inside still resolves to the same path).
- Preserve "Wrote N chars to path" reply + Error: catch shape in both files; no other semantics change.
- Static guard (extend check_atomic_store_writes or focused): forbid `FileWriter(file, append)` / non-atomic overwrite at both fs_write sites, pin writeTextAtomic branch + FileWriter(file, true) append branch per file, workflow watches (AndroidTools/ToolRegistry already watched — verify), README bullet (117). Mutations exit 1 (revert either site to FileWriter truncate, drop append branch, drop mkdirs).
- Existing AtomicFileWriteTest (task 72) covers the helper; no new test file needed unless executor extracts a pure decision (then TemporaryFolder JUnit4 + README tree line same commit — check_readme_inventory).
- No Gradle/device claims; CI first compile evidence.
