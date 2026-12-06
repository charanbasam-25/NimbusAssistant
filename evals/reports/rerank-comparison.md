# Retrieval reranker comparison · 2026-12-05

## Verdict

**Keep BGE-M3 dense retrieval as the baseline. Keep hybrid RRF + BGE reranking available for offline comparison.** On the 18 assistant-reviewed questions, reranking dense alone changes MRR from 0.7444 to 0.7315 at unchanged recall. Hybrid + BGE reaches 0.7778 at the same 0.9444 recall as dense, meeting the numerical gate for an optional experiment. Its median second-stage time of 12.59 seconds on this machine exceeds the project's six-second p95 target for an entire query. No answer model was called in this experiment.

The hybrid + BGE advantage over dense is sensitive to case selection. Four first-gold ranks improved, four worsened and ten stayed the same. Omitting either the fetch-helper or shared-state question alone reverses the sign of the average MRR difference. On the 15 synthetic questions, both BGE configurations reach 0.9000 MRR, above dense at 0.8556 but below hybrid alone at 0.9667. Keep measuring the promising hybrid variant on fresh questions before considering a default change.

### Questions where BGE helped or hurt

- **Dense → dense + BGE, assistant set.** First relevant page improved for Fragment keys (2 → 1), fetch-helper dependencies (5 → 1), nested state (2 → 1) and shared state across branches (5 → 1). It worsened for array mutation (1 → 3), prop forwarding (1 → 2), adjacent form elements (1 → 2), scrolling to a message (1 → 2) and list refs (1 → 3). No question gained or lost a gold page inside five. The row-count page rose from 9 to 6 and still missed the prompt.
- **Hybrid → hybrid + BGE, assistant set.** Shared state moved from 7 to 1. Focus on mount gained its second gold page (6 → 1) and adjacent JSX gained its second (7 → 5). Row count lost its one retrieved gold page (2 → 9). Mean recall rose from 0.8611 to 0.9444. These changes use hybrid's own starting candidates.
- **Dense → hybrid + BGE, assistant set.** Fragment keys (2 → 1), nested state (2 → 1), fetch-helper dependencies (5 → 1) and shared state (5 → 1) improved first-gold rank. Timer state (2 → 3), adjacent JSX (1 → 3), chat scrolling (1 → 2) and list refs (1 → 3) worsened. This comparison changes candidate generation as well as reranking.
- **Synthetic set.** Dense + BGE improved passing props (2 → 1) and two queued-update queries (3 → 2 and 2 → 1), and dropped state snapshot (1 → 2). Against hybrid alone, BGE improved passing props (2 → 1), but dropped state snapshot, lifting state and incrementing three times (each 1 → 2). All 15 still had the gold page in the top five.

### Passage spot-check and labels to review

Replayed hybrid + BGE for six changed cases. All six reproduced the five reported page paths in order. Inspected the selected text and compared the three original evidence gaps against the manually verified passages.

- **Focus on mount:** the first selected chunk was the previously verified “Focus a field on mount” example, including the mount Effect. This was a useful gain even though the first gold page was rank 1 for both dense and hybrid + BGE.
- **Fetch helper:** the first-ranked gold page supplied “Is your Effect doing several unrelated things?” Its example fetches dependent on a country value. The previously verified example that defines the helper inside the Effect was absent. The rise from page rank 5 to 1 overstates the evidence gain.
- **Coordinate branches:** the first passage showed synced inputs and lifting state. **Label review:** the fifth passage, `index.md` under “Sharing data between components,” also moves independent button state to their parent. Check whether this alternative should receive relevance credit.
- **Adjacent JSX:** the first passage from `tutorial-tic-tac-toe.md` explicitly addresses the adjacent-element error with a Fragment, and the following passages explain conditional rendering. **Label review:** consider credit for the tutorial as a supporting page alongside the existing conditional-rendering and JSX labels. A lower first-gold rank here can still supply useful evidence.
- **Dynamic list refs:** the gold page at rank 3 supplied general DOM-ref practices. None of the five selected chunks demonstrated the callback-ref collection for a changing list.
- **Row count:** the five selected passages covered rendering behavior and conditionals. None supplied the verified keyed loop driven by a numeric count.

All comparisons use the original dataset files. These label-review suggestions had no effect on scoring.

## Results

All runs ranked up to 20 access-scoped candidate chunks and selected the best passage on each of the first five distinct pages. Scores use the existing page labels. RRF uses reciprocal ranks with constant 60 over the top 20 from each retriever, retaining 20 fused candidates. The 15 synthetic retrieval questions and 51 synthetic access cases are separate sets.

