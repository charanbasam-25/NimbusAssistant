# React answer baseline · 2026-12-02

Run `apps/api/.venv/bin/python evals/run_v0.py --ranker vector --reviewed-suite`
with local llama3.2:latest, prompt v0.1 and full passages. The run generated
one response per distinct guest question. Local trace ID: 6108e871325942468bad80bd1345f13a.
Labels and answer judgments are assistant-reviewed. Four of the answerable
questions were used in earlier prompt experiments.

Of 18 answerable questions, 10 received an abstention and 8 a substantive
answer. Four substantive answers contained numbered citations. For each,
the cited passage supports the main advice. Two of those four omit an
implementation detail called for in the review notes. The other four
substantive responses had no numbered citation.

| Question ID suffix | Substantive answer review |
| --- | --- |
| 68887710 | Correctly recommends passing a new array. Passage 5 supports the fix. |
| 73931643 | Partial. Explains the development check but omits Strict Mode and cleanup guidance. Uncited. |
| 31048953 | Incorrect. Reverses which component receives the forwarded props. Uncited. |
| 28889826 | Partial. Passage 2 supports calling focus through a ref. The answer omits when to do so after commit. |
| 55840294 | Incorrect. Places a variable scoped inside the Effect in its dependency array. Uncited. |
| 31284169 | Partial. Illustrates a conditional expression inside one element and misses how to group adjacent elements. Uncited. |
| 56871384 | Correct. Passage 1 explicitly requires .tsx for files containing JSX. |
| 36326612 | Partial. Passage 2 supports filter. The answer omits passing the resulting array to the setter. |

Answerable abstentions: 73456759, 71802544, 22876978, 29810914, 43040721,
35537229, 43441856, 53650468, 33846682, 54633690.

All seven questions labeled outside the pinned docs received semantic
abstentions. Five matched the prescribed sentence exactly. Two (63124161 and
64625050) added question-specific wording. Strict success, requiring a
complete, correct and supported answer, was 2/18 on answerable questions.

## Evidence audit of the ten answerable abstentions

Assistant inspection of the five numbered passages in each saved prompt.
“Direct” means the passages explain the requested behavior or show the relevant
operation. “Transferable” means the documented example supports an answer after
adapting it to the question. Passage numbers refer to that question's trace.

| Question | Evidence | What was available to the generator |
| --- | --- | --- |
| 73456759 · delayed timer | Direct, 4 | State is fixed for a render, including inside an asynchronous click handler. |
| 71802544 · Fragment keys | Direct, 2 and 3 | The direct child of map needs the key. The example places it on an explicit Fragment. |
| 22876978 · render N rows | Insufficient | The passages discuss conditional rendering, props and snapshots. They omit constructing a keyed list of the requested length. |
| 29810914 · pass the current column | Transferable, 1 and 4 | An inline click callback and a handler that calls a function with a captured message illustrate how to pass the current column. |
| 43040721 · nested state flag | Direct, 2 | Nested spreads copy both object levels before replacing one field. |
| 35537229 · coordinate two branches | Transferable, 1 | The parent owns the state and the child receives a value and change callback. The answer needs to apply this to the branches' common parent. |
| 43441856 · scroll to a chat message | Transferable, 1 and 3 | The carousel looks up a mounted node in a ref map and calls scrollIntoView. The chat answer must adapt this to the message after loading. |
| 53650468 · type an object in useState | Direct, 1 | The example uses useState<RequestState> with an object initializer. |
| 33846682 · delete during render | Direct, 1 and 2 | The first passage explains immediate calls during render. The second shows onClick passing a callback that captures the item. |
| 54633690 · dynamic list refs | Direct, 1 and 5 | The examples show a callback ref registering and cleaning up nodes in an item-keyed map. |

Six prompts contained direct evidence, three contained an applicable example,
and one lacked the needed list-rendering guidance. These judgments describe
the text supplied by the runner. They do not establish why the model declined
or whether its runtime truncated any individual prompt.

## Paired replay on the six direct-evidence cases

Replayed the saved questions through local llama3.2:latest with the original
v0.1 prompt, temperature 0 and a 240-token output cap. Each pair used the full
five passages first, then only the passage numbers marked direct above,
preserving their original text and numbers. Trace: dd4e11600cf54db39b8903a782b5f045.

