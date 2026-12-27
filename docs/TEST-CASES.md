# Test cases by requirement

Each requirement from the specification, what is checked, and the automated test that checks it. `test_documents.py` fails if a test named here no longer exists. All tests run on Windows and Linux at every change.

## Functions

| ID | Requirement | What is checked | Tests |
|---|---|---|---|
| FR1 | Sign in, sign out, manage users | First admin password works once; add, disable and reset; bad input refused; the last admin cannot be removed | `test_first_start_makes_one_time_admin_password` `test_admin_adds_resets_and_disables_a_user` `test_user_form_refuses_bad_input` `test_last_admin_cannot_be_lost` |
| FR2 | Add and edit projects | Saving; missing, wrong, too long and impossible values refused with typing kept; two people editing at once | `test_add_and_edit` `test_invalid_values_are_refused_and_typing_is_kept` `test_every_date_field_refuses_nonsense` `test_unusual_but_valid_text_is_kept` `test_two_people_editing_different_fields_both_win` `test_two_people_editing_the_same_field_are_told` |
| FR3 | Keyword search | Only matches are listed, in every field, by date and with special characters | `test_search_looks_in_every_field` `test_search_finds_only_matches` `test_every_sort_and_odd_parameters_work` |
| FR4 | Who added and changed each project | User, time, old and new value | `test_history_names_who_added_and_changed` `test_saving_without_changes_leaves_no_history` |
| FR5 | Mark changes from the last 48 hours | Mark is shown | `test_recent_changes_are_marked` |
| FR6 | Calendar | Every kind of date on its own day; day-first reading | `test_calendar_puts_dates_on_the_right_day` `test_dates_are_day_first` |
| FR7 | Excel export keeps formatting | Values, fonts, colours, borders, widths, heights, number formats, partly bold headings, frozen heading and zoom equal the office template; nothing is added | `test_plain_export_is_the_office_template_and_nothing_else` `test_import_then_export_gives_the_same_sheet` `test_export_follows_the_filter_and_adds_details` `test_all_office_columns_are_recognised` |
| FR8 | Import a file or pasted cells | Good rows added, bad rows explained, duplicates skipped, nothing saved before confirming, damaged files refused | `test_bad_rows_are_reported_and_good_ones_added` `test_second_import_skips_what_is_already_there` `test_paste_with_and_without_headings` `test_damaged_or_wrong_files_are_refused` `test_unknown_columns_are_pointed_out` |
| FR9 | Activity log, with failed and blocked attempts | User, time, IP, browser, language, device ID | `test_activity_shows_who_from_where_and_with_what` `test_nothing_opens_without_signing_in` |
| FR10 | Highlight changes since each user's last visit | Each user has their own unread changes | `test_unseen_changes_are_highlighted_per_user` |
| FR11 | Archive, with logging | Admin only, hidden from others, history kept, can be restored | `test_archive_is_admin_only_and_keeps_history` |
| Added | Admins add optional fields | Add, rename, hide and show without losing data; search, calendar, export and import | `test_admin_adds_optional_fields` `test_field_rules` `test_added_fields_survive_a_restart` `test_added_fields_export_after_the_office_columns_and_import_back` |
| CERT | New projects wait for an AMBAK number | Listed until the number is entered; the number is unique; the status becomes Added; imported rows with a number count as uploaded | `test_new_project_waits_for_its_ambak_number` `test_imported_rows_with_a_number_are_already_at_cert` |
| CERT | Adding a project asks only what is known | No AMBAK or certificate fields; PO number and project code can be Not assigned, several times | `test_a_new_project_is_not_asked_for_what_cert_issues` `test_po_number_and_project_code_can_be_marked_not_assigned` |
| 1.0.2 | No date in the past | Refused in every date box, for every role, on new and existing projects; saved dates and imports stay; the office can relax it | `test_a_new_project_takes_no_past_date` `test_no_past_date_on_an_existing_project` `test_past_dates_after_a_project_exists` |
| 1.0.2 | Project name not assigned | The client stands in on every page; a name or the tick is still needed | `test_a_project_without_a_name_goes_by_its_client` |
| 1.0.2 | Several representatives | Name, role and email each; old sheets are read and saved unchanged | `test_several_representatives` `test_representatives_in_old_sheets` |
| 1.0.2 | Several auditors per version | Name, role, own dates and audit type; a change waits for CERT; kept in export and import | `test_auditors_with_roles_and_the_audit_type` `test_an_auditors_own_time_goes_to_cert` `test_several_people_survive_export_and_import` |
| 1.0.2 | Guide on the sign-in page | Open without signing in, holds no client data or version, names every role and only buttons that exist | `test_the_guide_is_open_to_all_and_up_to_date` |
| 1.0.2 | Review and correct before CERT | Old value, new value, who and when for each change; Correct opens that detail and returns to the review; both values stay in the history | `test_the_auditor_reviews_corrects_and_marks` |
| 1.0.3 | Notifications | Sorted by kind; users and sign-ins for admins only; reading or removing changes only the own list, never the log | `test_my_activity` `test_every_kind_of_event_reaches_an_admin` `test_users_and_sign_ins_are_for_admins` `test_removing_changes_only_the_own_list` `test_changes_by_others_are_counted_until_read` |
| 1.0.3 | A viewer only looks | No add, edit, import or export; one setting opens the export | `test_a_viewer_only_looks` |
| 1.0.3 | Only the changed version is marked | The new line stands out, with a Copy button; newest change first on the Overview | `test_only_the_changed_version_is_marked` `test_the_newest_change_is_first_on_the_overview` |
| 1.0.3 | On hold and revoked | Reason needed and kept in Remarks; waits for CERT if registered; no new version, number or closing while stopped; resumed; colours in list and sheet; read back from Excel | `test_a_project_on_hold_or_revoked` `test_resuming_gives_back_the_status_from_before` `test_a_project_stopped_before_it_was_registered` `test_stopped_projects_in_the_sheet` `test_import_understands_stopped_projects` |
| 1.0.3 | Password length is a setting | 8 by default, 8 to 64; admins only; applies to new passwords | `test_the_shortest_password_is_a_setting` |
| 1.0.4 | Installers look first and add only what is missing | Linux: broken package sources, old or missing Python, no internet, a broken new version, ports in use; the earlier version keeps running or is put back | `test_linux_installer_never_needs_the_package_sources` and the GitHub workflow `Tests` |
| 1.0.4 | Behind Apache or nginx | The log keeps the visitor's real address; a made-up one is ignored | `test_visitor_address_behind_a_web_server` |
| 1.0.3 | A sum at sign-in | After two wrong tries, also for unknown names; the answer is not in page, cookie or form; missing, wrong, used and expired answers refused before the password is looked at; requests without the page get no further; the lock still works; always and off; changing a password while signed in asks no sum | `test_asked_only_after_two_wrong_tries` `test_the_answer_is_nowhere_in_the_page` `test_missing_wrong_used_and_expired_answers` `test_a_direct_request_gets_no_further` `test_five_wrong_tries_still_lock` `test_always_and_off` `test_a_new_user_can_choose_a_password_while_the_sum_is_due` `test_changing_a_password_asks_no_sum_but_still_locks` |
| 1.0.3 | Demo projects | Every state is present, with a history over several weeks | `test_demo_data_has_every_state` |
| CERT | Planned or started | A new project needs one of them; started without a date gives a reminder | `test_a_new_project_is_planned_or_started` |
| CERT | Each state is counted once | The four tiles add up to all projects; the certificate does not mark a row as pending | `test_the_certificate_and_a_closed_project_with_changes` |
| CERT | Wording fits the role | Only who may register is told to enter the AMBAK number | `test_who_registers_is_told_so` |
| CERT | Only the auditor and admin register | HR is refused the number, the status and marking as updated, also through import; a setting allows it | `test_managers_do_not_enter_the_ambak_number` `test_managers_may_register_when_the_office_wants_that` |
| CERT | Overview | Each role sees its own waiting projects; the next one is offered | `test_overview_shows_each_person_what_is_waiting` |
| CERT | The whole row stays marked until updated | Opening the project does not clear them; changes made during an upload or registration stay marked; remarks do not count | `test_a_change_made_while_registering_stays_marked` `test_changes_stay_marked_until_uploaded_to_cert` `test_whole_row_is_marked_until_cert_is_up_to_date` `test_only_staff_who_manage_may_record_an_upload` |
| CERT | Planned audits | A start date is needed and cannot be in the past; passed dates do not block other changes; projects to register are listed and on the calendar | `test_planned_audit_needs_a_start_date_from_today_on` `test_registration_list_follows_the_start_date` `test_planned_is_read_as_the_sheets_not_started` |
| CERT | Closing | Needs a number and no waiting changes; sets the status columns; the final scope can be corrected and the old one stays in the history; opens again for a re-verification | `test_closing_a_project` `test_finished_projects_are_closed_with_their_final_scope` `test_a_project_cannot_be_closed_without_its_number` |
| CERT | Entry boxes for versions, Others and the representative | Written as the sheet's own text; old text is kept exactly; mistakes explained; testers fill in report dates only | `test_boxes_write_the_sheets_own_text` `test_saving_the_boxes_unchanged_keeps_the_sheets_spelling` `test_text_that_does_not_fit_the_boxes_stays_editable` `test_mistakes_in_the_boxes_are_explained` `test_tester_fills_in_report_dates_only` |
| CERT | Separate export with colours | New, pending, closed, scheduled and changed are filled; everything else keeps the office format | `test_export_colours_closed_scheduled_and_changed` |
| CERT | Re-verification | The next version line is started; lines left empty are not saved | `test_reverification_starts_the_next_version` |
| Optional | Assigned testers, off by default | Nothing to assign or filter by, and no rights from old assignments; when switched on, only assigned projects and allowed fields; namesakes | `test_no_work_assignment` `test_tester_updates_only_own_projects_and_fields` `test_two_testers_with_the_same_name` |
| Optional | Stages and planning dates, off by default | Hidden everywhere until switched on; no overdue or due-soon marks | `test_no_stages_or_deadline_tracking` |
| Excel match | All 22 office columns on screen | Same order and full wording in the list, form and project page, also when empty | `test_list_form_and_project_page_follow_the_excel_sheet` `test_short_list_is_remembered` |