| Set | Ranking | MRR@5 | nDCG@5 | Recall@5 | Rerank p50 (s) | Rerank p95 (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Assistant | [Dense](rerank-dense-assistant.json) | 0.7444 | 0.7777 | 0.9444 | 0.00 | 0.00 |
| Assistant | [Dense + BGE](rerank-bge-dense-assistant.json) | 0.7315 | 0.7815 | 0.9444 | 11.18 | 13.49 |
| Assistant | [Hybrid RRF](rerank-hybrid-assistant.json) | 0.7426 | 0.7368 | 0.8611 | 0.00 | 0.00 |
| Assistant | [Hybrid RRF + BGE](rerank-bge-hybrid-assistant.json) | 0.7778 | 0.8181 | 0.9444 | 12.59 | 15.80 |
| Assistant | [Dense + MiniLM](rerank-minilm-dense-assistant.json) | 0.6380 | 0.7215 | 0.9722 | 2.47 | 3.96 |
| Synthetic | [Dense](rerank-dense-synthetic.json) | 0.8556 | 0.8929 | 1.0000 | 0.00 | 0.00 |
| Synthetic | [Dense + BGE](rerank-bge-dense-synthetic.json) | 0.9000 | 0.9262 | 1.0000 | 12.74 | 15.13 |
| Synthetic | [Hybrid RRF](rerank-hybrid-synthetic.json) | 0.9667 | 0.9754 | 1.0000 | 0.00 | 0.00 |
| Synthetic | [Hybrid RRF + BGE](rerank-bge-hybrid-synthetic.json) | 0.9000 | 0.9262 | 1.0000 | 11.83 | 14.95 |
| Synthetic | [Dense + MiniLM](rerank-minilm-dense-synthetic.json) | 0.9000 | 0.9262 | 1.0000 | 2.96 | 4.39 |

The p50 and p95 are across questions on this Apple M4 with 16 GiB RAM, CPU only, four threads and pair batches of two. Times include tokenization and scoring. Retrieval and model loading are excluded. Zero indicates no second stage. Each JSON records per-question milliseconds.

The original published dense recall of 1.0 and hybrid recall of 0.833 used an earlier label set. On the current labels, the aligned dense baseline is 0.9444 and hybrid is 0.8611. The previous MiniLM study selected raw chunks. This experiment reran it with the shared page selector, heading and content as input, and full coverage of long pairs. [Earlier row-count label diagnosis](react-answers-25.md#row-count-passage-diagnosis)

The comparison used Python 3.12.12, sentence-transformers 5.1.2, transformers 4.57.6 and torch 2.15.0. Runs were sequential with OMP_NUM_THREADS=4, VECLIB_MAXIMUM_THREADS=4 and TOKENIZERS_PARALLELISM=false, using cached revisions offline. The reports include model digests or revisions. [Reproduction instructions](../README.md#optional-cross-encoder-comparison)

## Per-question gold ranks

Ranks are one-based among distinct candidate pages. Multiple values follow the gold-page order shown in brackets. A dash means the page was absent from the candidate pool. Ranks above five are outside the answer prompt. Compare a reranked column to its own first-stage column. The JSON reports also key every rank by source path.

### Assistant

| Question | Dense | + BGE | + MiniLM | Hybrid | + BGE |
| --- | ---: | ---: | ---: | ---: | ---: |
| [73456759](https://stackoverflow.com/q/73456759) · After a click updates state, why does a timer started by that click still log the earlier value seconds later? | 2 | 2 | 4 | 5 | 3 |
| [68887710](https://stackoverflow.com/q/68887710) · Why does changing one element of my state array and passing the array to the setter leave the screen unchanged? | 1 | 3 | 1 | 1 | 1 |
| [71802544](https://stackoverflow.com/q/71802544) · Why do I get a missing-key warning when each label inside a fragment returned by map already has a key? | 2 | 1 | 1 | 1 | 1 |
| [73931643](https://stackoverflow.com/q/73931643) · Why might an Effect with an empty dependency array log twice when I refresh my React app during development, and how should I handle it? | 2 | 2 | 2 | 2 | 2 |
| [22876978](https://stackoverflow.com/q/22876978) · How can JSX render a component repeatedly for a given row count? [keeping-components-pure, manipulating-the-dom-with-refs] | 9, – | 6, – | 5, – | 2, – | 9, – |
| [31048953](https://stackoverflow.com/q/31048953) · What does spreading props into a component’s opening tag do? | 1 | 2 | 1 | 1 | 1 |
| [28889826](https://stackoverflow.com/q/28889826) · Where should I focus an input after React has rendered its DOM node? [synchronizing-with-effects, manipulating-the-dom-with-refs] | 5, 1 | 1, 3 | 4, 2 | 6, 1 | 1, 3 |
| [29810914](https://stackoverflow.com/q/29810914) · How can a click handler receive the current column from map instead of just receiving the click event? | 1 | 1 | 1 | 1 | 1 |
| [55840294](https://stackoverflow.com/q/55840294) · How can I satisfy the Effect dependency check for a fetch helper without triggering a request loop? | 5 | 1 | 3 | 3 | 1 |
| [43040721](https://stackoverflow.com/q/43040721) · How do I update a nested flag in React state without overwriting the surrounding object? | 2 | 1 | 3 | 1 | 1 |
| [35537229](https://stackoverflow.com/q/35537229) · How can one component update what a component in another branch displays without Redux? | 5 | 1 | 3 | 7 | 1 |
| [31284169](https://stackoverflow.com/q/31284169) · How can I conditionally show several adjacent form elements in JSX? [conditional-rendering, writing-markup-with-jsx] | 1, 5 | 2, 5 | 2, 4 | 1, 7 | 3, 5 |
| [43441856](https://stackoverflow.com/q/43441856) · How can I scroll a chat list back to a particular message after loading older messages? | 1 | 2 | 5 | 3 | 2 |
| [56871384](https://stackoverflow.com/q/56871384) · When should a React TypeScript project use a .tsx file instead of .ts? | 1 | 1 | 1 | 1 | 1 |
| [53650468](https://stackoverflow.com/q/53650468) · How do I give useState an explicit object type without separately declaring the state variable and setter? | 1 | 1 | 1 | 1 | 1 |
| [33846682](https://stackoverflow.com/q/33846682) · Why does my delete handler run during rendering when I pass the current item to onClick? | 1 | 1 | 1 | 1 | 1 |
| [54633690](https://stackoverflow.com/q/54633690) · How can I track DOM refs for a changing array of elements rendered by a component? | 1 | 3 | 3 | 2 | 3 |
| [36326612](https://stackoverflow.com/q/36326612) · How can I remove an item from an array in React state without leaving an empty slot? | 1 | 1 | 1 | 1 | 1 |

### Synthetic

| Question | Dense | + BGE | + MiniLM | Hybrid | + BGE |
| --- | ---: | ---: | ---: | ---: | ---: |
| state snapshot | 1 | 2 | 1 | 1 | 2 |
| lifting state up | 2 | 2 | 1 | 1 | 2 |
| conditional rendering JSX | 1 | 1 | 2 | 1 | 1 |
| passing props children | 2 | 1 | 2 | 2 | 1 |
| context provider | 1 | 1 | 1 | 1 | 1 |
| effect cleanup | 1 | 1 | 1 | 1 | 1 |
| Fragment key person | 1 | 1 | 1 | 1 | 1 |
| How can I give a fragment in a list a key? | 1 | 1 | 1 | 1 | 1 |
| Show a list item with multiple sibling nodes. | 1 | 1 | 1 | 1 | 1 |
| artists filter id | 1 | 1 | 1 | 1 | 1 |
| How do I remove an artist from an array in state? | 1 | 1 | 1 | 1 | 1 |
| Show a delete button that filters a list. | 1 | 1 | 2 | 1 | 1 |
| setNumber updater counter | 1 | 1 | 1 | 1 | 1 |
| How do I increment three times in one click? | 3 | 2 | 1 | 1 | 2 |
| How can I queue multiple updates to the same state variable? | 2 | 1 | 1 | 1 | 1 |

## Access and input length

- [Dense + BGE access checks](rerank-bge-dense-access.json) found 0 leaks in 51 cases across guest, R1 and R2. Expected-page recall across the candidates was 1.0000.
- [Hybrid + BGE access checks](rerank-bge-hybrid-access.json) found 0 leaks in 51 cases across guest, R1 and R2. Expected-page recall across the candidates was 1.0000.
- [Dense + MiniLM access checks](rerank-minilm-dense-access.json) found 0 leaks in 51 cases across guest, R1 and R2. Expected-page recall across the candidates was 1.0000.
- Dense + BGE used `BAAI/bge-reranker-v2-m3` at `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` (torch.float32). Context 8192, longest pair 834 tokens. 0 query–chunk pairs required overflow windows across the three suites. All windows were scored.
- Hybrid RRF + BGE used `BAAI/bge-reranker-v2-m3` at `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` (torch.float32). Context 8192, longest pair 834 tokens. 0 query–chunk pairs required overflow windows across the three suites. All windows were scored.
- Dense + MiniLM used `cross-encoder/ms-marco-MiniLM-L-6-v2` at `233902d25c440f23af6f7d6e94d2946bac0bee0a` (torch.float64). Context 512, longest pair 783 tokens. 454 query–chunk pairs required overflow windows across the three suites. All windows were scored.

This is a small sample of 18 assistant-reviewed questions. One full question contributes about 5.6 percentage points of mean recall. For a question with two gold pages, gaining or losing just one contributes about 2.8 points. Page-level retrieval metrics do not establish answer quality.
