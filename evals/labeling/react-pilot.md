# Learn React · first review batch

Review scope: English Learn React pages at [snapshot 15653c0f](https://github.com/reactjs/react.dev/tree/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn). Each question below is paraphrased from its linked post.

For each row, compare the paraphrase with the original question. Then check whether the linked passage answers it. Confirm or suggest a correction by candidate number.

### Candidate 1 — State in a timer

After a click updates state, why does a timer started by that click still log the earlier value seconds later?

[Original question by gaming123](https://stackoverflow.com/q/73456759)

**Proposed answerable.** The timer uses the handler from the render that scheduled it. That render sees a fixed state value even if another render happens before the timer runs.

[Read the docs](https://react.dev/learn/state-as-a-snapshot) · [Exact passage in the pinned source](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/state-as-a-snapshot.md#L228)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "73456759", "source_url": "https://stackoverflow.com/q/73456759", "license": "CC BY-SA 4.0", "query": "After a click updates state, why does a timer started by that click still log the earlier value seconds later?", "answerable": true, "relevant_source_paths": ["state-as-a-snapshot.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from gaming123: https://stackoverflow.com/q/73456759. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 2 — Updating one array item

Why does changing one element of my state array and passing the array to the setter leave the screen unchanged?

[Original question by Minseo Lee](https://stackoverflow.com/q/68887710)

**Proposed answerable.** Assigning the array to another variable keeps the same array reference. Create a new array, replacing the changed element, and pass it to the setter.

[Read the docs](https://react.dev/learn/updating-arrays-in-state) · [Exact passage in the pinned source](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/updating-arrays-in-state.md#L281)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "68887710", "source_url": "https://stackoverflow.com/q/68887710", "license": "CC BY-SA 4.0", "query": "Why does changing one element of my state array and passing the array to the setter leave the screen unchanged?", "answerable": true, "relevant_source_paths": ["updating-arrays-in-state.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from Minseo Lee: https://stackoverflow.com/q/68887710. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 3 — Keys on fragments

Why do I get a missing-key warning when each label inside a fragment returned by map already has a key?

[Original question by n179911a](https://stackoverflow.com/q/71802544)

**Proposed answerable.** The list item is the outer fragment. Put a stable key on an explicit Fragment, or return the keyed label directly if the wrapper is unnecessary.

[Read the docs](https://react.dev/learn/rendering-lists) · [Exact passage in the pinned source](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/rendering-lists.md#L383)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "71802544", "source_url": "https://stackoverflow.com/q/71802544", "license": "CC BY-SA 4.0", "query": "Why do I get a missing-key warning when each label inside a fragment returned by map already has a key?", "answerable": true, "relevant_source_paths": ["rendering-lists.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from n179911a: https://stackoverflow.com/q/71802544. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 4 — An Effect runs twice

Why might an Effect with an empty dependency array log twice when I refresh my React app during development, and how should I handle it?

[Original question by Zen](https://stackoverflow.com/q/73931643)

**Proposed answerable.** Development Strict Mode is a possible explanation. React exercises setup and cleanup an extra time. For Effects that acquire resources, implement cleanup so repeating setup is safe.

[Read the docs](https://react.dev/learn/synchronizing-with-effects) · [Exact passage in the pinned source](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/synchronizing-with-effects.md#L593)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "73931643", "source_url": "https://stackoverflow.com/q/73931643", "license": "CC BY-SA 4.0", "query": "Why might an Effect with an empty dependency array log twice when I refresh my React app during development, and how should I handle it?", "answerable": true, "relevant_source_paths": ["synchronizing-with-effects.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from Zen: https://stackoverflow.com/q/73931643. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 5 — Router package versions

Why does importing useHistory from react-router-dom version 4.3.1 fail when I build my form?

[Original question by Nafeo Alam](https://stackoverflow.com/q/62861269)

**Proposed unanswerable.** This requires version-specific information about exports from the React Router package. The pinned Learn React pages do not document that API.

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "62861269", "source_url": "https://stackoverflow.com/q/62861269", "license": "CC BY-SA 4.0", "query": "Why does importing useHistory from react-router-dom version 4.3.1 fail when I build my form?", "answerable": false, "relevant_source_paths": [], "slice": "general", "provenance": "real", "notes": "Paraphrased from Nafeo Alam: https://stackoverflow.com/q/62861269. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```
