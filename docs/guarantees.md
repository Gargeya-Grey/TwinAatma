# Guarantees and their tests

Each line is something TwinAatma promises, with the test that fails when the promise is
broken. `tests/test_docs.py` fails when a test named here no longer exists. What the
product does not defend against is in [the threat model](threat-model.md).

| Guarantee | Proven by |
|---|---|
| The agent cannot apply a Self change by itself | `GateBoundaryTests.test_approve_interactive_itself_refuses_without_a_tty`, `GateLeverageTests.test_mcp_accept_refuses_even_with_a_plausible_code`, `test_gate_command_refuses_without_a_terminal` |
| Not even a piped `y` applies a proposal | `GateBoundaryTests.test_piped_answer_is_refused_not_read_as_a_yes` |
| `Self.md` cannot be changed by a forged or hand-written proposal | `SelfGateTests.test_forged_origin_without_base_hash_is_refused`, `GateLeverageTests.test_forged_ledger_row_is_ignored` |
| What the approval screen shows is what gets applied | `GateBoundaryTests.test_editing_proposal_metadata_invalidates_it`, `RoundElevenRegressionTests.test_approval_screen_ignores_metadata_written_into_the_summary`, `test_frontmatter_lookup_stops_at_the_closing_fence` |
| A proposal whose text was edited on disk is refused | `SelfGateTests.test_tampered_proposal_body_is_refused` |
| A hardlink or symlinked `Self.md` cannot be used to write identity | `GateLeverageTests.test_hardlinked_proposal_is_refused`, `test_symlinked_self_is_refused` |
| Rejecting cannot be redirected into `Self.md` | `GateBoundaryTests.test_reject_cannot_be_redirected_into_self_md`, `test_reject_cannot_append_to_a_file_the_gate_did_not_render` |
| A proposal cannot create, hijack, or hide sections (including via raw HTML) | `SelfGateTests.test_patch_cannot_inject_sections`, `GateBoundaryTests.test_raw_html_is_refused_in_every_form`, `GateLeverageTests.test_heading_with_leading_space_still_counts_as_structure` |
| Neither the destructive ratio nor the approval diff can be fooled by markup that draws nothing | `GateBoundaryTests.test_raw_html_cannot_hide_a_wipe`, `test_a_mismatched_fence_cannot_hide_a_wipe` |
| Setext and `#` headings cannot inject a section | `GateBoundaryTests.test_setext_and_h1_headings_cannot_inject_sections`, `test_document_shape_sees_h1_and_setext_headings`, `test_a_one_character_setext_underline_is_still_a_heading` |
| An unclosed code fence cannot hide the rest of a section | `GateBoundaryTests.test_an_unclosed_code_fence_is_refused` |
| A terminal escape cannot hide text from the approval screen | `GateBoundaryTests.test_terminal_escapes_cannot_hide_a_rule_from_the_approval_screen`, `test_c1_terminal_controls_are_refused_too` |
| Invisible, filler, or reordering characters cannot slip a patch through | `GateLeverageTests.test_invisible_only_patch_is_refused`, `GateBoundaryTests.test_bidi_override_is_refused`, `test_blank_filler_cannot_fake_a_non_destructive_replace`, `test_invisible_format_characters_are_refused` |
| Ordinary emoji and non-Latin orthography are not accused of hiding text | `GateBoundaryTests.test_an_unexpected_format_character_is_refused_but_real_script_is_not` |
| A busy gate says "try again", not `TimeoutError` | `GateBoundaryTests.test_a_busy_gate_answers_with_a_sentence_not_a_traceback` |
| The approval screen renders your own text on any console, and a closed stdin is a no | `GateLeverageTests.test_the_approval_screen_survives_a_note_the_console_cannot_encode`, `test_a_closed_stdin_is_a_no_not_a_traceback` |
| Padding cannot pay for deleting a section | `GateBoundaryTests.test_padding_cannot_pay_for_deleting_a_section`, `test_a_padded_wipe_is_refused_through_the_tool_surface` |
| A destructive whole-section replace needs explicit consent, and the waiver is named on screen | `GateLeverageTests.test_destructive_replace_needs_explicit_permission`, `GateBoundaryTests.test_approval_preview_shows_removals`, `RoundElevenRegressionTests.test_destructive_waiver_is_confirmed_separately` |
| Approving one line does not rewrite the whole identity file, not even when one line has a stray CRLF | `GateBoundaryTests.test_approval_does_not_rewrite_line_endings`, `RoundTwelveRegressionTests.test_one_stray_crlf_does_not_rewrite_the_whole_identity_file` |
| A Windows-sourced patch can still be approved | `GateBoundaryTests.test_crlf_patch_can_still_be_approved` |
| A moved vault keeps its pending proposals | `GateBoundaryTests.test_moving_the_vault_keeps_pending_proposals_valid` |
| Re-running `init` keeps the vault id and does not orphan proposals | `InitSmokeTests.test_reinit_keeps_the_vault_id_so_proposals_stay_verifiable` |
| Reject only touches Self proposals | `SelfGateTests.test_reject_cannot_touch_notes_outside_proposals_dir` |
| Second proposal for one section is superseded, not stuck | `SelfEvolutionTests.test_second_proposal_for_same_section_is_superseded_not_stuck` |
| Edits in any folder and deletions are seen, including same-size in-place edits, with no size at which verification is quietly skipped | `IndexIntegrityTests`, `DispatchRobustnessTests.test_same_size_edit_with_preserved_mtime_is_still_seen`, `RoundElevenRegressionTests.test_hash_budget_no_longer_silently_skips_verification` |
| Nothing the product writes can escape the vault through a junction | `GateBoundaryTests.test_reject_cannot_be_used_to_write_outside_the_vault`, `test_a_proposal_cannot_write_through_a_junctioned_inbox` |
| A planted link at the write temp name cannot rewrite `Self.md` | `GateBoundaryTests.test_planting_a_hardlink_at_the_temp_name_cannot_rewrite_self_md` |
| A second signing key does not orphan pending proposals | `GateBoundaryTests.test_a_second_signing_key_does_not_orphan_pending_proposals` |
| Text that never renders cannot hide a wipe from consent or the screen | `GateBoundaryTests.test_a_multi_line_comment_cannot_hide_a_wipe`, `test_raw_html_cannot_hide_a_wipe`, `test_a_mismatched_fence_cannot_hide_a_wipe`, `test_the_llm_renderer_agrees_with_the_destructive_ratio` |
| A deleted note is never served, with no grace window | `DispatchRobustnessTests.test_search_does_not_serve_a_deleted_note`, `IndexIntegrityTests.test_locked_index_does_not_serve_a_deleted_note`, `test_every_search_bucket_drops_a_deleted_note`, `test_capture_does_not_leave_a_deleted_note_in_the_manifest`, `test_every_read_path_drops_a_deleted_note`, `test_related_drops_a_deleted_neighbour` |
| A busy index is detected, answers quickly, and never surfaces `database is locked` | `IndexIntegrityTests.test_locked_index_returns_quickly_instead_of_stalling`, `test_index_state_detects_a_real_writer_and_search_degrades` |
| Search re-checks the vault every time, with no freshness throttle | `IndexIntegrityTests`, `DispatchRobustnessTests` |
| A note edited seconds ago is never quoted from a locked index, including its tags, title, and project | `IndexIntegrityTests.test_an_edited_note_is_not_quoted_from_a_locked_index`, `RoundElevenRegressionTests.test_locked_index_does_not_serve_removed_metadata` |
| A frozen index does not turn a stem into a miss, filter on stale project names, or serve a deleted link | `RoundTwelveRegressionTests.test_locked_index_keeps_stemmed_hits`, `test_decisions_filter_on_the_file_not_the_frozen_index`, `test_related_drops_a_removed_link_while_locked` |
| Refreshing a row never loses a hit the index found by prefix or substring | `spec: reads.a_prefix_still_finds_the_note` |
| An answer from a frozen index is not presented as a complete one | `RoundTwelveRegressionTests.test_a_frozen_index_says_so` |
| The freshness manifest cannot be rewritten to hide an edit | `RoundTwelveRegressionTests.test_an_unsigned_manifest_is_not_trusted` |
| Rewriting the index cannot make search quote a sentence no note contains | `spec: truth.forged_index_text_is_never_quoted` |
| Rewriting any indexed column cannot make search describe a note as something it is not, in any bucket | `spec: truth.a_forged_metadata_column_is_not_served` |
| Rewriting or emptying index rows cannot make a note unsearchable, and a tampered index is repaired, not trusted | `spec: truth.a_forged_index_row_cannot_hide_a_note`, `truth.deleted_index_rows_are_repaired` |
| An ordinary capture repairs a tampered index instead of certifying it, and restores a deleted row | `spec: truth.a_capture_cannot_bless_a_forged_index`, `truth.a_deleted_index_row_is_repaired_by_a_capture` |
| The index is a cache: every row returned re-derives every displayed field from the note, and the manifest vouches for the whole index file: every definition and every row in it | `spec: truth.a_forged_metadata_column_is_not_served`, `reads.removed_metadata_is_not_served`, `test_nothing_that_was_put_into_the_file_outlives_a_new_index` |
| A closed decision stays closed, and is never asked about again, even when the index lags | `spec: truth.forged_status_cannot_reopen_a_closed_decision`, `truth.the_closed_decision_is_not_asked_about` |
| A held index does not turn a stemmed query into a miss | `spec: reads.stemmed_query_survives_a_locked_index` |
| A template is not a decision | `spec: truth.a_decision_template_is_not_a_decision` |
| Editing the vault marker cannot orphan a pending Self proposal | `spec: identity.rewriting_the_vault_marker_cannot_orphan_proposals` |
| A file where the state folder belongs is reported as an error | `spec: ops.the_state_folder_must_be_a_folder` |
| A vault whose index path cannot be opened is reported as broken, not healthy | `spec: ops.a_directory_where_the_index_belongs_is_an_error` |
| An index that opens but cannot answer a search is reported, repaired, and never reads as "no matches" | `spec: ops.a_directory_where_the_index_belongs_is_an_error` |
| An index that holds none of the notes is not called healthy | `spec: ops.an_incomplete_index_is_not_called_healthy` |
| One note with a YAML list property cannot stop the index being built | `spec: truth.a_yaml_list_property_does_not_break_the_index` |
| A title that lives in the H1 or the filename is found, and shown | `spec: reads.a_title_in_the_filename_or_h1_is_found_and_shown` |
| A new line takes the file's own line ending | `spec: reads.approving_one_line_keeps_the_files_line_ending` |
| A capture that has to rebuild the vault says so, and restores the digest | `spec: autopilot.an_absent_digest_says_it_rebuilt` |
| The index digest tells NULL from the word `None` | `spec: reads.the_digest_tells_null_from_the_word_none` |
| A query with no searchable words cannot keep a row whose field stopped matching it | `spec: reads.an_undecidable_query_does_not_resurrect_a_row` |
| A lock the index cannot take is reported, not silently swallowed | `IndexIntegrityTests.test_a_lock_path_that_is_a_directory_is_reported_not_swallowed` |
| The proposal ledger lives outside the vault and is HMAC-signed | `GateLeverageTests.test_forged_ledger_row_is_ignored` |
| A capture is searchable immediately | `CaptureSearchTests` |
| Long notes stay searchable past any internal cap | `DispatchRobustnessTests.test_long_note_is_searchable_past_the_old_1mb_cap` |
| A note in the vault root, or named like a conflict copy, is still searchable | `VaultIntegrityTests.test_a_users_root_changelog_is_searchable`, `test_a_note_named_like_a_conflict_copy_is_searchable`, `IndexIntegrityTests.test_a_users_root_readme_is_searchable`, `test_the_toolkit_checkout_keeps_its_plumbing_out_of_the_index` |
| Unmerged `*.new.md` conflict copies are not indexed as notes | `VaultIntegrityTests.test_a_real_conflict_copy_is_still_skipped` |
| `search` and `validate` always describe the same note set | `IndexIntegrityTests.test_search_and_validate_walk_the_same_file_set` |
| Editing one field does not rewrite every line of a user's note, including its line endings | `IndexIntegrityTests.test_a_capture_and_an_id_assignment_keep_the_files_line_endings`, `spec: reads.approving_one_line_keeps_every_other_line_ending`, `reads.one_stray_crlf_does_not_rewrite_the_file` |
| `ids` and `validate` cannot be pointed outside the vault | `VaultIntegrityTests.test_ids_does_not_follow_a_junction_out_of_the_vault`, `test_validate_uses_the_same_file_set_as_the_index` |
| The section reader and the section writer agree on what a section is | `VaultIntegrityTests.test_self_model_and_gate_agree_on_which_sections_exist`, `test_a_decoy_heading_does_not_satisfy_a_section` |
| A missing required tool argument is an error, not a guess | `DispatchRobustnessTests.test_missing_required_argument_is_an_error_not_a_guess`, `test_every_required_field_in_the_schema_is_enforced` |
| Corrupt index is quarantined, locked index is not | `IndexIntegrityTests.test_corrupt_index_is_quarantined_and_rebuilt` |
| A pre-warm hook cannot fake a first session | `FirstSessionTests.test_prewarm_does_not_count_as_a_session` |
| Drift is proposed on evidence, not on the second chat | `FirstSessionTests.test_two_chats_in_one_afternoon_do_not_propose_drift` |
| A hostile note title cannot masquerade as instructions in agent context | `AutopilotTests.test_soft_prompt_neutralises_hostile_note_titles` |
| The vault cannot get code executed through a planted binary, a hook interpreter, a hook folder, or a planted `git` | `GateBoundaryTests.test_planted_binary_in_vault_is_not_selected`, `test_hook_does_not_resolve_the_working_directory`, `test_init_pins_the_hook_interpreter`, `test_the_hook_is_launched_with_p_so_its_own_folder_is_not_on_sys_path`, `test_a_planted_file_in_the_hooks_folder_never_executes`, `test_replacing_a_vault_hook_script_does_not_change_what_runs`, `test_init_reports_an_unexpected_file_in_the_hooks_folder`, `test_doctor_flags_an_unexpected_file_in_the_hooks_folder`, `test_planted_git_in_the_vault_is_not_executed`, `test_resolve_executable_refuses_a_binary_inside_the_working_directory` |
| No hook runs executable code that lives inside the vault | `GateBoundaryTests.test_replacing_a_vault_hook_script_does_not_change_what_runs` |
| The end-of-chat hook actually runs and marks an unfinished session | `GateBoundaryTests.test_the_end_hook_runs_and_marks_an_orphaned_session` |
| No ordinary write can reach `People/Self.md` through a hardlink or a predictable temp name | `GateBoundaryTests.test_state_writers_cannot_reach_self_md_through_a_hardlink`, `test_the_end_hook_cannot_write_through_a_hardlinked_state_file`, `test_a_hardlinked_self_md_is_refused_as_an_identity_target` |
| A `.knowledgeos` junction cannot move vault state outside the vault | `IndexIntegrityTests.test_a_junctioned_state_folder_is_refused` |
| An append stores exactly the text the approval screen showed, and says when it changes nothing | `SelfEvolutionTests.test_append_stores_the_trailing_spaces_it_shows`, `test_append_screen_shows_the_merge_not_the_patch`, `test_repeated_appends_do_not_duplicate_rows` |
| `> ## X` and `- ## X` cannot inject a section | `IndexIntegrityTests.test_blockquote_and_list_headings_cannot_inject_sections` |
| A broken `Self.md` is reported, not a crash | `GateBoundaryTests.test_self_md_replaced_by_a_directory_reports_instead_of_crashing`, `RoundElevenRegressionTests.test_doctor_fails_on_a_missing_identity_section` |
| A stray folder is not silently treated as a vault | `GateBoundaryTests.test_a_stray_directory_is_not_treated_as_a_vault` |
| Re-running `init` on a vault is a refresh; a foreign folder still needs `--force` | `InitSmokeTests.test_reinit_existing_vault_is_a_refresh_not_an_error`, `test_init_still_refuses_a_non_empty_foreign_directory` |
| A pip install and the binary both produce a working vault | `DocsContractTests.test_wheel_build_stages_the_starter_kit`, `test_pyinstaller_bundles_what_init_needs` |
| The end of a chat reports one prompt, not a Python tuple | `RoundElevenRegressionTests.test_session_end_reports_a_soft_prompt_as_a_string` |
| Docs match the code | `tests/test_docs.py` |
| The suite never writes into the repo | `IsolationTests` |
| A value that was replaced is never given as today's, on any route, also to a question in its own words | `test_a_question_in_old_words_gets_the_new_value_and_the_past`, `test_the_hook_says_until_when`, `tests/test_todays_value.py` |
| What was replaced or forgotten stays so when its note is moved, renamed, copied or gets a tag, and every note that a search finds can be forgotten and corrected, whatever its name is | `tests/test_moved_and_odd_notes.py` |
| Forgetting a note takes each copy with the same text and no other note. Every other note stays word for word, also one that is written later (one exception, with the name of a deleted file, stands in the reference), and the answer names the copies and the notes that say a sentence of it | `tests/test_forgetting.py`: 40 notes of an invented year in five languages and 72 of random vaults are forgotten one after the other, and each time every other one is read before and after |
| A forgotten sentence is not saved again by an assistant while no note says it, and the refusal says which sentence it is | `SavedAgain`, `test_a_sentence_of_a_forgotten_note_is_not_saved_again_wherever_it_stood` |
| Each way in which the reference says that a forgotten sentence is known again, or is not, has examples | `WhatTheReferenceSays` |
| Each mark in the table of twelve languages keeps a note back | `TheWrittenTable` |
| Every tool that lists or quotes a note, and the hook, marks words of a page, a mail, a document or an import as not the person's, also when they are an old value. `memory_get_note` gives the `source` of the note | `tests/test_todays_value.py` |
| A question that an assistant added to a note helps to find it and is shown nowhere | `tests/test_todays_value.py` |
| An import reads the vault a few times, and not once for each fact | `test_an_import_reads_the_vault_a_few_times_and_not_once_for_each_fact` |
| A fact is found again in the script it was written in: by search, before a prompt and at the start of a chat | `tests/test_every_script.py` (13 languages) |
| Notes are saved and looked for in the language the person used | `test_a_fact_is_saved_in_the_language_it_was_told_in` |
| An index that was updated equals an index that was built new | `tests/test_index_update.py` |
| Nine of ten passwords in a sentence with a word for one are refused or hidden, for each of ten kinds of passwords and in 15 languages. Talk about passwords is saved, and one word in few of these texts is hidden | `tests/test_credentials.py` |
| Each place in which the reference says that a password is looked for has examples that are kept back, and each thing that it names as not recognised has one that is given | `PlacesInTheReference` |
| Below a heading or a line that announces passwords each value is hidden, in 13 forms of the heading and 15 forms of the rows, all with a bullet, a number, a colon or a heading of their own, also after an import took the list apart | `AListOfPasswords`, `test_a_password_of_a_list_is_not_given_after_the_list_was_taken_apart` |
| A hidden value is given on no route and stands in no file but the note (and the signed copy of the profile, when it is the profile that holds it). The words around it are found, and the file keeps every byte. The name of a file is always said, and `doctor` names a file whose name looks like it says a password | `tests/test_hidden_value.py` |
| A save that says ok can be read back and is found, and no guess about a password withholds a note | `WhatIsSavedIsThere`, `NamesOfThings` |
| What left the memory leaves no byte in the index: edited, deleted, marked, forgotten, or hidden since | `test_no_byte_of_what_left_the_memory_stays_in_the_file`, `test_the_index_keeps_no_byte_of_it` |
| Every Markdown file of a vault is in memory, or `twinaatma doctor` names it | `test_every_markdown_file_is_in_memory_or_named` |
| A summary of a chat is never given as today's value | `test_a_chat_summary_is_never_given_as_today_s_value` |
| One note that cannot be read, or one line that is excluded, takes nothing else out of an answer | `tests/test_left_out.py` |
| A profile that was changed outside an approval is reported wherever it is given, and the person is asked | `test_every_place_that_gives_the_profile_says_so`, `test_the_question_is_asked_once` |
| A stop at any moment of an approval loses no yes | `test_the_yes_can_be_given_again_after_every_stop` |
| A text in an unusual argument is saved or refused by name, never dropped | `tests/test_odd_arguments.py` |
| Setup can run again on any day, and on a disk without links | `tests/test_setup_again.py` |
| One line undoes the setup and leaves every other setting as it was | `test_one_line_undoes_the_setup_and_keeps_everything_else` |