## Permissions

`test_who_may_change_a_project` runs this table against the server, not the buttons. The tester columns apply only when assigned testers are switched on; otherwise a tester can only view.

| | Admin | Auditor | HR | Tester, own project | Tester, other project | Viewer |
|---|---|---|---|---|---|---|
| View, search | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Export | ✓ | ✓ | ✓ | ✓ | ✓ | refused, unless `viewers_export` is on |
| Progress, report dates, overall status, remarks | ✓ | ✓ | ✓ | ✓ | refused | refused |
| Other project fields, re-verification, closing | ✓ | ✓ | ✓ | refused | refused | refused |
| Add, import | ✓ | ✓ | ✓ | refused | refused | refused |
| AMBAK number, mark as updated at CERT | ✓ | ✓ | refused | refused | refused | refused |
| Archive, users, fields, activity, backups | ✓ | refused | refused | refused | refused | refused |

More: `test_roles_are_enforced_on_the_server` `test_role_change_applies_at_once` `test_every_route_is_covered_by_a_check` `test_unknown_role_or_field_cannot_be_slipped_in`

## Errors

| Situation | Tests |
|---|---|
| Page or project that does not exist, impossible numbers | `test_error_pages_are_friendly` |
| A fault in the program: nothing half-saved, no internals shown, reference for the admin | `test_a_crash_shows_a_reference_and_saves_nothing` |
| Mistakes in the settings files | `test_broken_settings_are_explained` |
| Too large an upload | `test_oversized_requests_are_refused` `test_oversized_upload_gets_a_readable_answer` |

## Other requirements

| Requirement | Tests |
|---|---|
| Recovers after a sudden stop, keeps answering under bad traffic | `test_data_survives_a_sudden_stop` `test_garbage_does_not_stop_the_server` `test_silent_connections_do_not_block_others` |
| Backup and tested restore, second drive, settings on screen | `test_backup_and_restore` `test_failing_second_folder_is_reported` `test_old_backups_are_trimmed` `test_bad_backups_are_refused` `test_backup_settings_from_the_screen` |
| 10,000 projects | `test_ten_thousand_projects_stay_quick`: on the build machine, list and search took about 0.1 seconds and a full export 2 to 3 seconds |
| Upgrade keeps data | `test_data_from_version_1_0_is_upgraded` `test_users_of_an_older_version_are_kept_when_the_auditor_role_is_added` |
| No office data in the repository | `test_template_holds_no_office_data` |
| Install, use, crash, upgrade and uninstall on Windows Server, Ubuntu 22.04 and 24.04, and Docker; install, use, repair and uninstall in containers of other Linux systems | GitHub workflows `Tests` and `Setup file` |

## Not tested automatically

- Windows 10 and 11 themselves (GitHub offers Windows Server only).
- 25 people working at the same moment.
- How the export looks when printed from Excel.
