"use client";
import { useEffect, useRef, useState } from "react";
import { LoaderCircle, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/components/ui/dialog";

export function SentenceRefiner({
  value, label, onApply, available, maxLength = 6000,
}: {
  value: string;
  label: string;
  onApply: (text: string) => void;
  available: boolean;
  maxLength?: number;
}) {
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [original, setOriginal] = useState("");
  const [suggestion, setSuggestion] = useState<string | null>(null);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  function close() {
    request.current?.abort();
    setPending(false);
    setOpen(false);
  }
  async function refine() {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setOriginal(value);
    setSuggestion(null);
    setError("");
    setPending(true);
    setOpen(true);
    try {
      const result = await api<{ text: string; model: string }>("/refine-text", {
        method: "POST",
        body: JSON.stringify({ text: value }),
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(35000)]),
      });
      if (!controller.signal.aborted) setSuggestion(result.text);
    } catch (e) {
      if (!controller.signal.aborted)
        setError((e as Error).name === "TimeoutError" ? "Refinement timed out. Try again." : (e as Error).message);
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  }
  const stale = value !== original;
  const tooLong = suggestion !== null && suggestion.length > maxLength;
  return (
    <>
      <button
        type="button"
        className="refine-button"
        aria-label={`Sentence refiner: ${label}`}
        title={!available ? "Start the local API to enable sentence refinement." : "Improve grammar and vocabulary; review before applying."}
        disabled={!available || !value.trim() || value.length > 6000 || pending}
        onClick={() => void refine()}
      >
        <Sparkles aria-hidden="true" /> Sentence refiner
      </button>
      <Dialog open={open} onOpenChange={(next) => { if (!next) close(); }}>
        <DialogContent className="refiner-dialog">
          <DialogTitle>Sentence refiner · {label}</DialogTitle>
          <DialogDescription>
            Improve grammar and vocabulary while keeping the meaning. Only this text is sent to OpenRouter.
          </DialogDescription>
          <div className="refiner-preview">
            <strong>Original</strong>
            <p>{original}</p>
            {pending && <p role="status"><LoaderCircle className="refiner-spinner" /> Refining…</p>}
            {error && <p className="error" role="alert">{error}</p>}
            {suggestion !== null && <>
              <strong>Suggestion</strong>
              <p aria-label="Refined text">{suggestion}</p>
              {suggestion === original && <p role="status">No wording changes needed.</p>}
            </>}
            {stale && <p className="error" role="alert">The original text changed. Refine again to use the latest text.</p>}
            {tooLong && <p className="error" role="alert">The suggestion exceeds this field’s {maxLength}-character limit.</p>}
          </div>
          <div className="refiner-actions">
            <button type="button" className="btn" onClick={close}>Cancel</button>
            {error || stale ? <button type="button" className="btn" disabled={pending || !value.trim() || value.length > 6000} onClick={() => void refine()}>Refine again</button> : null}
            <button
              type="button"
              className="btn primary"
              disabled={pending || suggestion === null || suggestion === original || stale || tooLong}
              onClick={() => {
                if (suggestion !== null && !stale && !tooLong) {
                  onApply(suggestion);
                  close();
                }
              }}
            >Apply suggestion</button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
