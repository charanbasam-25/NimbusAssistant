# Learn React review batch 02

Review candidates 6–25 after the first five in [the pilot](react-pilot.md). Check each paraphrase against the source post and each proposed label against the pinned docs.

### Candidate 6

How can JSX render a component repeatedly for a given row count?

[Original post by B Robster](https://stackoverflow.com/q/22876978)

**Answerable.** Create a local array, loop up to the count, push a keyed component on each iteration, and return the array. The TeaGathering example does this for 12 cups. The refs guide also builds an array from catCount and maps it to keyed list items.

[Keeping Components Pure: local mutation](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/keeping-components-pure.md#L179)
and [Manipulating the DOM with Refs: count-based list](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/manipulating-the-dom-with-refs.md#L277).

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "22876978", "source_url": "https://stackoverflow.com/q/22876978", "license": "CC BY-SA 4.0", "query": "How can JSX render a component repeatedly for a given row count?", "answerable": true, "relevant_source_paths": ["keeping-components-pure.md", "manipulating-the-dom-with-refs.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from B Robster: https://stackoverflow.com/q/22876978. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 7

What does spreading props into a component’s opening tag do?

[Original post by Thomas Johansen](https://stackoverflow.com/q/31048953)

**Proposed answerable.** JSX spread forwards the properties of an object as individual props.

[passing-props-to-a-component.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/passing-props-to-a-component.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "31048953", "source_url": "https://stackoverflow.com/q/31048953", "license": "CC BY-SA 4.0", "query": "What does spreading props into a component’s opening tag do?", "answerable": true, "relevant_source_paths": ["passing-props-to-a-component.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from Thomas Johansen: https://stackoverflow.com/q/31048953. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 8

Where should I focus an input after React has rendered its DOM node?

[Original post by Dave](https://stackoverflow.com/q/28889826)

**Proposed answerable.** Attach a ref. The DOM node is available after commit, when an Effect can focus it.

[synchronizing-with-effects.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/synchronizing-with-effects.md)

[manipulating-the-dom-with-refs.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/manipulating-the-dom-with-refs.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "28889826", "source_url": "https://stackoverflow.com/q/28889826", "license": "CC BY-SA 4.0", "query": "Where should I focus an input after React has rendered its DOM node?", "answerable": true, "relevant_source_paths": ["synchronizing-with-effects.md", "manipulating-the-dom-with-refs.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from Dave: https://stackoverflow.com/q/28889826. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 9

How can a click handler receive the current column from map instead of just receiving the click event?

[Original post by user1924375](https://stackoverflow.com/q/29810914)

**Proposed answerable.** Pass a function that closes over the current column and calls the handler with it.

[responding-to-events.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/responding-to-events.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "29810914", "source_url": "https://stackoverflow.com/q/29810914", "license": "CC BY-SA 4.0", "query": "How can a click handler receive the current column from map instead of just receiving the click event?", "answerable": true, "relevant_source_paths": ["responding-to-events.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from user1924375: https://stackoverflow.com/q/29810914. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 10

How can I satisfy the Effect dependency check for a fetch helper without triggering a request loop?

[Original post by russ](https://stackoverflow.com/q/55840294)

**Proposed answerable.** A function created during rendering can change identity every render. Move effect-specific logic inside the Effect and declare its reactive inputs.

[removing-effect-dependencies.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/removing-effect-dependencies.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "55840294", "source_url": "https://stackoverflow.com/q/55840294", "license": "CC BY-SA 4.0", "query": "How can I satisfy the Effect dependency check for a fetch helper without triggering a request loop?", "answerable": true, "relevant_source_paths": ["removing-effect-dependencies.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from russ: https://stackoverflow.com/q/55840294. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 11

How do I update a nested flag in React state without overwriting the surrounding object?

[Original post by Alex Yong](https://stackoverflow.com/q/43040721)

**Proposed answerable.** Copy the objects along the changed path and replace the flag in the copy.

[updating-objects-in-state.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/updating-objects-in-state.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "43040721", "source_url": "https://stackoverflow.com/q/43040721", "license": "CC BY-SA 4.0", "query": "How do I update a nested flag in React state without overwriting the surrounding object?", "answerable": true, "relevant_source_paths": ["updating-objects-in-state.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from Alex Yong: https://stackoverflow.com/q/43040721. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 12

How can one component update what a component in another branch displays without Redux?

[Original post by Wojciech Kulma](https://stackoverflow.com/q/35537229)

**Proposed answerable.** Keep shared state in a common ancestor and pass values and update handlers down.

[sharing-state-between-components.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/sharing-state-between-components.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "35537229", "source_url": "https://stackoverflow.com/q/35537229", "license": "CC BY-SA 4.0", "query": "How can one component update what a component in another branch displays without Redux?", "answerable": true, "relevant_source_paths": ["sharing-state-between-components.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from Wojciech Kulma: https://stackoverflow.com/q/35537229. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 13

How can I conditionally show several adjacent form elements in JSX?

[Original post by user1072337](https://stackoverflow.com/q/31284169)

**Proposed answerable.** Use a conditional expression and group the elements in a fragment or parent element.

[conditional-rendering.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/conditional-rendering.md)

[writing-markup-with-jsx.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/writing-markup-with-jsx.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "31284169", "source_url": "https://stackoverflow.com/q/31284169", "license": "CC BY-SA 4.0", "query": "How can I conditionally show several adjacent form elements in JSX?", "answerable": true, "relevant_source_paths": ["conditional-rendering.md", "writing-markup-with-jsx.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from user1072337: https://stackoverflow.com/q/31284169. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 14

How can I scroll a chat list back to a particular message after loading older messages?

[Original post by edmamerto](https://stackoverflow.com/q/43441856)

**Proposed answerable.** Keep a ref to the target node, then call scrollIntoView after it exists in the DOM.

[manipulating-the-dom-with-refs.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/manipulating-the-dom-with-refs.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "43441856", "source_url": "https://stackoverflow.com/q/43441856", "license": "CC BY-SA 4.0", "query": "How can I scroll a chat list back to a particular message after loading older messages?", "answerable": true, "relevant_source_paths": ["manipulating-the-dom-with-refs.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from edmamerto: https://stackoverflow.com/q/43441856. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 15

When should a React TypeScript project use a .tsx file instead of .ts?

[Original post by Hafsa Mushtaq](https://stackoverflow.com/q/56871384)

**Proposed answerable.** A TypeScript file containing JSX needs the .tsx extension.

[typescript.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/typescript.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "56871384", "source_url": "https://stackoverflow.com/q/56871384", "license": "CC BY-SA 4.0", "query": "When should a React TypeScript project use a .tsx file instead of .ts?", "answerable": true, "relevant_source_paths": ["typescript.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from Hafsa Mushtaq: https://stackoverflow.com/q/56871384. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 16

How do I give useState an explicit object type without separately declaring the state variable and setter?

[Original post by Hassen](https://stackoverflow.com/q/53650468)

**Proposed answerable.** Supply the desired type as the generic argument to useState.

[typescript.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/typescript.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "53650468", "source_url": "https://stackoverflow.com/q/53650468", "license": "CC BY-SA 4.0", "query": "How do I give useState an explicit object type without separately declaring the state variable and setter?", "answerable": true, "relevant_source_paths": ["typescript.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from Hassen: https://stackoverflow.com/q/53650468. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 17

Why does my delete handler run during rendering when I pass the current item to onClick?

[Original post by Stralos](https://stackoverflow.com/q/33846682)

**Proposed answerable.** Passing the result of a call invokes it during render. Pass a function that will perform the call on click.

[responding-to-events.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/responding-to-events.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "33846682", "source_url": "https://stackoverflow.com/q/33846682", "license": "CC BY-SA 4.0", "query": "Why does my delete handler run during rendering when I pass the current item to onClick?", "answerable": true, "relevant_source_paths": ["responding-to-events.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from Stralos: https://stackoverflow.com/q/33846682. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 18

How can I track DOM refs for a changing array of elements rendered by a component?

[Original post by devserkan](https://stackoverflow.com/q/54633690)

**Proposed answerable.** Use a ref callback to maintain a collection of nodes keyed by item identity.

[manipulating-the-dom-with-refs.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/manipulating-the-dom-with-refs.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "54633690", "source_url": "https://stackoverflow.com/q/54633690", "license": "CC BY-SA 4.0", "query": "How can I track DOM refs for a changing array of elements rendered by a component?", "answerable": true, "relevant_source_paths": ["manipulating-the-dom-with-refs.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from devserkan: https://stackoverflow.com/q/54633690. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 19

How can I remove an item from an array in React state without leaving an empty slot?

[Original post by Sylar](https://stackoverflow.com/q/36326612)

**Proposed answerable.** Filter out the item and store the resulting array.

[updating-arrays-in-state.md](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/src/content/learn/updating-arrays-in-state.md)

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "36326612", "source_url": "https://stackoverflow.com/q/36326612", "license": "CC BY-SA 4.0", "query": "How can I remove an item from an array in React state without leaving an empty slot?", "answerable": true, "relevant_source_paths": ["updating-arrays-in-state.md"], "slice": "general", "provenance": "real", "notes": "Paraphrased from Sylar: https://stackoverflow.com/q/36326612. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 20

Why does my TypeScript wrapper returning children typed as ReactNode fail JSX element type checking?

[Original post by Asool](https://stackoverflow.com/q/53688899)

**Proposed unanswerable.** The TypeScript guide describes children types but does not resolve the historical compiler and component-return-type error in the post.

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "53688899", "source_url": "https://stackoverflow.com/q/53688899", "license": "CC BY-SA 4.0", "query": "Why does my TypeScript wrapper returning children typed as ReactNode fail JSX element type checking?", "answerable": false, "relevant_source_paths": [], "slice": "general", "provenance": "real", "notes": "Paraphrased from Asool: https://stackoverflow.com/q/53688899. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 21

Why does react-router-dom report that Switch is missing even after I reinstall it?

[Original post by ajesamann](https://stackoverflow.com/q/63124161)

**Proposed unanswerable.** This depends on the router package’s version and exported API.

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "63124161", "source_url": "https://stackoverflow.com/q/63124161", "license": "CC BY-SA 4.0", "query": "Why does react-router-dom report that Switch is missing even after I reinstall it?", "answerable": false, "relevant_source_paths": [], "slice": "general", "provenance": "real", "notes": "Paraphrased from ajesamann: https://stackoverflow.com/q/63124161. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 22

How can tapping outside a TextInput dismiss the iOS keyboard in React Native?

[Original post by TurboFish](https://stackoverflow.com/q/29685421)

**Proposed unanswerable.** The mobile platform input and keyboard APIs fall outside this web guide.

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "29685421", "source_url": "https://stackoverflow.com/q/29685421", "license": "CC BY-SA 4.0", "query": "How can tapping outside a TextInput dismiss the iOS keyboard in React Native?", "answerable": false, "relevant_source_paths": [], "slice": "general", "provenance": "real", "notes": "Paraphrased from TurboFish: https://stackoverflow.com/q/29685421. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 23

How can a Jest test with React Testing Library check that an element is absent without the query throwing?

[Original post by SomethingOn](https://stackoverflow.com/q/52783144)

**Proposed unanswerable.** The question requires the Testing Library query API.

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "52783144", "source_url": "https://stackoverflow.com/q/52783144", "license": "CC BY-SA 4.0", "query": "How can a Jest test with React Testing Library check that an element is absent without the query throwing?", "answerable": false, "relevant_source_paths": [], "slice": "general", "provenance": "real", "notes": "Paraphrased from SomethingOn: https://stackoverflow.com/q/52783144. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 24

How can a Next.js development script use a port other than 3000?

[Original post by Sohail Ahmad](https://stackoverflow.com/q/60147499)

**Proposed unanswerable.** The answer depends on the Next.js CLI options.

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "60147499", "source_url": "https://stackoverflow.com/q/60147499", "license": "CC BY-SA 4.0", "query": "How can a Next.js development script use a port other than 3000?", "answerable": false, "relevant_source_paths": [], "slice": "general", "provenance": "real", "notes": "Paraphrased from Sohail Ahmad: https://stackoverflow.com/q/60147499. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```

### Candidate 25

Why does importing SCSS in a Create React App project report an incompatible node-sass version?

[Original post by JDKot](https://stackoverflow.com/q/64625050)

**Proposed unanswerable.** Resolving this requires the specific Sass loader and package compatibility information.

Assistant-reviewed.

- [ ] Confirmed

```json
{"source_id": "64625050", "source_url": "https://stackoverflow.com/q/64625050", "license": "CC BY-SA 4.0", "query": "Why does importing SCSS in a Create React App project report an incompatible node-sass version?", "answerable": false, "relevant_source_paths": [], "slice": "general", "provenance": "real", "notes": "Paraphrased from JDKot: https://stackoverflow.com/q/64625050. Learn React snapshot 15653c0f9b95d6c4845e614e5bcc94c7ee2128f6."}
```
