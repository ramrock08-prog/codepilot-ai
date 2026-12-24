import { useId, useRef } from "react";

export default function CodeEditor({
  label,
  value,
  onChange,
  readOnly = false,
  actions = null,
  hint = null,
  placeholder = "",
  minRows = 11,
}) {
  const inputId = useId();
  const gutterRef = useRef(null);
  const text = typeof value === "string" ? value : "";
  const lineCount = Math.max(1, text.split("\n").length);
  const rows = Math.max(minRows, Math.min(40, lineCount + 1));

  function handleScroll(event) {
    if (gutterRef.current) {
      gutterRef.current.scrollTop = event.target.scrollTop;
    }
  }

  return (
    <div className="code-editor">
      <div className="code-editor__bar">
        <label className="code-editor__label" htmlFor={inputId}>
          <span className="code-editor__dot" aria-hidden="true" />
          {label}
        </label>
        <div className="code-editor__actions">
          {hint ? <span className="code-editor__hint">{hint}</span> : null}
          {actions}
        </div>
      </div>
      <div className="code-editor__body">
        <pre className="code-editor__gutter" ref={gutterRef} aria-hidden="true">
          {Array.from({ length: lineCount }, (_, index) => (
            <span key={index}>{index + 1}</span>
          ))}
        </pre>
        <textarea
          id={inputId}
          className="code-editor__input"
          value={text}
          rows={rows}
          onChange={onChange ? (event) => onChange(event.target.value) : undefined}
          readOnly={readOnly || !onChange}
          spellCheck="false"
          autoCapitalize="off"
          autoCorrect="off"
          autoComplete="off"
          wrap="off"
          placeholder={placeholder}
          onScroll={handleScroll}
        />
      </div>
    </div>
  );
}