All six full prompts again produced abstentions. Ollama reported 1,505–3,107
input tokens for those prompts and 550–1,055 for the selected passages.
With the selected evidence the nested-state answer demonstrated copying both
levels but omitted its citation. The typed-useState answer gave the correct
generic example but cited [2] when only [1] was supplied. The other four still
abstained. Neither variant produced a fully supported, correctly cited answer
on these six. Selection was manual and the sample was chosen specifically
from previous failures. These results diagnose that subset only.

Replaying the citation-number check on the 25 saved answers yielded four with
valid numbers, 13 exact abstentions and eight with missing citations. Of the
eight, four were substantive answers and four were paraphrased abstentions.
On the selected-evidence replay it caught the missing citation for nested
state and the unavailable [2] for typed useState. The guest CLI withholds
flagged answers. Private traces retain the masked model output and check status
for review. Valid numbers alone do not establish support for a claim.

After adding recognition of abstentions that restate the user's question, a
replay of the same saved answers classified 17 abstentions, four answers with
valid passage numbers and four missing citations. The CLI displays a standard
abstention message for the recognized forms. The model outputs and their
answer-quality grades are unchanged.

### Row-count passage diagnosis

For question 22876978, exact BGE-M3 ranking across 1,139 guest-visible chunks
placed a worked keyed list example at rank 7 and the introductory passage on
mapping arrays into JSX at rank 139. The normal answer prompt takes five
chunks. A local replay using one chunk per distinct page selected original
ranks 1, 2, 3, 5 and 7. Passage 5 then demonstrated mapping existing data to
keyed JSX. It did not show constructing rows from a numeric count, and Llama
again abstained. This single replay shows that candidate selection can recover
part of the evidence; it does not establish a benefit from re-chunking.

Follow-up source audit: the pinned Keeping Components Pure guide loops to 12,
pushes keyed Cup components and returns the array. The refs guide also builds
data from catCount and renders keyed list items. Candidate 6 now labels these
two pages as direct sources. The former Rendering Lists label covered only the
mapping step. The indexed Cup loop ranked 392nd under BGE-M3 for the original
question, outside the 20 candidates. The answerability and answer grades stand.

Rescoring the saved 18-question rankings against this corrected label gives
page Recall@5 of 94.44% for BGE-M3, 86.11% for hybrid, 75.00% for OR,
72.22% for BM25 and 2.78% for AND. The original JSON runs reflect the labels
at run time. This is a label correction, with no change to model or rankings.

In a follow-up experiment, local llama3.2 rewrote each of the 18 questions
before BGE-M3 retrieval. Each raw rewrite is recorded in
[the benchmark report](vector-rewrite-assistant.json). The 20-candidate budget
and corrected labels were the same. Recall@5 fell from 94.44% to 72.22%.
For row count, the model returned URL-style search text with plus signs and
essentially repeated the original wording. The indexed Cup loop ranked 594th,
down from 392nd. Use the original question for the answer pilot. This run
evaluates raw rewrites from this particular prompt and model.

## Evidence audit of the eight substantive answers

The passage numbers below refer to the original five-passage prompts. Evidence
grades use the same criteria as the abstention audit above.

| Question | Evidence | What the passages support |
| --- | --- | --- |
| 68887710 · change an array item | Direct, 1 and 4 | Create a new array and pass it to the state setter. The answer gave this fix. |
| 73931643 · Effect logs twice | Direct, 1 and 5 | Passage 5 names Strict Mode and explains cleanup between development connections. The answer omitted both details. |
| 31048953 · spread props | Direct, 1 | The parent passes its props to the child in the Avatar example. The answer reversed that direction. |
| 28889826 · focus after render | Insufficient for timing | Passages 1, 2 and 5 show focus in a click handler. The expected answer concerns focus when the input appears. The pinned Synchronizing with Effects guide shows the mount Effect at line 1079. |
| 55840294 · fetch helper dependencies | Insufficient for helper identity | Passage 2 actually shows an Effect-local helper, though it explains stale responses rather than helper identity (see the later three-case review). Explicit guidance is in Removing Effect Dependencies, “Move dynamic objects and functions inside your Effect,” at line 932. |
| 31284169 · conditional form elements | Transferable, 3 | The passage shows how to conditionally render one JSX expression and how a parent groups siblings. Combining those examples gives a wrapper around the form elements. The explicit single-root and Fragment guidance is in Writing Markup with JSX at line 135. |
| 56871384 · .tsx extension | Direct, 1 | The passage states the extension rule for JSX. The answer gave the rule and cited it. |
| 36326612 · remove an array item | Direct, 2 | The example passes the filtered array to the setter. The answer stopped after filtering. |

