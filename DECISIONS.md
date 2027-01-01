# Decisions

The choices behind this demo, and what each one costs. Written so that I can
explain any of them when asked.

## 1. The model writes one thing: the answer

Four steps make an answer. Rules read the filters. The database finds the
passages. The model writes. Rules check what it wrote. Only the third step is
a model. Everything that can be exact is done by code, because code gives the
same result every time and can be tested.

Cost: the demo is less flexible than one where a model plans every step. It
cannot handle a question that needs a second search, for example.

## 2. Filters are read by rules, not by a model

A phase, a status and a place come from short lists of allowed values. A rule
finds "phase 2" or "Tamil Nadu" in a question in microseconds and never invents
a value. The filters that were read are shown on the page, and the visitor can
change them.

Cost: rules only know the wordings I wrote down. "Second phase" is not read as
Phase 2. When a filter is missed, the question still goes to the search by
meaning, so the result gets weaker, not wrong.

## 3. Real public data, one small snapshot

The data is every study on ClinicalTrials.gov that has a site in India and was
recruiting or about to on the day of the download: 764 records. It is real, so
it is messy, and the demo has to deal with that. It is small, so the whole
pipeline runs on one CPU and every eval case can be read by a person.

Cost: it is not live, and 764 records say nothing about how the design would
behave with 600,000.

## 4. No contact details

The registry lists names, phone numbers and emails of study contacts. The
download asks only for the fields the demo needs, so those details never
reached this machine. A test checks that the snapshot file has none.

## 5. Place names are cleaned, text is not

State names are typed by hand in the registry. Each one is mapped to the
official list of states: by exact match, then by a short list of other names,
then by closest spelling. A site with a city but no state gets the state that
other records give for that city. City names get a few known renames
(Bangalore to Bengaluru). I do not fix city typing mistakes by closest
spelling: Mangalore and Bangalore are too close.

The text of a record is never changed. What the page quotes is what the
registry holds.

## 6. Postgres with pgvector, on the server that was already there

Filters, search by meaning and search by words all happen in one SQL statement
each, inside one database. There was already a Postgres with pgvector on the
server I host on, so the demo got its own database there and no new service.

The website connects with a login that can only read: it has SELECT and
nothing else, the session is read-only, and a query may run for 5 seconds at
most. A second login owns the tables and is used only by the load script. So
even a mistake in the website's code could not change the data.

There is no vector index. With about 4,000 passages the database compares the
question with every passage, which is exact and takes a few milliseconds. An
index would trade a little accuracy for speed that is not needed here.

Cost: the demo depends on a database that other apps use too.

## 7. Passages follow the record's own sections

A record is cut into an overview, the summary, the inclusion criteria and the
exclusion criteria, each in pieces of at most about 1,100 characters. The
registry's own headings are used for the cuts, so "who can join" and "who
cannot join" never end up in one passage. The overview is a few lines that the
code puts together from the record's fields (phase, status, cities, sponsor),
so those facts can be found and cited too. It is labelled as such on the page.

For the search by meaning, each passage is embedded together with its trial's
title. A line such as "pregnant women" means little without knowing the trial.

## 8. Two searches, merged by rank

Search by meaning finds "hypertension" for "high blood pressure". Search by
words finds a drug name exactly. Each returns its best 40 passages, and the two
lists are merged by reciprocal rank fusion: a passage gets 1/(60 + its place)
from each list, added up. Places can be compared between the two searches,
their raw scores cannot.

What the numbers say (results page): on my 14 topics, words alone found 74 of
the 119 trials it could have found, meaning alone 99, and both merged 98. So
on topic questions the word search adds nothing to the meaning search. It
earns its place with exact strings: "sickle cell" gives 4 of 4 merged and 3 of
4 by meaning alone. It also costs something: a question with "yoga" in it got
3 of 5 merged and 5 of 5 by meaning alone. Postgres ranks by how often the
words occur, and it does not know that "treatment" is a common word and "yoga"
a rare one.

I tried leaving very common words out of the word search. Depending on where
I put the cut, the merged result moved between 91 and 101 of 119. A gain that
depends that much on one number, measured on 14 topics, is not one I trust, so
I left it out. A word search that weighs rare words is the proper fix.

## 9. Six sources, at most two from one trial

The model gets the six best passages. One long record cannot fill the list,
because at most two passages come from the same trial. When the question names
one or two trials by their registry ID, the search is limited to them and they
may fill more of the list.

