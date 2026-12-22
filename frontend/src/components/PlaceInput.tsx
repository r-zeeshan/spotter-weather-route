import { useEffect, useRef, useState } from "react";
import { cachedGeocode, geocode } from "../lib/api";
import type { Place } from "../lib/types";

interface Props {
  label: string;
  onChange: (p: Place | null) => void;
  placeholder?: string;
}

const DEBOUNCE_MS = 120;
const MIN_CHARS = 2;

export default function PlaceInput({ label, onChange, placeholder }: Props) {
  const [text, setText] = useState("");
  const [options, setOptions] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const inflight = useRef<AbortController>(undefined);

  // Cancel pending work on unmount.
  useEffect(
    () => () => {
      clearTimeout(timer.current);
      inflight.current?.abort();
    },
    [],
  );

  const cancel = () => {
    clearTimeout(timer.current);
    inflight.current?.abort();
  };

  const search = (q: string) => {
    cancel();
    if (q.trim().length < MIN_CHARS) {
      setOptions([]);
      setOpen(false);
      return;
    }
    const show = (r: Place[]) => {
      setOptions(r);
      setActive(0);
      setOpen(r.length > 0);
      setError(null);
    };
    const hit = cachedGeocode(q);
    if (hit) return show(hit);
    // Narrow what's already showing while the request for the longer query runs.
    const needle = q.trim().toLowerCase();
    setOptions((prev) => prev.filter((p) => p.label.toLowerCase().includes(needle)));
    setActive(0);
    timer.current = setTimeout(() => {
      const ctrl = new AbortController();
      inflight.current = ctrl;
      geocode(q, ctrl.signal)
        .then(show)
        .catch((e) => {
          if (e.name !== "AbortError") setError(e.message);
        });
    }, DEBOUNCE_MS);
  };

  const pick = (p: Place) => {
    cancel(); // a late response must not reopen the list
    setText(p.label);
    setOpen(false);
    onChange(p);
  };

  return (
    <label className="field">
      <span>{label}</span>
      <div className="combo">
        <input
          value={text}
          placeholder={placeholder}
          autoComplete="off"
          onChange={(e) => {
            setText(e.target.value);
            onChange(null);
            search(e.target.value);
          }}
          onFocus={() => options.length > 0 && setOpen(true)}
          onBlur={() => {
            cancel();
            setOpen(false);
          }}
          onKeyDown={(e) => {
            if (!open || !options.length) return;
            if (e.key === "ArrowDown") setActive((a) => Math.min(a + 1, options.length - 1));
            else if (e.key === "ArrowUp") setActive((a) => Math.max(a - 1, 0));
            else if (e.key === "Enter") pick(options[active]);
            else if (e.key === "Escape") setOpen(false);
            else return;
            e.preventDefault();
          }}
        />
        {open && options.length > 0 && (
          <ul className="options" role="listbox">
            {options.map((o, i) => (
              <li
                key={`${o.label}-${i}`}
                role="option"
                aria-selected={i === active}
                className={i === active ? "active" : ""}
                // mousedown + preventDefault keeps focus, so blur doesn't close the list first.
                onMouseDown={(e) => {
                  e.preventDefault();
                  pick(o);
                }}
              >
                {o.label}
              </li>
            ))}
          </ul>
        )}
      </div>
      {error && <small className="err">{error}</small>}
    </label>
  );
}
