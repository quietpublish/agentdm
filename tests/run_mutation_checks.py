"""Plant bounded regressions in disposable copies; each must redden its contract.

Never edits the candidate or installed server. Requires a green baseline first.
The cases are an explicit contract sample, not a coverage percentage.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from acceptance_support import isolated_environment

ROOT = Path(__file__).resolve().parents[1]
MUTATIONS = [
    ("unattended-startup-writes", "agentdm/server.py", "if self.disabled:", "if False:",
     "test_unattended.UnattendedAcceptance.test_ua01_disabled_startup_creates_no_state"),
    ("disabled-tools-exposed", "agentdm/server.py", "[] if self.disabled else TOOLS", "TOOLS",
     "test_unattended.UnattendedAcceptance.test_ua04_disabled_startup_does_not_require_a_git_project"),
    ("scalar-json", "agentdm/protocol.py", "if not isinstance(raw, dict):", "if False:",
     "ProtocolAcceptance.test_ac01_non_object_json_cannot_end_the_server"),
    ("notification-authority", "agentdm/protocol.py", 'if rid is None and method != "notifications/cancelled":', "if False:",
     "ProtocolAcceptance.test_ac04_notification_shaped_tool_call_never_mutates"),
    ("blank-eof", "agentdm/server.py", "if line is _EOF:", 'if line is _EOF or line == "":',
     "ProtocolAcceptance.test_ac03_empty_lines_are_not_transport_eof"),
    ("zero-default", "agentdm/server.py", 'a.get("timeout_s", 30.0)', 'a.get("timeout_s") or 30.0',
     "ProtocolAcceptance.test_ac06_explicit_zero_wait_is_a_nonblocking_check"),
    ("renewed-deadline", "agentdm/server.py", "remaining = deadline - time.monotonic()", "remaining = timeout",
     "ProtocolAcceptance.test_ac07_deadline_preserves_fragmented_request"),
    ("ignored-cancel", "agentdm/server.py", "and target == self._waiting_rid):", "and False):",
     "ProtocolAcceptance.test_ac08_cancel_has_no_late_reply_and_does_not_kill_server"),
    ("session-hook-leak", "hooks/agentdm-session-hook.py", "if any(os.environ.get(k) for k in UNATTENDED_MARKERS):", "if False:",
     "HookAcceptance.test_ac09_headless_hooks_leave_no_output_or_new_store"),
    ("prompt-hook-leak", "hooks/agentdm-prompt-hook.py", "if any(os.environ.get(k) for k in UNATTENDED_MARKERS):", "if False:",
     "HookAcceptance.test_ac10_nudge_counts_without_offering_and_disables_on_existing_store"),
    ("sender-substring", "agentdm/awareness.py", 'sender != from_alias + "@agentdm"', 'from_alias not in sender',
     "ProtocolAcceptance.test_ac12_sender_filter_matches_alias_not_substring_or_family"),
    ("wait-owner-replaced", "agentdm/server.py", 'if self._waiting_rid is not None:', 'if False:',
     "ProtocolAcceptance.test_ac13_register_cannot_replace_identity_during_wait"),
    ("nonfinite-timeout", "agentdm/server.py", 'or timeout < 0 or not math.isfinite(timeout)', 'or timeout < 0',
     "test_hardening.Hardening.test_wire_numbers"),
    ("decoder-recursion", "agentdm/protocol.py", 'ValueError, RecursionError', 'ValueError',
     "ProtocolAcceptance.test_ac15_deeply_nested_json_cannot_end_the_server"),
    ("closed-descriptor-reused", "agentdm/presence.py", 'fd, self.fd = self.fd, None', 'fd = self.fd',
     "test_presence_lifetime.PresenceLifetimeAcceptance.test_pl02_fork_callback_leaves_reused_descriptor_open"),
    ("cli-usage-side-effects", "agentdm/cli.py", 'if invalid:', 'if False:',
     "test_cli_contract.CliAcceptance.test_cl01_invalid_arguments_refuse_before_creating_store"),
    ("broken-reader-link", "README.md", '](docs/USAGE.md)', '](docs/not-a-guide.md)',
     "test_documentation.DocumentationAcceptance.test_doc02_local_markdown_links_resolve"),
    ("wrong-hook-event", "docs/HOOKS.md", '"UserPromptSubmit": [{', '"BeforeAgent": [{',
     "test_documentation.DocumentationAcceptance.test_doc03_hook_examples_are_parseable_and_run_inert_when_disabled"),
    ("second-outcome-overwrites", "agentdm/store.py", "_write_json(path, receipt, exclusive=True)", "_write_json(path, receipt)",
     "test_intents.IntentAcceptance.test_in01_decline_is_a_receipt_separate_from_ack_and_replies_to_the_sender"),
    ("outcome-on-informational-kind", "agentdm/store.py", 'if m["kind"] not in REQUEST_KINDS:', 'if False:',
     "test_intents.IntentAcceptance.test_in02_outcomes_need_an_offered_request_kind"),
    ("outcome-without-offer", "agentdm/store.py", 'if not offer:\n            raise AgentdmError("message was never offered to that alias")\n        if offer["offered_to"] != (inc or HUMAN):',
     'if offer and offer["offered_to"] != (inc or HUMAN):',
     "test_intents.IntentAcceptance.test_in02_outcomes_need_an_offered_request_kind"),
    ("envelope-unavailable-as-zero", "agentdm/awareness.py", 'return "unavailable"', 'return {"unread": 0, "pending_requests": 0}',
     "test_intents.AwarenessAcceptance.test_in07_unreadable_mailbox_reads_unavailable_never_zero"),
    ("claims-sentence-unearned", "agentdm/awareness.py", 'if env["pending_requests"] and holds_claim(store, inc):', 'if True:',
     "test_intents.AwarenessAcceptance.test_in06_every_response_carries_counts_and_the_claims_sentence_only_when_earned"),
    ("wait-diagnosis-dropped", "agentdm/server.py", '**self._diagnosis(from_alias, message_id)}', '**{}}',
     "test_intents.AwarenessAcceptance.test_in08_wait_timeout_diagnoses_the_peer_and_the_request"),
    ("reply-without-receipt", "agentdm/store.py", 'outcome_for=(message_id, outcome))', 'outcome_for=None)',
     "test_intents.AwarenessAcceptance.test_in09_outcome_replies_name_the_receipt_they_carry"),
    ("hook-sentence-unearned", "hooks/agentdm-prompt-hook.py", 'if r.get("pending_requests") and r.get("holds_claim"):', 'if r.get("pending_requests"):',
     "test_acceptance.HookWordingAcceptance.test_ac16_prompt_hook_adds_the_claims_sentence_only_for_a_holder_with_a_pending_request"),
    ("contested-ignores-outcome", "agentdm/store.py", 'any(r["outcome"] is None for r in c["requests"])', 'bool(c["requests"])',
     "test_intents.ContestedClaimAcceptance.test_in10_a_request_about_a_claim_marks_it_contested_until_answered"),
    ("unknown-claim-accepted", "agentdm/store.py", 'if not _read_json(self._p("claims", f"{about_claim}.json")):', 'if False:',
     "test_intents.ContestedClaimAcceptance.test_in10_a_request_about_a_claim_marks_it_contested_until_answered"),
    ("glance-creates-store", "agentdm/cli.py", 'store = find_store(os.environ.get("AGENTDM_PROJECT_DIR") or os.getcwd())', 'store = resolve_store(os.environ.get("AGENTDM_PROJECT_DIR") or os.getcwd())',
     "test_cli_contract.GlanceAcceptance.test_cl05_glance_prints_counts_only_and_creates_nothing"),
    ("push-without-ids", "agentdm/notify.py", 'if event.get("message_id"):', 'if False:',
     "test_notify.NotifyIdsAcceptance.test_nt07_pushes_carry_ids_never_paths"),
    ("log-unordered", "agentdm/store.py", 'rows.sort(key=lambda r: (r["at"], r["type"], r["id"]))', 'rows.reverse()',
     "test_cli_contract.LogAcceptance.test_cl04_log_is_one_timeline_and_offers_nothing"),
    ("notify-cap-ignored", "agentdm/notify.py", 'if len(recent) >= cap:', 'if False:',
     "test_notify.NotifyCapAcceptance.test_nt06_pushes_are_capped_per_sender_per_hour"),
    ("notify-off-keeps-setting", "agentdm/notify.py", 'os.remove(path)\n        except FileNotFoundError:', 'pass\n        except FileNotFoundError:',
     "test_notify.NotifyAcceptance.test_nt05_human_cli_owns_the_setting"),
    ("notify-leaks-subject", "agentdm/notify.py", 'if config.get("subject") and event.get("subject"):', 'if event.get("subject"):',
     "test_notify.NotifyAcceptance.test_nt02_ntfy_push_carries_metadata_only_and_never_delays_the_send"),
    ("notify-peer-notes", "agentdm/notify.py", 'return event["to"] == HUMAN or event["kind"] in REQUEST_KINDS', 'return True',
     "test_notify.NotifyAcceptance.test_nt02_ntfy_push_carries_metadata_only_and_never_delays_the_send"),
    ("notify-blocks-send", "agentdm/notify.py", 'if sync:\n        run()', 'if True:\n        run()',
     "test_notify.NotifyAcceptance.test_nt04_unreachable_or_stalled_endpoint_cannot_fail_or_stall_the_send"),
    ("gc-removes-live-owner", "agentdm/store.py", "if inc and inc not in active and not self.presence_alive(inc):",
     "if inc:", "test_hardening.Hardening.test_gc_after_rename"),
    ("gc-removes-offline-binding", "agentdm/store.py", "inc not in active and not self.presence_alive(inc)",
     "not self.presence_alive(inc)", "test_hardening.Hardening.test_gc_after_rename"),
    ("path-as-claim-id", "agentdm/store.py", "_validate_claim_id(claim_id)", "pass",
     "test_hardening.Hardening.test_paths_and_retired"),
    ("send-to-retired", "agentdm/store.py", 'if rec and not rec.get("retired") else None', 'if rec else None',
     "test_hardening.Hardening.test_paths_and_retired"),
    ("retire-new-owner", "agentdm/store.py", "old = self.check_incarnation(old_inc)", "old = self.incarnation(old_inc)",
     "test_hardening.Hardening.test_supersession"),
    ("show-bot-token", "agentdm/cli.py", "notify.redacted(config)", "config",
     "test_hardening.Hardening.test_notify_redaction"),
    ("log-secret-url", "agentdm/notify.py", "results.append((label, resp.status))", "results.append((req.full_url, resp.status))",
     "test_hardening.Hardening.test_notify_redaction"),
    ("public-temp", "agentdm/store.py", 'with os.fdopen(fd, "w") as f:', 'os.fchmod(fd, 0o644)\n        with os.fdopen(fd, "w") as f:',
     "test_hardening.Hardening.test_private_state"),
    ("unsafe-endpoint", "agentdm/notify.py", 'validate_url(ntfy.get("url"))', 'if not ntfy["url"].startswith("file:"): validate_url(ntfy.get("url"))',
     "test_hardening.Hardening.test_bad_notify"),
    ("notify-fails-send", "agentdm/notify.py", '_log(f"notification failed: {type(exc).__name__}")\n        return False',
     'raise', "test_hardening.Hardening.test_bad_notify"),
    ("duplicate-mail", "agentdm/store.py", 'if m["message_id"] not in seen:', "if True:",
     "test_hardening.Hardening.test_mail_move"),
    ("competing-fetch", "agentdm/store.py", "if not os.path.isfile(dest):", "if True:",
     "test_hardening.Hardening.test_concurrent_fetch"),
    ("coerced-claim-paths", "agentdm/store.py", "not isinstance(paths, list) or not paths", "not paths",
     "test_hardening.Hardening.test_claim_arguments"),
    ("immortal-ttl", "agentdm/store.py", "not 0 < ttl_s <= sys.float_info.max", "not 0 <= ttl_s <= sys.float_info.max",
     "test_hardening.Hardening.test_claim_arguments"),
    ("forget-reply-leak", "agentdm/store.py", "self._alias_current(sender) == sender_inc", "self._alias_current(sender)",
     "test_hardening.Hardening.test_forgotten_sender"),
    ("stranded-claims", "agentdm/store.py", 'alias = self.incarnation(holder)["alias"]', 'alias = c["alias"]',
     "test_hardening.Hardening.test_rename_receipts"),
    ("wait-old-alias", "agentdm/server.py", '                        self.reg["alias"] = s.check_incarnation(self.inc)["alias"]',
     "                        pass", "test_hardening.Hardening.test_wait_rename"),
    ("unchecked-mailbox-collision", "agentdm/store.py", "if os.path.exists(new_mail):", "if False:",
     "test_hardening.Hardening.test_mail_collision"),
    ("clear-sibling", "agentdm/store.py", "len(live) == 1 and session_id", "len(live) >= 1 and session_id",
     "test_hardening.Hardening.test_host_siblings"),
    ("ignore-resume-link", "agentdm/store.py", "if not src.startswith(self._LINKS):", 'if not src.startswith("cleared-by:"):',
     "test_resume_follow.ResumeFollow.test_sc1_resume_link_moves_binding_presence_and_prompt_lookup_to_b"),
    ("lose-pending-hook", "hooks/agentdm-prompt-hook.py", 'elif r["unread"] or r.get("pending_requests"):', 'elif r["unread"]:',
     "test_hardening.Hardening.test_pending_hook"),
    ("mail-metadata-as-mailbox", "agentdm/store.py", "if e.is_dir(follow_symlinks=False)", "",
     "test_hardening.Hardening.test_followup_mail_directory_entries"),
    ("follow-mail-symlinks", "agentdm/store.py", "e.is_dir(follow_symlinks=False)", "e.is_dir()",
     "test_hardening.Hardening.test_followup_mail_directory_entries"),
    ("forward-to-reclaimed-alias", "agentdm/store.py", "self._alias_current(sender) == sender_inc",
     'self._alias_current(sender) in (sender_inc, self.incarnation(sender_inc)["superseded_by"])',
     "test_hardening.Hardening.test_followup_reconnected_sender"),
    ("argument-types-unchecked", "agentdm/protocol.py", "if not any(isinstance(value, JSON_TYPES[t])", "if False and not any(isinstance(value, JSON_TYPES[t])",
     "test_interop.Interop.test_io08_arguments_are_checked_against_the_published_schema"),
    ("allow-family-punctuation-prefix", "agentdm/store.py", "[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", "[a-zA-Z0-9._-]+",
     "test_hardening.Hardening.test_followup_family_names"),
    ("late-wait-id-validation", "agentdm/server.py", "_mid_key(mid)", "pass",
     "test_hardening.Hardening.test_followup_wait_id"),
    ("runtime-option-as-script", "agentdm/host.py", "if arg in RUNTIME_VALUE_OPTIONS:", "if False:",
     "test_hardening.Hardening.test_followup_host_options"),
    ("skip-claim-guard", "agentdm/store.py", "if if_clear:", "if False:",
     "test_claim_check.ClaimCheck.test_two_contenders"),
    ("stale-means-free", "agentdm/store.py", 'if c["state"] == "released":', 'if c["state"] != "held":',
     "test_claim_check.ClaimCheck.test_stale_holder_and_reused_alias"),
    ("ignore-claimed-directory", "agentdm/store.py", "return True  # the claimed path equals", "return None in tree  # only exact",
     "test_claim_check.ClaimCheck.test_negotiate_then_retry"),
    ("ignore-requested-directory", "agentdm/store.py", "if None in tree:", "if False:",
     "test_claim_check.ClaimCheck.test_human_check"),
    ("wrong-contact-after-reclaim", "agentdm/store.py", 'if current and not mine and c["state"]', 'if not mine and c["state"]',
     "test_claim_check.ClaimCheck.test_live_reclaim"),
    ("claim-check-creates-store", "agentdm/cli.py", "store = find_store(", "store = resolve_store(",
     "test_claim_check.ClaimCheck.test_human_check"),
    ("unread-reply-ends-release-wait", "agentdm/server.py", 'claim_id=a.get("claim_id")', 'claim_id=None',
     "test_wait_release.WaitRelease.test_negotiation"),
    ("stale-is-released", "agentdm/server.py", 'if claim["state"] == "released":', 'if claim["state"] != "held":',
     "test_wait_release.WaitRelease.test_stale_then_human_release"),
    ("mixed-wait-selectors", "agentdm/server.py", 'if "from_alias" in a or "message_id" in a:', "if False:",
     "test_wait_release.WaitRelease.test_invalid_args_and_discovery"),
    ("ignore-release-receipt", "agentdm/store.py", "if receipt is not None:", "if False:",
     "test_wait_release.WaitRelease.test_already_released_and_reclaimed"),
    ("any-releaser", "agentdm/store.py", ' or receipt.get("by") not in (holder, HUMAN)', '',
     "test_wait_release.WaitRelease.test_unavailable"),
    ("all-paths-in-summary", "agentdm/handoff.py", '"--", *paths', '"--", "."',
     "test_handoff.GitHandoff.test_negotiated_edit"),
    ("summary-from-another-worktree", "agentdm/handoff.py", 'start.get("checkout") != checkout', 'False',
     "test_handoff.GitHandoff.test_wrong_worktree"),
    ("git-filter-on-observation", "agentdm/handoff.py", 'keys = git("config", "--null", "--name-only", "--list").split("\\0")',
     'keys = []', "test_handoff.GitHandoff.test_configured_filter"),
    ("uncapped-git-summary", "agentdm/handoff.py", "MAX_ROWS = 50", "MAX_ROWS = 100",
     "test_handoff.GitHandoff.test_bounded"),
    ("miss-wait-cycle", "agentdm/store.py", "if node == inc:", "if False:",
     "test_coordination.Coordination.test_cycle"),
    ("lost-wait-cleanup", "agentdm/store.py", 'rec.pop("release_wait", None)', "pass",
     "test_coordination.Coordination.test_watch"),
    ("terminal-path-control", "agentdm/monitor.py", "json.dumps(path)", "path",
     "test_coordination.Coordination.test_safe_terminal"),
    ("doctor-false-zero", "agentdm/monitor.py", 'unread = pending = "?"', 'unread = pending = 0',
     "test_coordination.Coordination.test_doctor_mail_failure"),
    ("resume-by-alias-alone", "agentdm/awareness.py", 'if (store.binding(prior) or {}).get("session_id") != session:',
     'if False:', "test_coordination.Coordination.test_brief"),
    ("resume-inherits-ownership", "agentdm/awareness.py", '"mine": c["holder"] == inc', '"mine": True',
     "test_coordination.Coordination.test_brief"),
    ("ignore-codex-thread", "agentdm/server.py", 'tid = codex_thread(params.get("_meta"))', 'tid = None',
     "test_codex_binding.CodexBinding.test_first_call"),
    ("uncorroborated-thread", "agentdm/server.py", 'turn.get("thread_id") == tid', 'True',
     "test_codex_binding.CodexBinding.test_untrusted_input"),
    ("pin-first-thread", "agentdm/server.py", 'len(self._codex_threads) < 2', 'len(self._codex_threads) < 1',
     "test_codex_binding.CodexBinding.test_ambiguous"),
    ("codex-ignores-end", "agentdm/store.py", 'if env.get("ambiguous"):', 'if True:',
     "test_codex_binding.CodexBinding.test_hook_evidence"),
    ('modern-version-unchecked', 'agentdm/protocol.py', 'if meta[META + "protocolVersion"] != MODERN_VERSION:', 'if False:',
     'test_interop.Interop.test_io02_modern_version_errors'),
    ('version-not-negotiated', 'agentdm/server.py', 'asked if asked in LEGACY_VERSIONS else LEGACY_VERSIONS[0]', 'LEGACY_VERSIONS[0]',
     'test_interop.Interop.test_io03_legacy_negotiation_echoes_a_supported_version'),
    ('convention-not-shipped', 'agentdm/server.py', 'brief = {} if self.disabled else {"instructions": INSTRUCTIONS}', 'brief = {}',
     'test_interop.Interop.test_io04_both_eras_carry_the_convention_unless_disabled'),
    ('convention-while-disabled', 'agentdm/server.py', 'brief = {} if self.disabled else {"instructions": INSTRUCTIONS}', 'brief = {"instructions": INSTRUCTIONS}',
     'test_interop.Interop.test_io04_both_eras_carry_the_convention_unless_disabled'),
    ('client-name-ignored', 'agentdm/server.py', 'family = client_family(info)', 'family = None',
     'test_interop.Interop.test_io05_an_untested_host_is_named_by_its_own_client_info'),
    ('rename-strands-mail', 'agentdm/server.py', 'or not self.store.unaddressed(self.inc):', 'or False:',
     'test_interop.Interop.test_io06_client_info_never_renames_a_chosen_or_addressed_identity'),
    ('typo-drops-claim-guard', 'agentdm/protocol.py', 'if name not in known:\n            return f"unknown argument {name!r} (arguments: {names})"', 'if name not in known:\n            continue',
     'test_interop.Interop.test_io08_arguments_are_checked_against_the_published_schema'),
    ('outside-path-claimed', 'agentdm/store.py', '        _path_parts(path)\n        return path', '        return path',
     'test_interop.Interop.test_io09_one_clients_path_cannot_disable_everyone_elses_check'),
    ('silent-overlap', 'agentdm/server.py', 'if not guard:', 'if False:',
     'test_interop.Interop.test_io10_an_unchecked_claim_reports_what_it_overlaps'),
    ('orphaned-request', 'agentdm/store.py', '["acked_by"] == actor', '["acked_by"] != ""',
     'test_interop.Interop.test_io12_a_successor_can_answer_what_its_predecessor_only_acknowledged'),
    ('missing-reads-queued', 'agentdm/store.py', 'return {"state": "unknown"}', 'return receipt',
     'test_interop.Interop.test_io13_a_missing_message_is_unknown_not_queued'),
    ('index-hides-changed-mail', 'agentdm/store.py', 'if row is None or row["stamp"] != stamp:', 'if row is None:',
     'test_interop.Interop.test_io15_a_changed_or_damaged_message_is_not_served_from_the_index'),
    ('literal-wildcard-guards-nothing', 'agentdm/store.py', 'if "*" not in path or', 'if True or',
     'test_interop.Interop.test_io17_a_wildcard_claim_covers_its_directory_or_is_refused'),
    ("broken-promise-is-silent", "agentdm/server.py", 'extra["promised"] = s.promised(self.inc, a["paths"])', "pass",
     "test_claim_check.ClaimCheck.test_retaking_promised_paths_names_the_waiting_peer"),
    ("kept-promise-still-reported", "agentdm/store.py", 'o["holder"] == peer and o["since"]', 'False and o["since"]',
     "test_claim_check.ClaimCheck.test_a_promise_ends_when_kept_declined_or_abandoned"),
    ("refusal-read-as-promise", "agentdm/store.py", '.get("outcome") != "accepted"):', '.get("outcome") is None):',
     "test_claim_check.ClaimCheck.test_a_promise_ends_when_kept_declined_or_abandoned"),
    ("absent-peer-still-waiting", "agentdm/store.py", "or not self.presence_alive(peer):", "or False:",
     "test_claim_check.ClaimCheck.test_a_promise_ends_when_kept_declined_or_abandoned"),
    ("old-wildcard-guards-nothing", "agentdm/store.py", "self._claimed_scope(path))]", "self._project_path(path))]",
     "test_interop.Interop.test_io18_an_older_servers_wildcard_claim_still_blocks"),
    ("late-name-orphans-claims", "agentdm/server.py", "self.alias_pinned or self._acted or", "self.alias_pinned or",
     "test_interop.Interop.test_io19_a_late_client_name_keeps_the_claims_already_made"),
    ("answered-blocks-page", "agentdm/store.py", "rows.sort(key=lambda row: row[0])", "pass",
     "test_interop.Interop.test_io21_answering_a_request_lets_the_next_page_through"),
    ("index-hides-unreadable-mail", "agentdm/store.py", "if not os.access(path, os.R_OK):", "if False:",
     "test_failures.T12CountNudge.test_mailbox_read_failure_is_unavailable_not_silence"),
]


def run(root, selector):
    env = isolated_environment(None, root / "tests")
    selectors = [selector] if isinstance(selector, str) else selector
    return subprocess.run([sys.executable, "-m", "unittest", *selectors], cwd=root,
                          env=env, capture_output=True, text=True, timeout=300 if len(selectors) > 1 else 60)


def main():
    baseline = run(ROOT, sorted(path.stem for path in (ROOT / "tests").glob("test_*.py")))
    if baseline.returncode:
        print(baseline.stdout + baseline.stderr)
        print("REFUSED: mutation checks require green acceptance baseline")
        return 1
    print(json.dumps({"baseline": baseline.stderr.strip().splitlines()[-3:]}), flush=True)
    failures = []
    for name, rel, before, after, test in MUTATIONS:
        with tempfile.TemporaryDirectory(prefix="agentdm-mutation-") as temporary:
            copy = Path(temporary) / "candidate"
            shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))
            path = copy / rel
            source = path.read_text()
            if before not in source:
                raise RuntimeError("mutation target drifted: " + name)
            path.write_text(source.replace(before, after))
            result = run(copy, test if test.startswith("test_") else "test_acceptance." + test)
            # A syntax/import crash or harness timeout is not a killed behavior mutation.
            rejected = result.returncode == 1 and "FAIL:" in result.stderr and "ERROR:" not in result.stderr
            print(json.dumps({"mutation": name, "test": test, "rejected_by_assertion": rejected}), flush=True)
            if not rejected:
                failures.append(name)
                print(result.stdout + result.stderr)
    print(json.dumps({"mutations": len(MUTATIONS), "survived_or_invalid": failures}))
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
