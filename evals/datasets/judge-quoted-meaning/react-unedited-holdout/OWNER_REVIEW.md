# React judge review · 6 unedited answers

The answers below come from NimbusAssistant's React capstone serving path.
Each case includes the question, delivered answer, and every passage it cites.
The answers were kept as generated apart from the app's privacy masking.

Mark **PASS** if each material claim follows from its cited React passage.
Mark **FAIL** if a claim is unsupported, uses a source phrase for a different
purpose, or overstates the evidence. A partial answer can pass if its stated
claims are supported. Reply with one verdict per case, such as `1,PASS`.
Neither judge has scored these answers.

## 1. 00000000000000000000000000000064/react-judge-fresh-children-prop

In a React wrapper component, does children contain only DOM elements, or can I pass an arbitrary value or JSX from the parent?

Requester: guest

### Answer

According to the passage [6], in a React wrapper component, the `children` prop can contain any value, including JSX, arbitrary values, or even functions. This is demonstrated in the example:

```jsx
<Card>
  <Avatar />
</Card>
```

In this example, the `Card` component receives the `children` prop, which is the `Avatar` component. The `Avatar` component is not limited to being a DOM element; it can be any value that can be passed as a child to a JSX element.

The passage also mentions that the `children` prop can be of type `React.ReactNode`, which is a union of all possible types that can be passed as children in JSX. This includes JSX elements, strings, numbers, booleans, arrays, objects, and functions.

Therefore, the answer to the original question is: Yes, in a React wrapper component, the `children` prop can contain an arbitrary value or JSX from the parent.

### Passage 6 · passing-props-to-a-component.md

React components use *props* to communicate with each other. Every parent component can pass some information to its child components by giving them props. Props might remind you of HTML attributes, but you can pass any JavaScript value through them, including objects, arrays, and functions.

## 2. 00000000000000000000000000000064/react-judge-fresh-ref-dom-commit

Why can my React DOM ref still be null during the first render, and at what point does React attach it to the DOM node?

Requester: guest

### Answer

According to the passage [1], "During the first render, the DOM nodes have not yet been created, so `ref.current` will be `null`."

The passage [7] explains how to get a ref to a DOM node: "To access a DOM node managed by React, first, import the `useRef` Hook: `import { useRef } from 'react';` Then, use it to declare a ref inside your component: `const myRef = useRef(null);` Finally, pass your ref as the `ref` attribute to the JSX tag for which you want to get the DOM node: `<div ref={myRef}>`."

However, the passage [1] also states that "React sets `ref.current` during the commit. Before updating the DOM, React sets the affected `ref.current` values to `null`." This means that `ref.current` will be `null` until the commit phase, which occurs after the first render.

Therefore, the React DOM ref can still be `null` during the first render, and it will be attached to the DOM node during the commit phase.

### Passage 1 · When React attaches the refs