Run everything with `python -B -m unittest discover -s tests`.

## The scorecard

`python tests/score.py` turns the guarantees into one number that comes out the same on
every run.

```text
  Identity safety          ########## 100.0  (x30, 6 ok, 1 skip)
  Approval fidelity        ########## 100.0  (x25, 8 ok)
  Vault integrity          ########## 100.0  (x15, 5 ok)
  Truthfulness of reads    ########## 100.0  (x15, 34 ok)
  Autopilot reliability    ########## 100.0  (x10, 9 ok)
  Install/ops honesty      ########## 100.0  (x5, 8 ok)
  SCORE 100.0/100 across 71 scenarios
```

Each scenario is a claim and an observation (`tests/spec/scenarios.py`). The weights stand
in `tests/spec/__init__.py`; the boundary around `Self.md` weighs the most. `--json` prints
the scorecard for CI, `--baseline` compares it with `tests/spec/baseline.json`, and
`--save-baseline` records a new reference.

Read the number for what it is: it measures the scenarios, not the product. It cannot see a
kind of fault that nobody has thought of. It has said 100 while a real fault was there.

## The mutation check

`python tests/mutation_check.py` puts fifty-one known faults back into a copy of the code,
one at a time, and requires the named scenario to fail. A scenario that stays green under
its own fault is made stronger or deleted. A fault that no longer finds its place, a syntax
error or a crash counts as a failure of the check, not as a fault that was caught.
`--only <part of a name>` runs some of them.

## The simulator and the seeded faults

`python tests/life/life.py` lives random days of a person: saving, forgetting, imports, edits by
hand, drafts, crashes, backups, a move to another computer. It keeps its own record of what the
person said, hid and approved, and checks nine promises against it after each step.

`python tests/seeded_faults.py` puts the repaired faults of December 2026 back, one at a time, and
requires a check to fail. With `--life` the simulator must find them. That is how we know what it
can see. It cannot see a kind of fault for which it has no step, so each fault that is found in
another way first becomes a step.

## The package

`python tests/package_smoke.py --wheel <wheel> --source .` (or `--binary <executable>`)
installs one artifact in a neutral place, compares it with the source and drives it.