Cost: the text is built from six passages, not from everything that matches.
When more trials fit, the page says how many and lists them (point 21), and
the model is told never to state totals.

## 10. Three ways to say "nothing found"

1. No trial matches the filters: the code says so. The model is not called.
2. The closest passage is too far from the question: the code says so. The
   model is not called. (See the note on the threshold below.)
3. The passages do not answer the question: the model must reply with an
   agreed word, `NOT_IN_DATA`, and the page turns that into a plain sentence.

**The threshold.** A search by meaning always returns its closest passages,
even for a question about cooking, so "too far" needs a number. I measured how
close the best passage is for three kinds of questions (the table is on the
results page). For 17 questions whose topic is in the data the score was 0.552
to 0.674. For 7 medical topics that are not in the data it was 0.401 to 0.557.
For 7 unrelated questions it was 0.361 to 0.507. The groups overlap, so no
line separates them.

I put the line at 0.50, below every in-the-data question I tried. It stops 6 of
the 7 unrelated questions and 3 of the 7 absent topics before the model is
called. The rest is left to way 3. Two exceptions keep the line from doing
harm. It does not apply when the question names trials by their ID. And it
does not apply when one passage holds every word of the question: a rare drug
name scores low by meaning but is an exact hit by words.

Cost: the line was set on the same few questions it is reported on. It is a
cheap first filter, not a guarantee.

## 11. Code checks the answer after the model wrote it

Every sentence must end with a source number. After the last word, rules check
that every sentence has a number, that each number is a real passage, that no
trial ID appears that is not among the sources, and that every number in a
sentence (an age, a dose, a count) also stands in the passage it cites.

These checks do not prove that a sentence reads its passage fairly. They prove
where it points, and they catch the cheap and dangerous mistakes. That is why
the passage is shown next to the answer.

## 12. An answer that fails a check is shown with a warning

The page shows it with the list of problems. For a demo, seeing the failure is
the point. In a product I would not show it: I would ask the model once more,
and fall back to the passages alone.

## 13. No advice

The rules tell the model that it is not a doctor. When a question asks whether
a person qualifies or should join, it must reply with a second agreed word,
`NO_ADVICE`, and the page shows a fixed sentence in its place. A question about
what a record says ("what ages can join this trial?") is still answered.

In the first version the model wrote the refusal itself. It then put a source
number behind "I am not a doctor", because every sentence must have one. A
fixed sentence from the page is cleaner than a refusal with a source that does
not back it.

This part is only instruction. No code check can tell advice from a report, so
the evals have two cases for it and the page says "not medical advice" in
three places.

## 14. The answer is streamed

On this CPU the model needs several seconds before the first word. The page
gets a stream of JSON lines: the sources first, then the answer piece by
piece, then the checks. It is one ordinary HTTP response read with `fetch`. No
WebSocket and no library.

## 15. Limits for a public page on a shared CPU

One answer is written at a time and a few more may wait. A visitor may ask six
questions a minute, and there is a daily cap on written answers. The same
question does not ask the search model twice. The front nginx has its own
limits before any of this. Written answers can be switched off with one
setting; the search keeps working.

## 16. No retrieval framework

The pipeline is a few hundred lines of plain Python and SQL. A framework would
hide the parts this demo is about: what is searched, what the model is given,
and what is checked.

## 17. Stand-ins only in tests

The tests use a fake model and a fake database where the subject is the logic
around them. They are in `tests/doubles.py` and say what they are. The evals
and the tests in `tests/test_real.py` use the real database and real models.

## 18. Which model

Both models are Gemma 4 on the shared Ollama server, on a CPU. No paid API was
a rule for this demo; the price is the wait. I ran the same 13 questions with
each model (results page):

- `gemma4:26b-a4b`, the larger one: 13 of 13 as expected. A written answer
  took 13 to 27 seconds, 18 in the middle.
- `gemma4:e4b`, the small one: 13 of 13 as well, in 8 to 19 seconds, 10 in the
  middle.

On these questions the small model is as safe as the large one and almost
twice as fast. The website still uses the large one. It keeps closer to the
format: it names a trial by its title, where the small one sometimes copies
the heading line with its bars. And it wrote the same text both times for 12
of the 13 questions, the small one for 9. Thirteen questions cannot settle
this, and this check does not see trials that an answer leaves out. The model
is one setting (`CHAT_MODEL`), so changing it is one line.

