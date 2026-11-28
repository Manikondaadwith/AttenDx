import { useRef } from "react";

export const CODE_LENGTH = 6;

export function replaceCodeDigits(code, index, input) {
  const digits = input.replace(/\D/g, "").slice(0, CODE_LENGTH);
  if (digits.length === CODE_LENGTH) return digits;
  const replacement = digits || " ";
  const slots = code.padEnd(CODE_LENGTH, " ");
  return (slots.slice(0, index) + replacement + slots.slice(index + replacement.length)).slice(0, CODE_LENGTH).trimEnd();
}

export default function VerificationCode({ value, onChange, firstInputRef, disabled, invalid, describedBy }) {
  const inputs = useRef([]);
  function focus(index) {
    const input = inputs.current[Math.max(0, Math.min(index, CODE_LENGTH - 1))];
    input?.focus();
    input?.select();
  }

  function enter(index, input) {
    const digits = input.replace(/\D/g, "").slice(0, CODE_LENGTH);
    if (!digits && input) return;
    onChange(replaceCodeDigits(value, index, digits));
    if (digits) focus(digits.length === CODE_LENGTH ? CODE_LENGTH - 1 : index + digits.length);
  }

  function handleKey(event, index) {
    const destinations = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: CODE_LENGTH - 1 };
    if (Object.hasOwn(destinations, event.key)) {
      event.preventDefault();
      focus(destinations[event.key]);
    } else if (event.key === "Backspace") {
      event.preventDefault();
      const target = value[index]?.trim() ? index : Math.max(0, index - 1);
      onChange(replaceCodeDigits(value, target, ""));
      focus(target);
    }
  }

  return <div className="attendx-verification-code" role="group" aria-labelledby="attendx-verification-label" aria-describedby={describedBy}>
    <span id="attendx-verification-label" className="attendx-verification-label">Verification code</span>
    <div className="attendx-verification-digits">
      {Array.from({ length: CODE_LENGTH }, (_, index) => <input
        key={index}
        ref={element => {
          inputs.current[index] = element;
          if (index === 0) firstInputRef.current = element;
        }}
        type="text" inputMode="numeric" autoComplete={index === 0 ? "one-time-code" : "off"}
        aria-label={`Digit ${index + 1} of ${CODE_LENGTH}`} aria-invalid={invalid || undefined}
        value={value[index]?.trim() || ""} disabled={disabled}
        onFocus={event => event.currentTarget.select()}
        onChange={event => enter(index, event.target.value)}
        onKeyDown={event => handleKey(event, index)}
        onPaste={event => {
          event.preventDefault();
          const pasted = event.clipboardData.getData("text");
          if (/\d/.test(pasted)) enter(index, pasted);
        }}
      />)}
    </div>
  </div>;
}