Across the 18 answerable prompts, 11 had direct evidence, four had transferable
examples and three lacked a needed fact. Only two of the 11 direct-evidence
prompts yielded complete, correctly cited answers. Of the other nine, six
received abstentions, two received partial answers and one received a wrong
answer. These are assistant judgments on this saved run.

Next experiment: replay the 11 direct-evidence prompts with the same passages,
ordering and local model. Change only the instruction: select a supporting
sentence or code line, then use it to answer each part with a numbered citation.
Compare complete, correctly cited answers against 2/11 and replay the seven
out-of-scope controls to check whether they still abstain. Score the answers
against the same review notes, including the direction of prop forwarding and
whether the filtered array reaches the setter.

## Replay with a supporting-line instruction

Local trace `7cafe2aacb074b2ea89817d867d446b3` covers the 11 direct-evidence
questions and all seven out-of-scope controls. Each replay used the baseline
question and five numbered passages in their original order, llama3.2:latest,
temperature 0 and a 240-token output cap. The sole prompt change was this
addition to the v0.1 system message:

> Before answering, identify the sentence or code line in the passages that supports each part of the question. Use that evidence to answer every supported part in your own words, citing the passage number for each claim.

On assistant review, complete, correct and supported answers fell from 2/11 to
1/11. The .tsx answer passed again. The array-update answer gave the correct
new-array fix but incorrectly said the old array's elements had not been
updated, contradicting the question's in-place mutation. It lost its pass.

The Fragment answer quoted the list-key rule without identifying the outer
Fragment. The Effect answer omitted Strict Mode. The props answer echoed the
input. The nested-state example copied both levels correctly but lacked a
citation. The delete-handler answer offered related, uncited callback advice.
The array-removal answer explained filtering but omitted the setter. The timer,
typed-useState and dynamic-ref answers abstained.

Six of seven controls abstained on semantic review, down from seven. The
ReactNode wrapper answer recommended ReactElement and cited passages that did
not establish the diagnosis or fix. Its passage numbers passed the CLI check.

Keep v0.1 for the guest CLI. The next model comparison can reuse the same
18 inputs and v0.1 with local Phi-3, extending its previous four-case pilot.
Score citation support and abstentions manually alongside the number check.

## Hosted model comparison

On 2026-12-02 we selected OpenAI GPT-4.1 (`gpt-4.1-2025-04-14`) for the
planned 18-case comparison. The first request, for question 73456759, used
the five original passages, prompt v0.1, temperature 0 and a 240-token output
cap. OpenAI returned HTTP 429, type `insufficient_quota`, code
`credit_balance_exhausted`. The runner stopped after one attempt. No answers
or usage counts were returned, so quality and completion latency are unmeasured.

### Successful GPT-4.1 replay

The retry with the current Nimbus key completed all 18 requests. Local trace
`react-openai-gpt41-v01.jsonl` records the model, baseline trace ID, answer,
usage and request latency per question. The replay used the same v0.1 prompt
and five ordered passages as the Llama baseline.

On assistant review GPT-4.1 gave 10/11 complete, supported answers on the
direct-evidence set, compared with 2/11 for Llama. The ten passes were array
updates (68887710), Fragment keys (71802544), development Effect cleanup
(73931643), prop forwarding (31048953), nested state (43040721), TSX files
(56871384), typed useState (53650468), click handlers (33846682), list refs
(54633690) and array removal (36326612). The timer answer (73456759)
correctly explained the render snapshot but added unsupported advice about
using Effect dependencies to read the latest state from an already scheduled
click timer. That extra claim cost it a strict pass.

Six of seven controls received the prescribed abstention, compared with
seven for Llama. On the ReactNode wrapper question (53688899), the model cited
a passage describing children types and proposed changing the type to
ReactElement. The passage does not establish the cause or fix for the reported
type-checking failure.

