---
name: chapter-run
description: >-
  Drive one chapter from source text to an audited movie without stopping
  between stages. Use when running a chapter, continuing a build, or when
  chapter_status names a next stage. Do not use to patch one plate or one
  sentence in an already published version.
---

# Chapter run

The gauge is `python3 scripts/chapter_status.py`. It names one next stage and
exits. This skill is the loop that keeps taking that stage until the movie is
complete. Speed is not the goal. A finished stage is not a place to stop, a
thinned stage is not a finish, and a status paragraph is not a return.

```bash
python3 scripts/run_script_stages.py --work <id> <N>
```

Accelerando has no `--work`. The runner prints one line and exits:

| Line | Do this |
|---|---|
| `next: <id>` | That stage is judgment or stills. Do it in this turn, then call the runner again. |
| `done` | The rail has nothing left. This is the only completion return. |
| `blocked: no source` | The chapter text is not on disk. Stop. Do not invent it. |
| `FAIL …` | The command or its gate failed. Fix the class (rule, gate, or script), then call the runner again. Do not ask. |

## When the runner stops on a stage

- **Agent stage** (`classify`, `bibles`, `voice`, `locks`, `scenery`, `plates`, `cut`): decide per item and write the artifact the rail names. A generator that emits judgment-shaped output is not this stage. Then call the runner again.
- **Cut:** one segment file per span until every unit is inside some `unit_range`, then `validate_cut` on each. A FAIL — a gap, an uncovered sentence, a hold on the cap — is the rest of this stage. The gauge names the missing spans. Derive a same-scene angle onto each one, reseat, validate again. Stay in the stage until that is done. Do not describe the failure and stop, and do not thin the harvest, reuse one prompt, or relabel an angle to clear a gate so a file can be assembled sooner.
- **Stills:** grind in this session until `stills_queue.py status` owes nothing. Do not end the turn while plates are owed. `build_supervisor.py` is crash recovery, not the cadence. GenerateImage uses a Cursor-pool model. A later plate of a locked scene is not served until it names the scene's first still.
- **Audit** (last stage, and the release check): once the master exists, this is the next stage even when an earlier stage is short. A short harvest does not postpone it. `python3 scripts/watch_chapter.py --master <master>`. Open every image under `watch/pairs/`, in order. Each image is one cut: the frame that just played on the left, the frame that plays now on the right. On every pair, check place, light, wardrobe and body, prop identity and state, screen direction and eyeline, action, scale, and who is in the room. Write one Continuity row per cut in `docs/audits/ch{NN}_<YYYY-MM-DD>.md`, then `python3 scripts/validate_audit_continuity.py --master <master> --audit <that file>`. The place sheets (first still on the left) are the second look. Land findings as rule, gate, or skill edits. Do not patch this chapter's plates, cuts, or buckets. Naming the video path while that file is missing, or while the continuity gate is red, is the stop. Then call the runner again. If those edits made a stage stale, the gauge sends the loop back.

Return to the operator only for `done` or `blocked: no source`. A paragraph that explains a failed cut, a missing video, or which stage is left is the stop this loop exists to forbid. Call the runner again.
