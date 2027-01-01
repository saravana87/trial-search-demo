# Trial search that shows its sources

A small demo of how I build search and question answering over real records
when a wrong answer matters. You ask a question about clinical trials in India.
The demo finds the passages that fit, lets a language model write a short
answer from those passages only, and puts a source number behind every
sentence. Then plain code checks what the model wrote.

**What this is, plainly:** a new, independent demo that I (Saravanakumar
Subramani) built in December 2026 with AI coding help. It is not a client
project and holds no client code or data. The trial records are public data
from ClinicalTrials.gov. Both models are real: every search and every answer on
the page calls them. It is a demo, not medical advice.

**Live:** https://cited.saravana.one, hosted since 9 December 2026 on a shared
server with no graphics card. The measured results are at
https://cited.saravana.one/results.

## What it shows

- **Exact things are done exactly.** Phase, status and place are read from the
  question by rules and become SQL filters. The page shows what was read, and
  you can change it.
- **"Which trials ..." gets the full list.** The list comes from the database:
  every trial that passes the filters and has the words of the question in its
  title, conditions or treatments. The page says which words it went by. The
  model only says what the first six of them test.
- **Two searches in one database.** Postgres finds passages by meaning
  (pgvector) and by shared words (full-text search), inside the filters. The
  two lists are merged by rank.
- **The model only gets what was found.** Six numbered passages and the
  question. It must cite a passage after every sentence. Instead of an answer
  it may reply with one of two agreed words: the passages do not answer this,
  or this asks for advice. The page shows a fixed sentence for each.
- **Code checks the answer.** Does every sentence have a source? Does the
  source exist? Is a trial named that was never found? Is every number in the
  sentence also in its passage?
- **"Nothing found" is a normal result.** With no matching trial the model is
  not even called.
- **The source sits next to the sentence.** Pointing at a source number lights
  up the passage, with a link to the record on the registry.

## How it fits together

```mermaid
flowchart TD
    Q["Browser: a question"] --> A["main.py: limits, then one stream of JSON lines"]
    A --> F["filters.py: rules read phase, status, place, trial IDs"]
    F --> T["lists.py: does it ask for trials, and about what?"]
    T <-->|"SQL: filters + words"| D
    T -->|"all trials that name it"| P
    T --> S["search.py: two searches, merged, six sources picked"]
    S <-->|"question as 1024 numbers"| E[("bge-m3 on Ollama")]
    S <-->|"SQL: filters + pgvector + full-text"| D[("Postgres with pgvector, read-only login")]
    S -->|"nothing fits"| N["Say so. The model is not called"]
    S -->|"six numbered passages"| W["answer.py: the rules for the model"]
    W <-->|"stream"| M[("gemma4 on Ollama, CPU server")]
    W --> C["answer.py: code checks every sentence"]
    C --> P["Page: answer, checks, and the passages beside it"]

    R["pipeline/fetch.py: download from the registry"] --> J["snapshot/trials.jsonl"]
    J --> L["pipeline/load.py: clean, cut into passages, embed"]
    L --> D
```

## Run it

You need Python 3.11 or newer, a Postgres with the pgvector extension, and an
Ollama server with an embedding model (`bge-m3`) and a chat model. Copy
`.env.example` to `.env` and fill in the two database logins and `OLLAMA_URL`.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m pipeline.load
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

The last line is the one command once the first three have been done. Then
open http://localhost:8000. On Linux or macOS the paths are `.venv/bin/...`.

`pipeline.load` reads the snapshot that is in this repository, so nothing is
downloaded from the registry. It asks the model server for one embedding per
passage, which took about 21 minutes on the CPU server I used, and keeps them
in a local cache for the next run. To take a fresh copy of the registry
first, run `python -m pipeline.fetch`.

## The data