The API reported 44,948 input and 1,388 output tokens across 18 completions.
Median client-observed API latency was 1.54 seconds, excluding retrieval.
All responses finished normally. This subset was selected for direct evidence
and out-of-scope controls. The seven answerable cases with indirect or missing
evidence still need evaluation.

### GPT-4.1 on the remaining seven questions

Replayed the seven previously untested answerable questions with the same
GPT-4.1 snapshot, original question, five ordered passages, v0.1 prompt,
temperature 0 and 240-token cap. The local trace is
`react-openai-gpt41-remaining-v01.jsonl`. Assistant review checked whether
the response answered the question fully and its citations supported the
implementation it recommended. Llama had zero strict passes on these seven.

| Question | Evidence in prompt | GPT-4.1 grade and reason |
| --- | --- | --- |
| 29810914 · current column | Adaptable | Pass. The inline callback passes the captured column on click, applying the pattern in passages 1 and 2. |
| 35537229 · state across branches | Adaptable | Pass. The common parent owns state and supplies a change callback, applying the controlled-child pattern in passages 1 and 2. |
| 43441856 · scroll to message | Adaptable | Pass. Passages 1 and 3 support looking up the mounted target node by item and calling scrollIntoView. |
| 31284169 · adjacent form elements | Adaptable | Partial. The conditional Fragment examples are valid React. The cited passages show conditions and parent elements, but none documents the Fragment shorthand used in every example. |
| 22876978 · render N rows | Missing a needed fact | Abstained appropriately given these passages. The answerable question still counts as a missed answer. |
| 28889826 · focus on mount | Missing a needed fact | Partial. The cited passages support focusing through a ref. The response omits where to run the call when the input appears. |
| 55840294 · fetch helper | Missing a needed fact | Incorrect. Ignoring stale responses handles a race. It does not stabilize a helper dependency or prevent the request loop. The output hit the cap and ended mid-citation. |

GPT-4.1 passed 3/4 questions with adaptable examples and 0/3 missing a fact.
The seven requests used 15,788 input and 756 output tokens, with median API
latency of 1.84 seconds. Combined with the earlier replay, the complete
25-question suite yielded 13/18 complete, supported answers and 6/7 appropriate
out-of-scope abstentions. The corresponding Llama baseline was 2/18 and 7/7.
All labels and grades are assistant-reviewed.

Next experiment: rerun the three missing-evidence questions with the pinned
passage identified in the source audit replacing the lowest-ranked passage.
Keep GPT-4.1 and the prompt fixed. This tests whether supplying the missing
fact repairs the answer before changing the retrieval algorithm.

### Replacing the fifth passage for the three retrieval misses

Kept the first four passages, question, v0.1 prompt, GPT-4.1 snapshot,
temperature and 240-token limit fixed. Replaced passage 5 with a manually
selected chunk rebuilt from the pinned React source using the ingestion
pipeline. Local trace `react-openai-gpt41-pinned-fifth-v01.jsonl` records the
replacement text, source ordinal, displaced chunk ID and answer for each case.

- **Row count (22876978), abstention → pass.** Keeping Components Pure,
  chunk 7 (zero-based), shows the count-bounded loop. The answer builds and
  returns an array of keyed components and cites passage 5.
- **Focus on mount (28889826), partial → pass.** Synchronizing with Effects,
  chunk 36, shows where to call focus. The answer puts the ref call inside a
  mount Effect and cites passage 5.
- **Fetch helper (55840294), incorrect → partial.** Removing Effect
  Dependencies, chunk 27, puts the helper definition inside the Effect.
  The answer correctly recommends this and cites passage 5. Its sample still
  calls an externally scoped helper and lists only params as a dependency.
  Following that example with a render-scoped helper leaves the original
  dependency problem unresolved.

Strict passes rose from 0/3 to 2/3 on assistant review. All three responses
finished within the cap and used 6,484 total tokens together. This was manual
evidence selection. The measured automatic-retrieval baseline remains 13/18.
Next, measure where the focus and fetch-helper chunks rank under the original
queries, alongside the known row-count rank of 392. Those ranks will distinguish
cases a top-20 reranker could reach from cases requiring better candidate retrieval.