In React, every update is split in [two phases](/learn/render-and-commit#step-3-react-commits-changes-to-the-dom):

* During **render,** React calls your components to figure out what should be on the screen.
* During **commit,** React applies changes to the DOM.

In general, you [don't want](/learn/referencing-values-with-refs#best-practices-for-refs) to access refs during rendering. That goes for refs holding DOM nodes as well. During the first render, the DOM nodes have not yet been created, so `ref.current` will be `null`. And during the rendering of updates, the DOM nodes haven't been updated yet. So it's too early to read them.

React sets `ref.current` during the commit. Before updating the DOM, React sets the affected `ref.current` values to `null`. After updating the DOM, React immediately sets them to the corresponding DOM nodes.

**Usually, you will access refs from event handlers.** If you want to do something with a ref, but there is no particular event to do it in, you might need an Effect. We will discuss Effects on the next pages.

### Passage 7 · Getting a ref to the node

To access a DOM node managed by React, first, import the `useRef` Hook:

[Example source: manipulating-the-dom-with-refs.md#example-1]
```js
import { useRef } from 'react';
```

Then, use it to declare a ref inside your component:

[Example source: manipulating-the-dom-with-refs.md#example-2]
```js
const myRef = useRef(null);
```

Finally, pass your ref as the `ref` attribute to the JSX tag for which you want to get the DOM node:

[Example source: manipulating-the-dom-with-refs.md#example-3]
```js
<div ref={myRef}>
```

The `useRef` Hook returns an object with a single property called `current`. Initially, `myRef.current` will be `null`. When React creates a DOM node for this `<div>`, React will put a reference to this node into `myRef.current`. You can then access this DOM node from your [event handlers](/learn/responding-to-events) and use the built-in [browser APIs](https://developer.mozilla.org/docs/Web/API/Element) defined on it.

[Example source: manipulating-the-dom-with-refs.md#example-4]
```js
// You can use any browser APIs, for example:
myRef.current.scrollIntoView();
```

## 3. 00000000000000000000000000000064/react-judge-fresh-input-state-owner

When I lift the state of two synchronized React inputs into the parent, what should each input receive so editing either one updates both?

Requester: guest

### Answer

According to the passage [7], when you want to coordinate two components, you should move their state to their common parent. Then pass the information down through props from their common parent. Finally, pass the event handlers down so that the children can change the parent's state.

In this case, the common parent is the parent component of the two synchronized React inputs. To achieve this, you should lift the state up into the parent component and pass it down as props to both of the `Input` components, as shown in the example [1].

### Passage 1 · Synced inputs

These two inputs are independent. Make them stay in sync: editing one input should update the other input with the same text, and vice versa.

You'll need to lift their state up into the parent component.

[Example source: sharing-state-between-components.md#example-11]
```js
import { useState } from 'react';

export default function SyncedInputs() {
  return (
    <>
      <Input label="First input" />
      <Input label="Second input" />
    </>
  );
}

function Input({ label }) {
  const [text, setText] = useState('');

  function handleChange(e) {
    setText(e.target.value);
  }

  return (
    <label>
      {label}
      {' '}
      <input
        value={text}
        onChange={handleChange}
      />
    </label>
  );
}
```

[Example source: sharing-state-between-components.md#example-12]
```css
input { margin: 5px; }
label { display: block; }
```

Move the `text` state variable into the parent component along with the `handleChange` handler. Then pass them down as props to both of the `Input` components. This will keep them in sync.

[Example source: sharing-state-between-components.md#example-13]
```js
import { useState } from 'react';

export default function SyncedInputs() {
  const [text, setText] = useState('');

  function handleChange(e) {
    setText(e.target.value);
  }

  return (
    <>
      <Input
        label="First input"
        value={text}
        onChange={handleChange}
      />
      <Input
        label="Second input"
        value={text}
        onChange={handleChange}
      />
    </>
  );
}

function Input({ label, value, onChange }) {
  return (
    <label>
      {label}
      {' '}
      <input
        value={value}
        onChange={onChange}
      />
    </label>
  );
}
```

[Example source: sharing-state-between-components.md#example-14]
```css
input { margin: 5px; }
label { display: block; }
```

### Passage 7 · A single source of truth for each state

In a React application, many components will have their own state. Some state may "live" close to the leaf components (components at the bottom of the tree) like inputs. Other state may "live" closer to the top of the app. For example, even client-side routing libraries are usually implemented by storing the current route in the React state, and passing it down by props!

**For each unique piece of state, you will choose the component that "owns" it.** This principle is also known as having a ["single source of truth".](https://en.wikipedia.org/wiki/Single_source_of_truth) It doesn't mean that all state lives in one place--but that for _each_ piece of state, there is a _specific_ component that holds that piece of information. Instead of duplicating shared state between components, *lift it up* to their common shared parent, and *pass it down* to the children that need it.

Your app will change as you work on it. It is common that you will move state down or back up while you're still figuring out where each piece of the state "lives". This is all part of the process!

To see what this feels like in practice with a few more components, read [Thinking in React.](/learn/thinking-in-react)

* When you want to coordinate two components, move their state to their common parent.
* Then pass the information down through props from their common parent.
* Finally, pass the event handlers down so that the children can change the parent's state.
* It's useful to consider components as "controlled" (driven by props) or "uncontrolled" (driven by state).

## 4. 00000000000000000000000000000064/react-judge-fresh-spread-replaces-nested

If I copy only the outer React state object with spread and then mutate one of its nested objects, is the original nested state still untouched?

Requester: guest

### Answer

The original nested state is not untouched if you copy only the outer React state object with spread and then mutate one of its nested objects.

[6] states: "To update a nested object, you need to create copies all the way up from the place you're updating."

This means that if you copy the outer state object with spread and then mutate one of its nested objects, you will be creating a new copy of the outer state object, but the nested object will still be a reference to the original nested object. Therefore, mutating the nested object will also mutate the original nested object.

### Passage 6 · Why is mutating state not recommended in React?

There are a few reasons:

* **Debugging:** If you use `console.log` and don't mutate state, your past logs won't get clobbered by the more recent state changes. So you can clearly see how state has changed between renders.
* **Optimizations:** Common React [optimization strategies](/reference/react/memo) rely on skipping work if previous props or state are the same as the next ones. If you never mutate state, it is very fast to check whether there were any changes. If `prevObj === obj`, you can be sure that nothing could have changed inside of it.
* **New Features:** The new React features we're building rely on state being [treated like a snapshot.](/learn/state-as-a-snapshot) If you're mutating past versions of state, that may prevent you from using the new features.
* **Requirement Changes:** Some application features, like implementing Undo/Redo, showing a history of changes, or letting the user reset a form to earlier values, are easier to do when nothing is mutated. This is because you can keep past copies of state in memory, and reuse them when appropriate. If you start with a mutative approach, features like this can be difficult to add later on.
* **Simpler Implementation:** Because React does not rely on mutation, it does not need to do anything special with your objects. It does not need to hijack their properties, always wrap them into Proxies, or do other work at initialization as many "reactive" solutions do. This is also why React lets you put any object into state--no matter how large--without additional performance or correctness pitfalls.

In practice, you can often "get away" with mutating state in React, but we strongly advise you not to do that so that you can use new React features developed with this approach in mind. Future contributors and perhaps even your future self will thank you!

* Treat all state in React as immutable.
* When you store objects in state, mutating them will not trigger renders and will change the state in previous render "snapshots".
* Instead of mutating an object, create a *new* version of it, and trigger a re-render by setting state to it.
* You can use the `{...obj, something: 'newValue'}` object spread syntax to create copies of objects.
* Spread syntax is shallow: it only copies one level deep.
* To update a nested object, you need to create copies all the way up from the place you're updating.
* To reduce repetitive copying code, use Immer.

## 5. 00000000000000000000000000000064/react-judge-fresh-effect-derive-state

If a React component displays a full name from its first and last name state, when is adding a state variable and an Effect to update the full name unnecessary?

Requester: guest

### Answer

According to [4], you don't need an Effect to transform data for rendering. This is the case when you can calculate everything during rendering, as demonstrated in [4] with the example of a `List` component that calculates the selected item during rendering.

In this case, adding a state variable and an Effect to update the full name is unnecessary.

### Passage 4 · You Might Not Need An Effect

Effects are an escape hatch from the React paradigm. They let you "step outside" of React and synchronize your components with some external system. If there is no external system involved (for example, if you want to update a component's state when some props or state change), you shouldn't need an Effect. Removing unnecessary Effects will make your code easier to follow, faster to run, and less error-prone.

There are two common cases in which you don't need Effects:
- **You don't need Effects to transform data for rendering.**
- **You don't need Effects to handle user events.**

For example, you don't need an Effect to adjust some state based on other state:

[Example source: escape-hatches.md#example-9]
```js {expectedErrors: {'react-compiler': [8]}} {5-9}
function Form() {
  const [firstName, setFirstName] = useState('Taylor');
  const [lastName, setLastName] = useState('Swift');

  // 🔴 Avoid: redundant state and unnecessary Effect
  const [fullName, setFullName] = useState('');
  useEffect(() => {
    setFullName(firstName + ' ' + lastName);
  }, [firstName, lastName]);
  // ...
}
```

Instead, calculate as much as you can while rendering:

[Example source: escape-hatches.md#example-10]
```js {4-5}
function Form() {
  const [firstName, setFirstName] = useState('Taylor');
  const [lastName, setLastName] = useState('Swift');
  // ✅ Good: calculated during rendering
  const fullName = firstName + ' ' + lastName;
  // ...
}
```

However, you *do* need Effects to synchronize with external systems.

<LearnMore path="/learn/you-might-not-need-an-effect">

Read **[You Might Not Need an Effect](/learn/you-might-not-need-an-effect)** to learn how to remove unnecessary Effects.

</LearnMore>

## 6. 00000000000000000000000000000064/react-judge-fresh-ref-vs-render-value

I need to display how many times a button was clicked in React. If I increment ref.current in the handler, will the displayed count update by itself?

Requester: guest

### Answer

According to the passage [6], when you increment `ref.current` in the handler, the displayed count will not update by itself. The passage states: "Note that **the component doesn't re-render with every increment.** Like state, refs are retained by React between re-renders. However, setting state re-renders a component. Changing a ref does not!"

### Passage 6 · Adding a ref to your component

You can add a ref to your component by importing the `useRef` Hook from React:

[Example source: referencing-values-with-refs.md#example-1]
```js
import { useRef } from 'react';
```

Inside your component, call the `useRef` Hook and pass the initial value that you want to reference as the only argument. For example, here is a ref to the value `0`:

[Example source: referencing-values-with-refs.md#example-2]
```js
const ref = useRef(0);
```

`useRef` returns an object like this:

[Example source: referencing-values-with-refs.md#example-3]
```js
{
  current: 0 // The value you passed to useRef
}
```

<Illustration src="/images/docs/illustrations/i_ref.png" alt="An arrow with 'current' written on it stuffed into a pocket with 'ref' written on it." />

You can access the current value of that ref through the `ref.current` property. This value is intentionally mutable, meaning you can both read and write to it. It's like a secret pocket of your component that React doesn't track. (This is what makes it an "escape hatch" from React's one-way data flow--more on that below!)

Here, a button will increment `ref.current` on every click:

[Example source: referencing-values-with-refs.md#example-4]
```js
import { useRef } from 'react';

export default function Counter() {
  let ref = useRef(0);

  function handleClick() {
    ref.current = ref.current + 1;
    alert('You clicked ' + ref.current + ' times!');
  }

  return (
    <button onClick={handleClick}>
      Click me!
    </button>
  );
}
```

The ref points to a number, but, like [state](/learn/state-a-components-memory), you could point to anything: a string, an object, or even a function. Unlike state, ref is a plain JavaScript object with the `current` property that you can read and modify.

Note that **the component doesn't re-render with every increment.** Like state, refs are retained by React between re-renders. However, setting state re-renders a component. Changing a ref does not!
