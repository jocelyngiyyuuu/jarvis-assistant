# Jarvis Current State

## Runtime

- Main process: `jarvis.py`, also run by `jarvis.service`.
- Local AI: Ollama; default text and vision model `qwen3-vl:4b-instruct`.
- Read-only assistant agent: 3 turns by default, capped at 6 in
  `jarvis_core/assistant_agent.py`.
- Separate `ai_bot.py` entry point: 15 turns; it is not the main Jarvis service.

## Verification

- Python tests: `.venv/bin/python -m unittest discover -s tests -q`.
- Model routing and speed check:
  `.venv/bin/python scripts/eval_local_ai.py qwen3-vl:4b-instruct --quick`.
- The evaluation reports wall time, Ollama token counts, load time, prompt
  evaluation time, generation time, and output tokens per second when supplied
  by Ollama.

## Next

- Measure local AI accuracy and latency with the evaluation script before
  changing prompts, context size, or models.
- Keep AI inference local through Ollama.

## Optimization update — 2026-11-20

- Deterministic, channel-scoped file/YouTube context (5-minute TTL), ordinal
  references, next-video commands, and workflows bounded to four search/open steps.
- GTK receives optional IPC progress frames and can cancel only read-only AI
  processing. Legacy final-response IPC clients remain supported.
- File opens retain existing window verification; video opens now verify owned
  target, URL, player video ID and readiness before reporting completion.
- Argument-free system-status/reminder tools are prefetched before inference;
  conversation lookups have a `(source, id)` index.
- AI lifecycle, workflows, action verification and IPC were extracted into
  dedicated `jarvis_core` modules. The remaining legacy router is unchanged in
  structure and can be extracted gradually.
- Local one-question status benchmark with fixed synthetic evidence: same answer,
  2 model calls / 7.84 seconds before, 1 call / 1.29 seconds after. This is one
  sample with model caching effects, not a general speedup guarantee.
- Validation: 501 Python tests passed; changed Python modules compile; git diff
  whitespace checks passed. Live service IPC confirmed new help/progress frames.
- GTK was exercised in Xvfb with real Ollama: progress displayed, cancellation
  returned control, input/send became available again. Video navigation verification
  has controlled unit coverage; live YouTube playback was not exercised.
- jarvis.service was restarted with the updated backend and is active.

## Conversational update — 2026-11-20

- `jarvis_core/dialogue.py` centralizes conversational style, polite-request
  normalization, discussion/negation guards, bounded history and typed-plan validation.
- Casual chat and corrections bypass command guessing. Affirmations without a
  pending command are conversational; existing confirmation flows stay separate.
- Both agent and task router receive channel-scoped prior history; current result
  context is supplied to task planning. History now includes up to 20 events with
  a 12,000-character total budget and bounded per-message content.
- Natural requests can map to existing file/YouTube/result-selection/volume handlers.
  Query text cannot add workflow steps. Plan type, direction and target are checked.
- Chat preserves action lists, while explanatory followups keep conversational focus.
  Acknowledgements do not requery local data; evidence followups use the immediate
  prior user topic rather than an unrelated older topic.
- Discord chat uses typing indicators and one final answer; file search does not
  require a browser profile. Reply/attachment capture happens under the command lock.
- Validation: 527 unit tests passed. Local `scripts/eval_dialogue.py` produced the
  expected plan for 6/6 non-executing functional cases; four conversational cases
  were manually inspected. Small-model replies still vary and can contain factual
  errors, so this is not a general conversational quality score.
- Live service IPC verified natural chat/thanks/negation with progress frames;
  a repeated check confirmed YouTube targets were unchanged. Device control now
  accepts polite wrappers through the existing device handler; the fan test used
  a mocked sender and did not operate physical hardware.
- Test isolation incident: the existing partial-close fallback test called the
  live GNOME bridge and reported closing one actual window. Its identity was not
  recorded. `ChromeShortcutCloseTests.setUp` now mocks native bulk-close for the
  entire fallback-test class. The complete 527-test suite then passed.

## Hidden Gmail checks — 2026-11-20

- Background Gmail checks connect through headless Chrome and never launch a
  visible window. Existing visible browsing is reused without adding/focusing tabs.
- Explicit opens promote a validated headless browser to a visible process with
  the same profile, stopping the headless owner first. Ownership/session caches
  are invalidated so MCP reconnects to the new process.
- `get_mcp_session` uses headless startup; `open_chrome` retains visible launch.
- Validation: 538 tests passed, including eleven headless/promotion/notification
  routing cases. Tests mock all browser launch/termination effects.
- Headless polling reuses Gmail's redirected /mail/u/N/ target instead of
  opening duplicate authuser URLs. Background reads retry account/title discovery
  while a newly started Gmail tab loads.
- Live verification after service restart: headless process confirmed, zero
  visible Jarvis Chrome windows, one Gmail tab, and Gmail inbox read succeeded.
- Live check after service restart confirmed: headless=true, zero visible
  Jarvis Chrome windows, Gmail read succeeded, and exactly one Gmail tab remained.
- A real isolated-profile/Xvfb smoke test passed the complete headless -> visible
  -> closed -> headless cycle. Chrome child processes are reaped on termination
  so a zombie /proc entry cannot block mode switching.

## Daily Gmail digest — 2026-11-20

- Added persistent `GmailDigestStore`, a daily scheduler and Discord-only delivery
  at 22:00 Asia/Ho_Chi_Minh. Each window covers previous 22:00 through current 22:00.
- Read/unread and archived received threads are searched; spam/trash/self-sent
  mail is excluded. The reader uses a created background CDP target and closes
  only that target after revalidating browser ownership. User browsing is preserved.
- Summaries use local Ollama with preview fallback. Daily delivery never invokes
  speech, marks mail read, or copies private content into the shared chat timeline.
- Delivery chunks and progress survive restart; completed windows are skipped.
  Latest missed window is retried. New schedules enabled after 22:00 start next day.
- Added enable/disable/status commands and help entries. Configuration defaults
  disabled for a new store; this user's explicit schedule is enabled on install.
- Validation: 555 tests passed, including schedule/timezone/restart, delivery
  continuation, silent output, preview fallback, and background pagination cases.
- Real read-only preview succeeded on Gmail in headless Chrome (3 matching threads).
  Full pipeline dry-run captured one report in a mocked Discord channel, skipped
  duplicate delivery, made zero real Discord sends and zero speech calls.
- Enabled this user's persistent schedule: first window ends 2026-11-20 22:00
  Asia/Ho_Chi_Minh. Gmail account and Discord destination are configured.