### Exact ranks of the three missing passages

Used each original guest question with the baseline BGE-M3 model digest and
exact cosine search across 1,139 guest-visible chunks. Each query reproduced
the five saved chunk IDs in order. Matched the target by both source path and
the complete text used as passage 5 in the manual replay. Ranks are one-based.

| Question | Exact passage rank | First chunk from the same page |
| --- | ---: | ---: |
| Focus on mount (28889826) | 14 | 14 |
| Fetch-helper dependencies (55840294) | 19 | 9 |
| Render N rows (22876978) | 392 | 17 |

The answer prompt uses five chunks. A reranker choosing five from the existing
20 candidates could promote the verified focus and fetch-helper examples.
For row count, a different chunk from Keeping Components Pure was already in
the top 20. Testing retrieval within candidate pages could recover the keyed
loop without sending hundreds of passages to the answer model. These are
rank measurements. The automatic answer score is still 13/18.

### Offline cross-encoder reranking

Reproduced the original BGE-M3 top five chunk IDs for all 18 answerable
questions. Scored each of the same 20 guest-visible candidates with the local
`cross-encoder/ms-marco-MiniLM-L-6-v2` model. Its input was the original
question paired with the source path, heading and passage text, truncated on
the passage side to fit 512 tokens. Candidates were sorted by descending logit,
with dense order breaking ties. The initial CPU run produced nonfinite scores.
The recorded run used float64 and eager attention and checked that all scores
were finite and varied within each question. [Per-question ranks, selected
chunk IDs and model revision](react-cross-encoder-18.json)

The verified focus example rose from 14th to 7th. The fetch-helper example
stayed 19th. Neither entered the top five. Of the 18 questions, 15 originally
had at least one previously identified supporting passage in the top five,
versus 10 after reranking. The five that lost all their marked passages were
the delayed timer, passing the current column, coordinating two branches,
grouping form elements and scrolling to a chat message. Across all questions,
the top five retained 12 marked passages versus 22 originally. These counts
track the specific passages identified in the earlier audits. Other passages
may support an answer, and the reranked prompts have not been graded for
answer quality.

For the row-count question, expanded the search to all 190 guest-visible
chunks on the 10 pages represented in its top 20. The keyed-loop example
entered that pool but ranked 106th under the same cross-encoder. Keep dense
ordering as the baseline. Next inspect the newly selected top-five passages
for alternate support on the five displaced cases before spending API tokens
on answer replays.

### Alternate evidence in the five displaced cases

Reviewed the five reranked passages for each question that lost all its
previously marked passages. Numbers below are positions in the reranked
prompt. Used the original answer requirements, including the option of a
parent element for grouping adjacent JSX. This was an assistant review of
evidence availability.

- **Delayed timer (73456759), direct, passage 2.** The request-counter example explains why a delayed click handler still reads the state from the time of the click.
- **Current column (29810914), adaptable, passages 1 and 2.** A handler calls another function on click, and the movie example captures a prop in its handler. Together these support passing the current column via a closure.
- **Coordinate branches (35537229), direct, passages 2 and 4.** The synced-input example passes a common value and callback to both inputs. Passage 4 explicitly identifies the closest shared parent.
- **Adjacent form elements (31284169), adaptable, passages 1 and 5.** A conditional can select nested JSX, and the examples group sibling elements under a parent. A wrapper-based answer is supported. The cited examples do not demonstrate Fragment shorthand.
- **Scroll to a message (43441856), insufficient.** The five passages discuss chat input state, keys and reducers. They omit locating a mounted message node and scrolling it into view. The dense prompt had a ref map and a scrollIntoView example.

Four of the five have alternative support. Ten other questions retained at
least one previously marked passage. The remaining three known retrieval
misses were outside this review. The count 10/18 in the reranking experiment
measures retention of specific chunk IDs. A fresh full-suite answer score
would require model outputs. Keep dense ordering. Next check for alternate
support in the reranked top five for the three original misses before deciding
whether a reranked answer replay is warranted.

### Alternate evidence for the three original misses

Reviewed all five MiniLM-selected passages for each question against its
original answer requirements. Passage numbers below follow reranked order.

