---
name: copy-substance
description: |
  Reject reader-facing text that carries no information: statements of the obvious, things true
  of every product in the category, tautologies that restate the heading or the category, table
  stakes posing as benefits, and empty adjectives. Use it whenever you write, edit, review or
  accept text that people read in this repo: landing and hero copy, headings, leads, feature cards,
  FAQ answers, button labels, empty states, UI hints, error messages, docs intros, page titles and
  meta descriptions, OG text, release notes, and copy proposed by another agent or by the human.
  Run it before the humanizer: this skill decides whether a sentence should exist at all, the
  humanizer then fixes how the survivors sound.
---

# Copy substance: every sentence tells the reader something

A reader gives a headline or a lead a few seconds. A sentence that states what they already assume
spends those seconds and teaches them to skim the rest. Readers reject such text on sight, so filler
that slips through costs a rewrite later.

A typical case, the hero lead of a file-sharing product:

> Share files with a single link. See whether each recipient opened them.

"A single link" is what link sharing is; nobody shares a file with several links. And every sharing
service shows whether a file was opened, so in a lead the second sentence says nothing either.

Then three rewrites are offered for the same slot: each opens with the category's own uses ("For
documents, photos and videos") and glues two unrelated facts into one sentence to fill the space.
Those fail the same tests. The lesson is the first rule below.

## The slot does not have to be filled

A lead, a subtitle, an intro, a card body or a tooltip exists because the layout has room for it, not
because the reader needs it. Before rewriting a failed sentence, ask whether the screen needs any
sentence there. The heading, the picture, the code sample or the button next to it often says
everything already. Deleting the text is a complete fix and usually the best one. Rewrite only when
you hold a fact that the rest of the screen does not show and the reader needs it right there.

## The tests

Run each one on every sentence, heading and label in scope. One failed test is enough to act.

1. **Negation.** Write the opposite: "shared with several links", "you cannot see whether it
   was opened". If the opposite describes no real product, or nobody would ever claim it, the original
   carries no information. Keep it only when readers really do believe the opposite (a known
   misconception), and then give the evidence.
2. **Swap.** Put a competitor's name in place of ours: the best-known alternative in the category. If the sentence stays true and still reads as the pitch, it is table stakes. Table
   stakes may live in a feature list or in docs, never in a title, an H1, a lead, the first screen or
   a meta description.
3. **What changes for the reader.** Name what the reader can now do, decide or avoid that they could
   not before reading. If you cannot name it, cut the sentence.
4. **Tautology.** The sentence restates its heading, the product category or the control it sits on:
   "File sharing for sharing files", a "Logs" section whose lead says the page has logs, "Click
   Save to save".
5. **Empty qualities.** "simple", "easy", "fast", "convenient", "reliable", "powerful", "modern", "seamless",
   "for any task", "and much more" with no number,
   condition or named comparison behind them. Either add the number or drop the word.
6. **Assumed mechanism.** A detail every reader takes for granted: "works over HTTPS", "any
   language that can send HTTP and JSON will do", "the API returns JSON".
7. **The category's own uses.** Listing what every product of the kind is for: "for documents,
   photos and videos" under the words "File sharing". The heading already implies it.
8. **Glued facts.** Two unrelated facts joined with "and", "while" or a colon so a slot gets one sentence:
   "the SDK works after a base URL change, and you can pay in euros". Each fact may be true; the
   sentence is still a list pretending to be a thought. One block, one idea.
9. **Narrating the neighbour.** Text that describes what the picture, the demo or the code sample
   beside it already shows: "the response contains the file id" next to a response that shows the id.

A real differentiator written like table stakes fails the swap test too. "You can see whether a
file was opened" sounds like every service, although here a link sent to three people becomes three
separate links with three separate histories. When the difference is real, the sentence has to show it.

## Where the bar sits

- **Highest:** titles, the H1, leads, the first screen, buttons, page titles and meta descriptions.
  Every sentence must pass all six tests.
- **Feature lists and FAQ:** table stakes are allowed when a reader would look for them in that list
  ("Custom domains"), but the body must add the specific: the records, the limit, what
  happens when it fails.
- **Docs and reference:** a sentence that answers a question a reader would actually look up stays,
  even if it is true of every API ("The response is JSON with an `id`"). Intros and section leads
  still follow the highest bar.
- **Errors and empty states:** say what happened and what to do next. "Something went wrong" fails
  the third test; "Over the limit, the API answers 429 until midnight UTC" passes.
- **Legal and consent text:** out of scope. Its wording is the lawyer's.

## What goes in its place

First consider deleting it (see "The slot does not have to be filled"). If the reader does need
something there, replace the sentence with a fact they lack and need in order to decide. Facts that
carry information:

- a number with a unit: a limit, a price, a time;
- a condition or a constraint: only this, never that, until when;
- a consequence the reader cares about: what happens when the request hangs or the limit is hit;
- a difference from a named alternative;
- an honest gap: what the product does not do yet.

Take the facts from the repo, in this order: `.agents/product-marketing.md` (Differentiation,
Objections, Business model), the code and config that define limits and plans, `AGENTS.md`, `docs/`.
Never invent figures, customers or quotes: use only the proof points the marketing context lists. If no fact
supports a replacement, cut the sentence.

Run every candidate rewrite through all the tests before anyone sees it, the way the reader will
read it: rewrites written to fill a slot fail tests 7 and 8 more often than the original did. When
you ask the human to choose, deletion is one of the options, and usually the recommended one. Never
offer only rewrites of the same slot.

Expect the sections around the text to repeat a fact: a lead sums up what the sections below detail.
That repetition is fine. Two sentences in the same block that say the same thing are not.

## How to work

1. List every sentence, heading and label in scope, with its catalog key or file and line.
2. Run the tests and mark each one: keep, cut or replace. Name the failed test. Prefer cut.
3. Draft a replacement only for the ones the reader needs, from facts. Read it again with all the
   tests: rewrites often bring back an empty adjective, the category's uses or glued facts.
4. Run the humanizer skill on what survives.
5. For translated text, settle the meaning in the English catalog (the schema) first, then write the
   other locales by the tone rules in `docs/i18n.md`.
6. Report in a table: the text, the failed test, why it fails, the proposal. A short review goes in
   the reply; a whole site or a long document goes in a file the human can read.

## Examples

| Text | Test | Verdict |
|---|---|---|
| "Share files with a single link." | Negation | Cut: nobody shares with several links. |
| "See whether each recipient opened the file." (as a lead) | Swap | Replace: show the difference, one link and one history per recipient. |
| "Works with any browser that supports HTTPS." | Assumed mechanism | Cut. |
| "For documents, photos and videos." (under "File sharing") | The category's own uses | Cut: the heading implies it. |
| "The SDK works after a base URL change, and you can pay in euros." (as a hero lead) | Glued facts | Cut: two facts, no idea; each already has its own section. |
| The whole hero lead | The slot | Deleted: the H1 says what it is, the demo shows how it works. |
| "Up to 100 files a day free, no card needed." | Passes | A number, and many services ask for a card. |
| "Over the limit, the API answers 429." | Passes | A condition and a consequence. |
| "If the storage backend does not answer in time, the upload is retried once and then marked failed, never duplicated." | Passes | Rare behaviour, and it matters to anyone who uploads in bulk. |