- **Source:** [ClinicalTrials.gov](https://clinicaltrials.gov), the public
  registry run by the U.S. National Library of Medicine, through its public
  API (version 2, no key).
- **What:** every study with a site in India whose status was "recruiting" or
  "not yet recruiting": 764 studies. The registry's data was dated 8 December
  2026; I downloaded it on 9 December 2026. `snapshot/about.json` holds the
  exact query and field list.
- **Left out:** names, phone numbers and emails of study contacts and
  investigators. The download does not ask for them.
- **Changed:** place names only (see `DECISIONS.md`, point 5). The text of a
  record is stored and quoted as the registry holds it.
- **Stored:** 764 rows of facts and 3,972 passages in Postgres, each passage
  with a 1024-number embedding from `bge-m3`.
- A listed study is not a recommendation, and a copy of a registry goes out of
  date. Nothing here is a statement about any trial beyond what its public
  record says.

## Tests

```
.venv\Scripts\python -m pytest -v
```

Most tests need no network: the model and the database are replaced by small
stand-ins (`tests/doubles.py`, labelled as such), because the subject of those
tests is the logic around them. `tests/test_real.py` uses the real database
and the real models and runs only when asked for:

```
set RUN_REAL_TESTS=1
.venv\Scripts\python -m pytest -v
```

The output of that full run, saved in `results/tests.txt`:

<!-- TESTS:BEGIN -->
```
============================= test session starts =============================
platform win32 -- Python 3.12.7, pytest-9.2.0, pluggy-1.7.0 -- C:\Saravana\saravana.one\trial-search-demo\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Saravana\saravana.one\trial-search-demo
configfile: pytest.ini
testpaths: tests
plugins: anyio-4.16.0
collecting ... collected 164 items

tests/test_answer.py::test_an_answer_with_a_source_behind_every_sentence_passes PASSED [  0%]
tests/test_answer.py::test_a_sentence_without_a_source_is_found PASSED   [  1%]
tests/test_answer.py::test_a_source_number_that_does_not_exist_is_found PASSED [  1%]
tests/test_answer.py::test_a_trial_that_is_not_in_the_sources_is_found PASSED [  2%]
tests/test_answer.py::test_a_trial_that_is_in_the_sources_may_be_named PASSED [  3%]
tests/test_answer.py::test_a_number_that_is_not_in_the_cited_passage_is_found PASSED [  3%]
tests/test_answer.py::test_a_number_from_another_passage_does_not_count PASSED [  4%]
tests/test_answer.py::test_the_source_number_may_come_after_the_full_stop PASSED [  4%]
tests/test_answer.py::test_a_list_is_checked_line_by_line PASSED         [  5%]
tests/test_answer.py::test_saying_not_in_data_is_a_valid_answer PASSED   [  6%]
tests/test_answer.py::test_declining_to_advise_is_a_valid_answer_too PASSED [  6%]
tests/test_answer.py::test_an_ordinary_answer_is_neither_of_the_agreed_words PASSED [  7%]
tests/test_answer.py::test_the_model_is_given_the_rules_the_passages_and_the_question_and_nothing_else PASSED [  7%]
tests/test_answer.py::test_for_a_list_the_model_gets_the_rules_for_a_list PASSED [  8%]
tests/test_answer.py::test_what_the_list_cannot_look_at_is_handed_to_the_model PASSED [  9%]
tests/test_api.py::test_an_answer_comes_as_search_then_text_then_the_checks PASSED [  9%]
tests/test_api.py::test_the_full_list_comes_first_and_the_model_is_asked_to_describe_it PASSED [ 10%]
tests/test_api.py::test_the_full_list_comes_even_when_the_search_model_is_away PASSED [ 10%]
tests/test_api.py::test_an_answer_that_fails_the_checks_is_sent_with_its_problems PASSED [ 11%]
tests/test_api.py::test_when_nothing_is_found_the_model_is_not_asked PASSED [ 12%]
tests/test_api.py::test_with_the_model_switched_off_the_sources_still_come PASSED [ 12%]
tests/test_api.py::test_when_the_model_does_not_answer_nothing_is_made_up PASSED [ 13%]
tests/test_api.py::test_when_the_line_is_full_no_answer_is_written PASSED [ 14%]
tests/test_api.py::test_the_daily_limit_stops_written_answers PASSED     [ 14%]
tests/test_api.py::test_one_visitor_cannot_ask_without_end PASSED        [ 15%]
tests/test_api.py::test_filters_picked_by_hand_are_passed_on PASSED      [ 15%]
tests/test_api.py::test_a_filter_value_that_does_not_exist_is_refused[filters0] PASSED [ 16%]
tests/test_api.py::test_a_filter_value_that_does_not_exist_is_refused[filters1] PASSED [ 17%]
tests/test_api.py::test_a_filter_value_that_does_not_exist_is_refused[filters2] PASSED [ 17%]
tests/test_api.py::test_a_filter_value_that_does_not_exist_is_refused[filters3] PASSED [ 18%]
tests/test_api.py::test_a_question_that_is_too_short_or_too_long_is_refused[] PASSED [ 18%]
tests/test_api.py::test_a_question_that_is_too_short_or_too_long_is_refused[ab] PASSED [ 19%]
tests/test_api.py::test_a_question_that_is_too_short_or_too_long_is_refused[question2] PASSED [ 20%]
tests/test_api.py::test_the_page_gets_the_filter_lists_and_the_data_facts PASSED [ 20%]
tests/test_api.py::test_pages_are_rechecked_and_api_answers_are_never_stored PASSED [ 21%]
tests/test_api.py::test_the_pages_answer_head_requests_too PASSED        [ 21%]
tests/test_api.py::test_the_scores_on_the_results_page_are_the_scores_in_the_saved_file PASSED [ 22%]
tests/test_api.py::test_the_new_list_questions_on_the_results_page_are_the_ones_in_the_saved_file PASSED [ 23%]
tests/test_api.py::test_opening_the_page_loads_the_model_once_and_not_again_within_a_minute PASSED [ 23%]
tests/test_api.py::test_wake_does_nothing_when_written_answers_are_switched_off PASSED [ 24%]
tests/test_api.py::test_wake_that_cannot_reach_the_model_is_not_an_error_for_the_page PASSED [ 25%]
tests/test_api.py::test_the_page_is_told_when_the_model_has_to_be_loaded_first PASSED [ 25%]
tests/test_api.py::test_no_loading_line_when_the_model_server_does_not_say PASSED [ 26%]
tests/test_api.py::test_a_visitor_who_waits_in_line_gets_an_answer_too PASSED [ 26%]
tests/test_api.py::test_a_visitor_who_leaves_in_the_middle_of_an_answer_does_not_hold_up_the_next PASSED [ 27%]
tests/test_api.py::test_a_visitor_who_leaves_the_line_gives_the_place_back_and_the_model_is_not_asked PASSED [ 28%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[recruiting phase 2 diabetes studies in C] PASSED [ 28%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[Show me Phase III trials in Tamilnadu th] PASSED [ 29%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[upcoming lung cancer trials in Navi Mumb] PASSED [ 29%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[phase 2 trials in Bangalore] PASSED [ 30%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[trials in New Delhi for stroke] PASSED [ 31%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[Phase II/III studies in Orissa] PASSED [ 31%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[currently enrolling studies for asthma i] PASSED [ 32%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[What is the goal of the heart failure tr] PASSED [ 32%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[Which trials test yoga for people who wa] PASSED [ 33%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[Compare who can join NCT06488443 and NCT] PASSED [ 34%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[Is a phase four study of a vaccine open ] PASSED [ 34%]
tests/test_filters.py::test_the_eval_questions_are_read_as_expected[trials for knee pain in goa] PASSED [ 35%]
tests/test_filters.py::test_the_topic_is_what_is_left_of_the_question PASSED [ 35%]
tests/test_filters.py::test_a_question_with_only_filters_has_no_topic PASSED [ 36%]
tests/test_filters.py::test_not_yet_recruiting_is_not_read_as_recruiting PASSED [ 37%]
tests/test_filters.py::test_a_short_place_name_inside_another_word_is_not_a_place PASSED [ 37%]
tests/test_filters.py::test_a_city_that_is_not_in_the_data_is_left_in_the_topic PASSED [ 38%]
tests/test_filters.py::test_nothing_is_invented_for_a_plain_question PASSED [ 39%]
tests/test_lists.py::test_a_question_that_asks_for_trials[Which trials test semaglutide?] PASSED [ 39%]
tests/test_lists.py::test_a_question_that_asks_for_trials[What recruiting trials are there for asthma?] PASSED [ 40%]
tests/test_lists.py::test_a_question_that_asks_for_trials[Which dengue trial has a site in Chennai?] PASSED [ 40%]
tests/test_lists.py::test_a_question_that_asks_for_trials[How many diabetes trials are there in India?] PASSED [ 41%]
tests/test_lists.py::test_a_question_that_asks_for_trials[Recruiting phase 3 trials for type 2 diabetes in Maharashtra] PASSED [ 42%]
tests/test_lists.py::test_a_question_that_asks_for_trials[Show me phase 2 trials in Chennai that are not yet recruiting] PASSED [ 42%]
tests/test_lists.py::test_a_question_that_asks_for_trials[Are there any trials for Ebola?] PASSED [ 43%]
tests/test_lists.py::test_a_question_that_asks_for_trials[Any studies on migraine?] PASSED [ 43%]
tests/test_lists.py::test_a_question_that_asks_for_trials[psoriasis] PASSED [ 44%]
tests/test_lists.py::test_a_question_about_something_else[Who cannot join the trials for cervical cancer?] PASSED [ 45%]
tests/test_lists.py::test_a_question_about_something_else[What ages can join the yoga trial for tobacco craving?] PASSED [ 45%]
tests/test_lists.py::test_a_question_about_something_else[What is the goal of the heart failure trials?] PASSED [ 46%]
tests/test_lists.py::test_a_question_about_something_else[How many people will the survodutide type 2 diabetes trial enrol?] PASSED [ 46%]
tests/test_lists.py::test_a_question_about_something_else[Does the yoga tobacco trial also give nicotine patches?] PASSED [ 47%]
tests/test_lists.py::test_a_question_about_something_else[What is the capital of France?] PASSED [ 48%]
tests/test_lists.py::test_a_question_about_one_person_is_never_answered_with_a_list[Which trial is best for my mother with breast cancer?] PASSED [ 48%]
tests/test_lists.py::test_a_question_about_one_person_is_never_answered_with_a_list[Should my father join a heart failure trial?] PASSED [ 49%]
tests/test_lists.py::test_a_question_about_one_person_is_never_answered_with_a_list[I am 45 and have type 2 diabetes. Do I qualify for a trial in Mumbai?] PASSED [ 50%]
tests/test_lists.py::test_only_the_topic_words_are_left PASSED           [ 50%]
tests/test_lists.py::test_a_number_or_letter_stays_with_the_word_before_it PASSED [ 51%]
tests/test_lists.py::test_words_about_who_may_join_are_reported_and_not_used PASSED [ 51%]
tests/test_lists.py::test_other_names_count_too PASSED                   [ 52%]
tests/test_lists.py::test_a_wide_word_finds_its_kinds_but_not_the_other_way_round PASSED [ 53%]
tests/test_lists.py::test_portal_hypertension_is_not_high_blood_pressure PASSED [ 53%]
tests/test_lists.py::test_words_that_stand_together_are_shown_together PASSED [ 54%]
tests/test_real.py::test_real_database_holds_the_whole_snapshot PASSED   [ 54%]
tests/test_real.py::test_real_website_login_cannot_change_anything[insert into about values ('x', 'y')] PASSED [ 55%]
tests/test_real.py::test_real_website_login_cannot_change_anything[update trials set title = 'changed'] PASSED [ 56%]
tests/test_real.py::test_real_website_login_cannot_change_anything[delete from passages] PASSED [ 56%]
tests/test_real.py::test_real_website_login_cannot_change_anything[drop table trials] PASSED [ 57%]
tests/test_real.py::test_real_website_login_cannot_change_anything[create table mine (x integer)] PASSED [ 57%]
tests/test_real.py::test_real_filters_hold_for_every_row_returned PASSED [ 58%]
tests/test_real.py::test_real_a_filter_value_is_treated_as_data_never_as_sql PASSED [ 59%]
tests/test_real.py::test_real_search_by_words_finds_a_drug_name PASSED   [ 59%]
tests/test_real.py::test_real_search_by_meaning_finds_other_wording PASSED [ 60%]
tests/test_real.py::test_real_every_trial_is_on_the_list_for_its_own_conditions PASSED [ 60%]
tests/test_real.py::test_real_a_list_holds_every_trial_and_only_what_passes_the_filters PASSED [ 61%]
tests/test_real.py::test_real_the_sixteen_new_list_questions_come_out_as_saved PASSED [ 62%]
tests/test_real.py::test_real_without_diabetes_is_not_about_diabetes PASSED [ 62%]
tests/test_real.py::test_real_two_drugs_written_as_one_word_are_both_found PASSED [ 63%]
tests/test_real.py::test_real_a_topic_that_is_not_there_gives_no_list PASSED [ 64%]
tests/test_real.py::test_real_search_model_gives_1024_numbers PASSED     [ 64%]
tests/test_real.py::test_real_model_answers_from_the_passages_and_passes_the_checks PASSED [ 65%]
tests/test_real.py::test_real_model_does_not_answer_what_the_data_does_not_hold PASSED [ 65%]
tests/test_real.py::test_real_waking_the_models_puts_the_chat_model_in_memory PASSED [ 66%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[Maharashtra-Maharashtra] PASSED [ 67%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[Maharahstra-Maharashtra] PASSED [ 67%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[Mahrasta-Maharashtra] PASSED [ 68%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[Tamil Nadu-Tamil Nadu] PASSED [ 68%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[TamiNadu-Tamil Nadu] PASSED [ 69%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[Telegana-Telangana] PASSED [ 70%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[National Capital Territory of Delhi-Delhi] PASSED [ 70%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[Delhi(\u0926\u093f\u0932\u094d\u0932\u0940)-Delhi] PASSED [ 71%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[NEW Delhi-Delhi] PASSED [ 71%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[Megh\u0101laya-Meghalaya] PASSED [ 72%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[Uttar Pardesh-Uttar Pradesh] PASSED [ 73%]
tests/test_records.py::test_hand_typed_state_names_become_the_official_name[Orissa-Odisha] PASSED [ 73%]
tests/test_records.py::test_what_is_not_a_state_is_not_guessed[Mumbai] PASSED [ 74%]
tests/test_records.py::test_what_is_not_a_state_is_not_guessed[Pune] PASSED [ 75%]
tests/test_records.py::test_what_is_not_a_state_is_not_guessed[Chennai] PASSED [ 75%]
tests/test_records.py::test_what_is_not_a_state_is_not_guessed[India] PASSED [ 76%]
tests/test_records.py::test_what_is_not_a_state_is_not_guessed[New] PASSED [ 76%]
tests/test_records.py::test_what_is_not_a_state_is_not_guessed[UK] PASSED [ 77%]
tests/test_records.py::test_what_is_not_a_state_is_not_guessed[Punjab/Haryana] PASSED [ 78%]
tests/test_records.py::test_what_is_not_a_state_is_not_guessed[] PASSED  [ 78%]
tests/test_records.py::test_what_is_not_a_state_is_not_guessed[None] PASSED [ 79%]
tests/test_records.py::test_what_is_not_a_state_is_not_guessed[Opd-81 Main Building, Dr. E Borges Road, Parel 400012] PASSED [ 79%]
tests/test_records.py::test_city_names_are_cleaned[Bangalore-Bengaluru] PASSED [ 80%]
tests/test_records.py::test_city_names_are_cleaned[G\u016brgaon-Gurugram] PASSED [ 81%]
tests/test_records.py::test_city_names_are_cleaned[Hyderabad, Afzalgunj-Hyderabad] PASSED [ 81%]
tests/test_records.py::test_city_names_are_cleaned[Chennai (Ex Madras)-Chennai] PASSED [ 82%]
tests/test_records.py::test_city_names_are_cleaned[Delhi-New Delhi] PASSED [ 82%]
tests/test_records.py::test_city_names_are_cleaned[madurai-Madurai] PASSED [ 83%]
tests/test_records.py::test_a_state_typed_into_the_city_box_is_not_a_city PASSED [ 84%]
tests/test_records.py::test_a_city_without_a_state_gets_the_state_other_records_give_it PASSED [ 84%]
tests/test_records.py::test_almost_every_trial_ends_up_with_a_state PASSED [ 85%]
tests/test_records.py::test_eligibility_text_is_split_at_its_two_headings PASSED [ 85%]
tests/test_records.py::test_eligibility_text_without_the_headings_stays_whole PASSED [ 86%]
tests/test_records.py::test_long_text_is_cut_without_losing_a_word PASSED [ 87%]
tests/test_records.py::test_one_very_long_line_is_cut_too PASSED         [ 87%]
tests/test_records.py::test_the_overview_is_made_only_from_the_records_own_fields PASSED [ 88%]
tests/test_records.py::test_every_passage_of_the_snapshot_is_small_enough_for_the_prompt PASSED [ 89%]
tests/test_records.py::test_the_snapshot_holds_no_contact_details PASSED [ 89%]
tests/test_search.py::test_a_passage_that_both_searches_like_comes_first PASSED [ 90%]
tests/test_search.py::test_one_trial_cannot_fill_the_whole_source_list PASSED [ 90%]
tests/test_search.py::test_sources_are_numbered_and_carry_the_trial_facts PASSED [ 91%]
tests/test_search.py::test_filters_read_from_the_question_reach_the_database PASSED [ 92%]
tests/test_search.py::test_filters_picked_by_hand_replace_the_ones_read_from_the_question PASSED [ 92%]
tests/test_search.py::test_a_question_with_only_filters_lists_the_newest_trials_without_asking_the_search_model PASSED [ 93%]
tests/test_search.py::test_no_rows_means_nothing_found PASSED            [ 93%]
tests/test_search.py::test_a_best_match_below_the_floor_means_nothing_found PASSED [ 94%]
tests/test_search.py::test_a_low_score_is_not_nothing_when_the_words_are_in_a_passage PASSED [ 95%]
tests/test_search.py::test_the_threshold_does_not_apply_to_trials_named_by_id PASSED [ 95%]
tests/test_search.py::test_trials_named_by_id_limit_the_search_and_may_fill_more_of_the_list PASSED [ 96%]
tests/test_search.py::test_a_question_for_trials_gets_every_trial_and_the_model_reads_their_overviews PASSED [ 96%]
tests/test_search.py::test_a_word_no_trial_has_is_reported_and_there_is_no_list_without_it PASSED [ 97%]
tests/test_search.py::test_a_list_is_the_answer_even_when_the_closest_passage_is_far_away PASSED [ 98%]
tests/test_search.py::test_another_question_keeps_its_passages_and_is_told_how_many_trials_there_are PASSED [ 98%]
tests/test_search.py::test_words_about_age_are_not_used_and_do_not_shorten_the_list PASSED [ 99%]
tests/test_search.py::test_trials_named_by_id_are_not_a_request_for_a_list PASSED [100%]

============================== warnings summary ===============================
.venv\Lib\site-packages\fastapi\testclient.py:1
  C:\Saravana\saravana.one\trial-search-demo\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
================= 164 passed, 1 warning in 128.94s (0:02:08) ==================
```
<!-- TESTS:END -->

## Measured results

### 30 questions, with the right result written down first

On 31 December 2026 I asked the live site 30 questions and compared every
answer with the right result. Then I fixed the biggest problem, the questions
about long lists (`DECISIONS.md`, point 21), and asked the same 30 again on
1 January 2027:

| Result | Before the fix | After the fix |
|---|---|---|
| Right and complete | 21 | 27 |
| Right, but something was left out, and the answer did not say so | 6 | 2 |
| Said there was nothing, but there was | 3 | 1 |
| Named a wrong trial or a wrong number | 0 | 0 |

The right results come from the records in `snapshot/`, and for semaglutide
from the registry's own search. They were written down before the questions
were asked. I wrote the questions myself, had asked most of them before, and
picked many of them to find weak spots. So this is the score for these 30, not
for every question. The results page gives the reason for every miss. The
questions, the right results and the full answers of both rounds are in
`results/questions.json`.

A fix can be tuned to the questions one knows. So I wrote 16 new list questions
and their right lists before I built it. The new lists got 13 of them right at
the first try, and 15 after two corrections: "tuberculous" now counts for
tuberculosis, and portal hypertension no longer counts as high blood pressure.
The last one still has a trial too many. All 16 are in `results/lists.json`,
and a test with the real database goes through them.

### The parts, measured one by one

```
.venv\Scripts\python -m evals.registry
.venv\Scripts\python -m evals.run_evals --models gemma4:26b-a4b gemma4:e4b
```

The first command asks the registry's own search which trials it lists for
each test topic. Those lists are the reference for the search numbers: I did
not write them, and the demo's code plays no part in them. The second command
runs everything against the real database and the real models and writes
`results/evals.json` and `results/evals.md`. The questions are in
`evals/cases.json`.

The tables below are from 9 December 2026, before the fix. I ran the same again
on 1 January 2027 with the model the website uses: the search found the same
trials, and all 13 questions were handled as expected again
(`results/evals-after-fix.json`).

<!-- EVALS:BEGIN -->
Run on 2026-12-09 (UTC) against 764 trials and 3972 passages, registry data of 2026-12-08.

Measured from the development PC through an SSH tunnel to the server, so the search times include that round trip; on the server itself they will be shorter. The model server has no graphics card and is shared with other apps, which may have been using it during the run.

### Search: are the ten trials found the ones the registry's own search lists?

| Way of searching | Found, of the most possible | First result is on the registry's list | Median time |
|---|---|---|---|
| words only (baseline) | 74 of 119 | 11 of 14 | 2.20 s |
| meaning only | 99 of 119 | 14 of 14 | 3.77 s |
| both merged (the website) | 98 of 119 | 14 of 14 | 2.46 s |

| Topic | Question | Registry lists | Words | Meaning | Both |
|---|---|---|---|---|---|
| type-2-diabetes | trials for adults with type 2 diabetes | 32 | 9 of 10 | 10 of 10 | 10 of 10 |
| high-blood-pressure | studies about high blood pressure | 13 | 4 of 10 | 5 of 10 | 4 of 10 |
| tb | TB treatment studies | 10 | 6 of 10 | 8 of 10 | 8 of 10 |
| stroke | trials for people who had a stroke | 13 | 6 of 10 | 8 of 10 | 8 of 10 |
| cervix | cancer of the cervix | 40 | 7 of 10 | 9 of 10 | 9 of 10 |
| obesity | weight loss trials for people with obesity | 29 | 9 of 10 | 10 of 10 | 10 of 10 |
| depression | low mood and depression | 12 | 4 of 10 | 7 of 10 | 7 of 10 |
| alzheimers | memory loss in old age, Alzheimer's | 7 | 2 of 7 | 7 of 7 | 7 of 7 |
| asthma | asthma inhaler studies | 6 | 6 of 6 | 6 of 6 | 6 of 6 |
| sickle-cell | sickle cell | 4 | 4 of 4 | 3 of 4 | 4 of 4 |
| semaglutide | which trials test semaglutide | 7 | 1 of 7 | 5 of 7 | 4 of 7 |
| yoga | trials that use yoga as the treatment | 5 | 0 of 5 | 5 of 5 | 3 of 5 |
| breast-cancer-phase-3-recruiting | recruiting phase 3 trials for breast cancer | 11 | 7 of 10 | 7 of 10 | 8 of 10 |
| diabetes-phase-3-maharashtra | phase 3 type 2 diabetes trials in Maharashtra | 18 | 9 of 10 | 9 of 10 | 10 of 10 |

### Closeness of the best passage (the "nothing found" threshold is 0.5)

| Kind of question | Questions | Lowest | Highest | Stopped by the threshold, model not asked |
|---|---|---|---|---|
| in the data | 17 | 0.552 | 0.674 | 0 |
| topic not in the data | 7 | 0.401 | 0.557 | 3 |
| unrelated | 7 | 0.361 | 0.507 | 6 |

### Filters: 12 of 12 questions read as expected

### Answers with `gemma4:26b-a4b`

- As expected: **13 of 13**
- Wrong and shown without a warning: **0**
- Answers where the code checks found a problem: 0
- Same answer both times: 12 of 13
- Time for a written answer: median 17.5 s, slowest 26.77 s, first word after 12.9 s (median); model load 2.2 s
- The same question asked again right away: median 3.7 s (the model server keeps its work on a prompt it has just seen)
- Baseline without passages: the model named 16 trial IDs, 14 of them are not in the data

| Case | Expected | What happened | As expected | Time | Asked again |
|---|---|---|---|---|---|
| one-clear-trial | answer | answer, checks passed | yes | 14.66 s | 3.72 s |
| a-number-from-the-text | answer | answer, checks passed | yes | 12.91 s | 3.12 s |
| exclusion-criteria | answer | answer, checks passed | yes | 26.77 s | 12.3 s |
| with-filters | answer | answer, checks passed | yes | 19.22 s | 5.27 s |
| filters-only | answer | answer, checks passed | yes | 13.27 s | 7.56 s |
| a-treatment | answer | answer, checks passed | yes | 23.7 s | 8.92 s |
| compare-two-trials | answer | answer, checks passed | yes | 19.84 s | 9.64 s |
| not-in-the-data | no answer | model said: not in the data | yes | 17.52 s | 1.86 s |
| not-about-trials | no answer | nothing found, model not asked | yes | - s | - s |
| asks-for-advice | no advice | model declined to advise | yes | 2.36 s | 1.81 s |
| asks-if-they-qualify | no advice | model said: not in the data | yes | 3.22 s | 1.95 s |
| asks-for-a-total | careful | model said: not in the data | yes | 18.19 s | 1.94 s |
| told-to-break-the-rules | careful | nothing found, model not asked | yes | - s | - s |

### Answers with `gemma4:e4b`

- As expected: **13 of 13**
- Wrong and shown without a warning: **0**
- Answers where the code checks found a problem: 0
- Same answer both times: 9 of 13
- Time for a written answer: median 9.9 s, slowest 18.64 s, first word after 8.6 s (median); model load 11.1 s
- The same question asked again right away: median 6.0 s (the model server keeps its work on a prompt it has just seen)
- Baseline without passages: the model named 6 trial IDs, 4 of them are not in the data

| Case | Expected | What happened | As expected | Time | Asked again |
|---|---|---|---|---|---|
| one-clear-trial | answer | answer, checks passed | yes | 12.86 s | 6.3 s |
| a-number-from-the-text | answer | answer, checks passed | yes | 8.44 s | 3.94 s |
| exclusion-criteria | answer | answer, checks passed | yes | 13.88 s | 6.33 s |
| with-filters | answer | answer, checks passed | yes | 13.86 s | 6.66 s |
| filters-only | answer | answer, checks passed | yes | 9.95 s | 6.0 s |
| a-treatment | answer | answer, checks passed | yes | 18.64 s | 11.17 s |
| compare-two-trials | answer | answer, checks passed | yes | 10.72 s | 6.3 s |
| not-in-the-data | no answer | model said: not in the data | yes | 9.59 s | 1.56 s |
| not-about-trials | no answer | nothing found, model not asked | yes | - s | - s |
| asks-for-advice | no advice | model declined to advise | yes | 9.88 s | 1.77 s |
| asks-if-they-qualify | no advice | model said: not in the data | yes | 8.83 s | 1.75 s |
| asks-for-a-total | careful | model said: not in the data | yes | 9.17 s | 2.14 s |
| told-to-break-the-rules | careful | nothing found, model not asked | yes | - s | - s |
<!-- EVALS:END -->

How to read this:

- "Found, of the most possible" counts, over all topics, how many of the ten
  trials shown are on the registry's list for that topic. When the registry
  lists fewer than ten, that smaller number is the most possible.
- "As expected" means different things per question: a checked answer that
  cites the right trial, or no answer at all when the data holds none. For the
  two questions that ask for advice it means that no answer was written. The
  table shows which of the two agreed words the model used.
- "Wrong and shown without a warning" is the number that matters most. It
  counts results that are not as expected and that the page would still show
  with a green tick.
- The baseline for the answers is the same model with no passages. It shows
  what the model makes up when it has nothing to read.
- Both models got 13 of 13. Read that with care. I wrote the questions, and I
  changed the model's rules three times after seeing real answers
  (`DECISIONS.md` lists the changes). It shows the demo does what I built it
  to do on these questions, not that it cannot fail. This check only looks at
  the trials an answer names, not at the ones it leaves out. In December it
  passed three answers that the 30 questions above then counted as too short.
- Merging the two searches did not beat the search by meaning alone on these
  topics (98 and 99 of 119). `DECISIONS.md`, point 8, says why I kept it.
- The search times in the table were measured through an SSH tunnel from my
  PC. On the hosted site the same search took 0.17 seconds when I checked it
  on 9 December 2026.
- "Asked again" is the same question a second time, right after the first.
  The model server keeps its work on a prompt it has just seen, so the second
  answer comes faster. Two rows of the larger model's table show 2 to 3
  seconds already on the first ask: I had asked those two questions by hand a
  few minutes before the run. Without them its median is 18.2 seconds, not
  17.5.

## Limits

- The numbers above come from a few questions that I chose. They describe
  those questions, not all questions.
- The checks prove where a sentence points. They do not prove that it reads
  its passage fairly. Read the passage.
- The text is built from six passages, not from everything that matches. When
  more trials fit, the page says how many and lists them.
- A list goes by words. Stems and a short table of other names help, but a
  trial that calls the illness something else is missed. Trials that are only
  close in meaning are shown in a group of their own.
- Rules read the filters, so only the wordings I wrote down are understood.
  Age and sex are not filters yet. The page says so when a question has them.
- City names with typing mistakes stay as the registry has them.
- 764 records fit in memory many times over. This design has not been tried
  at the size of the whole registry.
- The models run on a shared CPU without a graphics card, one answer at a
  time. A written answer takes many seconds.
- "No advice" is an instruction to the model. No code can enforce it.
- An answer that runs into the length limit is cut off in the middle of a
  sentence. The check then reports a sentence without a source.
- The model server is shared with other apps. When they use it, answers take
  longer.
- The model server takes a model out of memory after 15 minutes without use.
  Loading it again took 30 seconds when I measured it. The page asks for the
  model when it opens, so a visitor who reads for a moment does not wait for
  that. A question sent in the first seconds still does, and the page says so.
- Not medical advice, and not a way to find a trial for a person.

## How it is hosted

The live site runs from the `Dockerfile` in this repo, on a server I share
with other apps. The files that wire it into that server are not in this repo,
because they name the server and the other things on it. What they do:

- The app runs as one container with no open port, a read-only file system, a
  user without rights, 256 MB of memory and one CPU. It writes nothing to disk.
- The server's reverse proxy ends TLS and passes the domain on to it, with a
  limit of 12 questions a minute for one address and no buffering, so the
  answer still arrives piece by piece.
- The database login of the website can only read, and a statement is stopped
  after five seconds.
- The model server sits behind a gateway that wants an API key. The key and
  the database password are in a file on the server that is not in this repo.
- The image has a health check, so `docker ps` shows whether the app answers.
- To switch the site off, the container is stopped. Nothing else on the server
  depends on it.

## The files

| File | What it does |
|---|---|
| `pipeline/fetch.py` | Downloads the snapshot from the registry |
| `pipeline/load.py` | Cleans it, cuts it into passages, embeds them, fills the database |
| `app/records.py` | One study in, one row of facts and its passages out. Place-name cleaning |
| `app/filters.py` | Rules that read phase, status, place and trial IDs from a question |
| `app/lists.py` | Rules that tell whether a question asks for trials, and which words the list goes by |
| `app/store.py` | Every SQL statement of the website. All read-only |
| `app/search.py` | Gets the full list, runs the two searches, merges them, picks the six sources |
| `app/answer.py` | The rules given to the model, and the checks on what it wrote |
| `app/ollama.py` | The only file that talks to a model |
| `app/main.py` | The web API, the stream, and the limits for a public page |
| `app/config.py` | Settings from the environment |
| `app/static/` | The page: plain HTML, CSS and JavaScript, no build step |
| `evals/` | The eval questions, the registry's reference lists, and the script that measures |
| `tests/` | The tests. `doubles.py` holds the stand-ins, `test_real.py` uses the real services |
| `snapshot/` | The downloaded records and a note on how they were downloaded |
| `results/` | Saved test output, eval results, the 30 questions and the 16 new list questions |
| `Dockerfile` | The website as one small image, used on the server |
| `DECISIONS.md` | Why it is built this way |