- **Row count (22876978), insufficient.** Passage 2 renders a fixed set of items and passage 5 discusses independent components. None builds a list from a numeric count or gives the repeated elements keys.
- **Focus on mount (28889826), partial.** Passages 1 and 2 call focus through a ref on click. Passage 5 explains DOM commit and contains an empty-dependency Effect that starts a clock. It does not explain that the input ref is available in a mount Effect or demonstrate focusing it there. The required timing still relies on knowledge outside the passages.
- **Fetch-helper dependencies (55840294), adaptable, passages 2 and 3.** Passage 2 defines and calls an async function inside the Effect and lists only its reactive input, userId. Passage 3 explains the dependency check and shows how an object recreated on each render can cause unnecessary reruns. Together they support adapting the helper placement and dependency list. The cleanup flag in passage 2 addresses stale responses.

Correction to the earlier fetch-helper diagnosis: passage 2 has the same chunk ID
in the dense and reranked prompts. The original prompt already showed the
implementation pattern. Reranking added the dependency explanation in passage 3.
The earlier evidence counts and controlled replay groups above reflect the
original audit; the generated answers and their grades stand.

Decision: keep dense retrieval as the baseline. One targeted GPT-4.1 replay
of the fetch-helper question is warranted to test the added explanation. Score
whether the proposed code defines the helper inside the Effect, lists the
reactive inputs and distinguishes dependency loops from stale responses. This
inspection used saved passages and made no API requests.

### Fetch-helper answer with reranked passages

Replayed question 55840294 once with the saved MiniLM top five in order,
GPT-4.1 (2025-04-14), v0.1, temperature 0 and the same 240-token cap.
The local trace is `react-openai-gpt41-reranked-fetch-v01.jsonl`. The request
used 2,815 input and 213 output tokens and finished normally in 3.82 seconds.

**Assistant grade: incorrect, as in the dense replay.** The new answer
defines a wrapper called fetchData inside the Effect, but the wrapper still
calls the outer fetchHelper. If that helper is defined during render, it
remains a reactive dependency omitted from the example's dependency list.
The answer says the ignore flag prevents request loops. The cited passages
support using the flag to discard stale responses after a request has started.
The error persisted even with a complete output and valid citation numbers.

Keep the dense baseline (13/18). Next test an instruction that asks the model to
check each proposed fix against the cause of the problem and its own example.
Use the original dense passages. Compare the five missed answerable cases under
the same strict grading, then check for regressions on the previously passing
questions and seven controls before considering a prompt change.

### GPT-4.1 answer self-check

Used the original five dense passages, model snapshot, temperature 0 and
240-token cap. Appended this instruction to v0.1:

> Before replying, check that every claim is supported by its cited passage, that each proposed fix addresses the cause of the problem, and that any code example actually implements the fix you describe. Remove unsupported advice.

The five previously missed cases were run first. The timer (73456759) passed:
it explained the render snapshot with passage 4 and omitted the previous
unsupported workaround. Row count still abstained. Focus still omitted mount
timing. The fetch helper was still called from outside the Effect and cleanup
was credited with preventing request loops. The adjacent-elements answer
recommended Fragment or array grouping without supporting citations for those
choices. Strict passes on this subset rose from 0/5 to 1/5.

Replayed the other 13 answerable questions and seven controls. Ten of the 13
retained their passes. Three regressions account for the change:

- **Development Effect (73931643).** Described cleanup but omitted the Strict Mode condition, generalizing the extra run to development overall.
- **Chat scrolling (43441856).** Gave the right general approach, then hit the output cap mid-example before providing any citations.
- **Dynamic list refs (54633690).** Described a map indexed by item ID, but the code stores the object itself as the key. Looking up the shown entries by ID would fail.

On the assistant-reviewed suite the variant scored 11/18 complete and supported
versus 13/18 for v0.1. Both correctly declined 6/7 controls; the ReactNode
wrapper still received an unsupported diagnosis. Across the 25 requests, API
usage was 61,761 input and 2,224 output tokens; median API latency was 2.05 s.
Local trace: `react-openai-gpt41-selfcheck-v01.jsonl`.

Keep v0.1 with dense retrieval. Since these 25 cases have been used repeatedly
for development, evaluate the frozen configuration on fresh questions before
estimating how well it generalizes.
