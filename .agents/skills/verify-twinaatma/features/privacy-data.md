# Preserve private data through capture, export, and maintenance

Memory remains local by default, external writes require scope, and maintenance cannot destroy source material or unrelated configuration.

## Sub-features

- PRIVACY.1. Synthetic secrets and disallowed sensitive content follow an explicit capture policy.
- PRIVACY.2. Host data, logs, and bundles expose only permitted content.
- PRIVACY.1 source boundary. Ordinary project facts and contextual preferences auto-persist. Explicit `privacy=exclude|credential|sensitive-third-party` capture metadata and matching legacy frontmatter refuse admission. Credentials are recognised by a finite list (`knowledgeos/credentials.py`); a value that only looks like a password is hidden in every text that is given, and the note stays (`tests/test_hidden_value.py`). Only a mark, a clear credential or a forgotten text withholds a note (`RememberingPolicy.withheld_for`), and a save asks that question before it writes. A privacy mark is recognised by its key and value in many languages (`knowledgeos/marks.py`, `tests/test_privacy_marks.py`); an unknown value keeps the note private. No rule judges what a text is about: the assistant is told in words not to save sensitive details of other people.
- Retention and correction. `memory_get_note` supplies the exact reviewed `sha256`. After an explicit forgetting request, call `memory_forget(path_or_id, expected_sha256)`. It preserves sources and takes the note and each copy with the same text (`text_key`) out of recall and exports; `also_forgotten` names the copies. Every other note stays whole, and `still_says` gives each sentence that others say too, with their paths, the rarest first; `was_replaced_by_it` names a value that the forgotten note had replaced, and `ask` says how the profile changes. An assistant cannot save a forgotten sentence again while no note says it (`refuse_forgotten`). [The reference](../../../../docs/reference.md#forgetting) lists how a sentence is known again, bound to `tests/test_forgetting.py`. `memory_supersede` records two reviewed source paths and hashes; the prior direct read is labeled historical and current recall uses its replacement. Neither tool changes Self.
- DATA.1. Export refuses overlapping source targets and existing unowned output.
- DATA.2. Link/schema/ID maintenance preserves original notes on failure.
- DATA.4. Tool instructions, unchanged owned reports and synthetic verification vaults are excluded from personal-memory indexing. User edits remain personal evidence.
- DATA.3. Restore verifies content and declares external approval-state dependencies.
- DATA.5. Hook installation preserves existing hooks, honors contained custom paths and reports failed publication truthfully.
- DATA.6. Both validation commands distinguish valid personal data from precise schema, ID and link defects.

## How to get to it (user POV)

Share information, export a selected project, update links or schema, or restore a backup. Optional Notion publishing is separate from memory operation.

## What checks it

Preconditions: read how each source-only script finds its vault. Use a complete task-owned checkout copy with synthetic notes. Never run an export probe in the working vault. Run one suite with `python -B -m unittest discover -s tests -p <file>`.

- Remembering policy. `tests/test_privacy_policy.py`, `tests/test_privacy_authority.py`, `tests/test_privacy_normalization.py`, `tests/test_policy_snapshot.py`, `tests/test_refresh_policy_boundary.py` and `tests/test_pattern_reuse.py`: admission and refusal of marked and credential-like content; historical corrections; a signed list that a changed copy in the vault can only add to. `tests/test_left_out.py`: one note, row or line that is withheld or unreadable takes nothing else away, and `doctor` names it.
- Forgetting. `tests/test_forgetting.py`: notes of a year and of random vaults, a series of minutes, mails and diaries, labels that name the forgotten note, small notes, moved and copied notes, lists of older versions, and each entry of the two lists of the reference. Every other note is read before and after. The simulator step is `forget_one_of_a_series`.
- Marks. `docs/private-marks.md` is the table, and `TheWrittenTable` reads it.
- The privacy reader. `tests/test_privacy_metadata_comments.py` and `tests/test_privacy_yaml_oracle.py` (random texts against a full YAML parser; needs PyYAML). See [the first day](first-day.md).
- Credentials, collaboration and diagnostics. `tests/test_credentials.py`, `tests/test_privacy_sensitive_relations.py` and `tests/test_privacy_diagnostics.py`: `self pending` and the drift report withhold an excluded source and fail closed when the policy state is unavailable.
- Reads of a bound source. `tests/test_source_binding.py`: a path outside the vault, a hard link, a symbolic link and a replaced file are refused.
- Note census. `tests/test_note_census_types.py`, `tests/test_template_census.py`, `tests/test_generated_census.py` and `tests/test_recall_repairs.py`: tool instructions, caches, fixtures and nested synthetic identities are not personal memory; a person's edit to a generated report is.
- Export and maintenance. `tests/test_data_repairs.py` and `tests/test_id_maintenance.py`: export refuses an overlapping source, an existing output and a linked path, and a fresh bundle keeps its source and manifest; link and ID maintenance keep identity, proposals, fenced examples and mixed line endings, and a failed write keeps the whole note.
- Generated writers. `tests/test_generated_writer_faults.py`: a failed commit keeps the original reports and a retry converges.
- Validation. Classes `SchemaTests` and `VaultIntegrityTests` in `tests/test_core.py` and class `ValidatorRootGuideTests` in `tests/test_journey_gaps.py`.
- Publishing. Class `NotionPublishingTests` in `tests/test_learning_repairs.py`: a dry run and an unselected note never call the transport. Real publishing needs the owner's explicit authorization and a reviewed selection.
- Inventory control. `iter_markdown` is the raw source inventory for validation and maintenance; `observe_sources` applies the narrower personal-memory admission. An invalid excluded source must still give validation errors, with private values redacted.

Not checked by any script: hook installation in a real Git repository with a custom `core.hooksPath`, data operations from an installed package, and a restore of a bundle to a new machine. The driver for each was removed on 13 November 2026; the last commit that holds it is `69bec1e`.

## Gotchas

Focused deterministic source checks do not certify complete privacy enforcement, installed-host data operations or restore. Finite patterns cannot recognize arbitrary sensitive meaning. Forgetting does not classify arbitrary paraphrases, and corrections refer to exact reviewed sources. The signed record outside the vault decides what is forgotten. The copy in the vault may only add to it, and what it adds is never signed. A copy that is missing, damaged or older (a restored backup) takes nothing away and is written again at the next chat. A record that cannot be verified still withholds what it lists, and `doctor` names the cure. Memory is refused as a whole only when a list is there and neither of the two can be read. The simulator lives these cases: a restore, the loss of the state folder, a planted copy, bent files, a stop at each file operation. Two devices that write at the same time and a power loss need their own evidence. Genuine-host selective capture, note-instruction handling, correction advice, complete local log coverage, optional publishing transport and restore remain separate gates. The export continues to refuse existing output, source overlap and linked paths. Artifact-observer registration is observation only and never authorizes deletion.

Diagnostic policy checks also cover `self pending` and the source drift report. They withhold excluded source references, fail closed when policy state is unavailable, and preserve ordinary sources. Drift reports current permitted personal-note activity, never treating edit counts as belief evidence. Root diagnostic controls use a real pending CLI; their Git-history input is stubbed and is not genuine Git acceptance.