Without passages, the large model named 16 trial IDs across the 13 questions.
14 of them are not in the data; the other 2 were given in the question. That
is the baseline the passages and the checks are there to beat.

## 19. The same context size as the other apps on the model server

The model server is shared. Ollama loads a model for one context size, and
loads it again when a caller asks for another size. While I measured, another
app started to use the same model with a larger size. From then on the model
was loaded again before every request, for both of us: my answers took 85 to
123 seconds instead of about 20, and the other app slowed down too.

The server's log showed the two sizes. The demo now asks for the size the
other app uses (16,384 tokens, the setting `CONTEXT_TOKENS`). A prompt here is
under 2,000 tokens, so the larger size costs the demo nothing, and the loaded
model is shared.

Cost: the setting depends on what other apps do. If one of them changes its
number, this one has to follow.

## 20. The page wakes the model

The model server keeps a model in memory for 15 minutes after its last use.
Then it lets it go, and the next question pays for loading it again. The first
question I asked the hosted site after a quiet spell took 41 seconds to come
back as "no answer".

So the page asks for the model as soon as it opens, in the background, and the
server passes that on at most once a minute. A visitor who reads the page for
a moment then finds the model in memory. When it is still loading as the
question arrives, the page says that instead of "reading the passages".

I did not keep the model in memory all day with a timer. The server is shared,
the model takes 10 GB of memory, and most hours nobody visits.

Cost: a page that is opened and closed again still loads the model for 15
minutes. And a question sent in the first seconds waits as long as before.

## 21. A question for trials is answered by the database, not by the model

My own test of 30 questions showed it: "which trials" questions were the
weakest part. The model read six passages, so a list of 12 trials came out as
two, and the answer did not say that there were more.

Now rules decide whether a question asks for trials and which words say what
it is about (`app/lists.py`). The database then gives every trial that passes
the filters and has these words in its title, conditions or treatments. That
list is the answer. It needs no model, so it is on the page at once. The model
reads the first six trials on it and only says what they test.

What makes the list more than a word search:

- Words are compared by their stem, and short tables hold other names:
  "carcinoma" for "cancer", "hypertension" for "high blood pressure". A wide
  word also finds its kinds: "cancer" finds myeloma, but "myeloma" does not
  find every cancer. Portal hypertension is another illness than high blood
  pressure, so it does not count.
- A title is cut at "without". "Obesity without type 2 diabetes" is not about
  diabetes. The registry's own search lists such trials, mine does not.
- Postgres reads "Balcinrenone/dapagliflozin" and "BMS-986454" in its own way
  and would miss both drugs. Both signs become spaces first.
- A word that no trial has is reported. "No trial in this copy has Ebola in
  its title, conditions or treatments" is an exact answer, and it is never
  turned into a list of something else.
- Words about age and sex do not shorten the list, because a record holds them
  in other fields. The page says that they were not used, and the model is
  asked to read for them.

For any other question the same look-up tells how many trials are about the
topic, and the page says how many of them the answer did not read.

Cost: the rules only know the names I wrote down. A trial that calls the
illness something else is missed. So the page shows which words it used, and
lists trials that are only close in meaning in a group of their own. It also
counts a trial too many now and then: "lung cancer" finds one about another
tumour that uses a pulmonary function test.

## What trying real questions changed

- The threshold got its two exceptions (point 10), after a comparison of two
  named trials was wrongly stopped as "nothing found".
- The model opened one answer with a line that had no source, and copied long
  lists until it ran into the length limit in the middle of a sentence. The
  code checks caught both. The rules now say: no opening or closing line, and
  at most five sentences.
- The refusal to give advice became an agreed word (point 13).
- The context size (point 19).
- Waking the model when the page opens (point 20).
- The full list from the database (point 21).

## What I would do next

- The two misses of my 30 questions that are about one trial: put the planned
  number of people into the text the model reads, and when a question names one
  trial, read that trial first.
- Age and sex as filters. They are in the data; the rules do not read them yet.
- A word search that weighs rare words more than common ones (BM25).
- A second, stricter check of each sentence against its passage, by a model
  whose only job is to say "supported" or "not supported".
- More data, and then a vector index and a look at how the search holds up.
- A nightly refresh of the snapshot.
