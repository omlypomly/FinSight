import { useEffect, useRef, useState, type InputHTMLAttributes } from "react";

interface Props extends Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> {
  value: string;
  onCommit: (value: string) => void;
  delay?: number;
  /** Clean each keystroke, e.g. strip letters from an amount. */
  sanitize?: (value: string) => string;
  inputRef?: React.Ref<HTMLInputElement>;
}

/** A text input that keeps its own draft and reports it after a pause in
 * typing (or on Enter), so typing "coffee" sends one request, not six.
 * If the committed value changes from outside (e.g. "Clear all" or the back
 * button), the draft follows it and any pending commit is dropped. */
export function DebouncedInput({ value, onCommit, delay = 300, sanitize, inputRef, ...rest }: Props) {
  const [draft, setDraft] = useState(value);
  const timer = useRef<number | undefined>(undefined);
  const lastCommitted = useRef(value);
  const commitRef = useRef(onCommit);
  commitRef.current = onCommit;

  const commit = (v: string) => {
    window.clearTimeout(timer.current);
    if (v === lastCommitted.current) return;
    lastCommitted.current = v;
    commitRef.current(v);
  };

  useEffect(() => {
    if (value !== lastCommitted.current) {
      window.clearTimeout(timer.current);
      lastCommitted.current = value;
      setDraft(value);
    }
  }, [value]);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  return (
    <input
      {...rest}
      ref={inputRef}
      value={draft}
      onChange={(e) => {
        const v = sanitize ? sanitize(e.target.value) : e.target.value;
        setDraft(v);
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => commit(v), delay);
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") commit(draft);
        rest.onKeyDown?.(e);
      }}
    />
  );
}
