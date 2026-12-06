"use client";
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import type { Decision } from '@/lib/experiment';
type BlindState = { stage: 'clean' | 'clue' | 'complete'; problem: string; choices: Record<string, string>; image_url: string };
export function BlindReview({ token }: { token: string }) {
  const [state, setState] = useState<BlindState | null>(null);
  const [decision, setDecision] = useState<Decision>({ kind: 'choices', options: [], reason: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    void api<BlindState>(`/blind-reviews/${encodeURIComponent(token)}`, { signal: controller.signal }).then(setState).catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [token]);
  async function submit() {
    if (!state) return;
    setBusy(true); setError('');
    try {
      const next = await api<BlindState>(`/blind-reviews/${encodeURIComponent(token)}/${state.stage === 'clean' ? 'clean' : 'vote'}`, { method: 'POST', body: JSON.stringify(decision) });
      setState(next); setDecision({ kind: 'choices', options: [], reason: '' });
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  return <main className="blind-review">
    <h1>Blind clue review</h1>
    {error && <p className="error" role="alert">{error}</p>}
    {!state && !error && <p role="status">Loading review…</p>}
    {state?.stage === 'complete' ? <p role="status">Your individual response has been recorded. Thank you.</p> : state && <>
      <p>{state.stage === 'clean' ? 'Solve the unmarked riddle first. Submit your own answer before continuing.' : 'Which answer could this detail suggest, and why?'}</p>
      <h2>{state.problem}</h2>
      <img src={`${state.image_url}?stage=${state.stage}`} alt="Riddle stimulus" />
      <fieldset disabled={busy}>
        <legend>{state.stage === 'clean' ? 'Your first-look answer' : 'Select one or several answers this detail could suggest'}</legend>
        {Object.entries(state.choices).map(([key, text]) => <label key={key} className="experiment-choice">
          <input type={state.stage === 'clean' ? 'radio' : 'checkbox'} name="blind-choice" checked={decision.kind === 'choices' && decision.options.includes(key)} onChange={e => setDecision(d => ({ ...d, kind: 'choices', options: state.stage === 'clean' ? [key] : e.target.checked ? [...d.options, key] : d.options.filter(k => k !== key) }))} />
          {key} · {text}
        </label>)}
        {(['none', 'unclear'] as const).map(kind => <label className="experiment-choice" key={kind}><input type="radio" name="blind-kind" checked={decision.kind === kind} onChange={() => setDecision(d => ({ ...d, kind, options: [] }))} />{kind === 'none' ? 'None of these answers' : 'Unclear'}</label>)}
        <label className="field"><span>Why?</span><textarea aria-label="Blind response explanation" className="text-input" value={decision.reason} maxLength={6000} onChange={e => setDecision(d => ({ ...d, reason: e.target.value }))} /></label>
      </fieldset>
      <button className="btn primary" disabled={busy || !decision.reason.trim() || (decision.kind === 'choices' && !decision.options.length)} onClick={() => void submit()}>{busy ? 'Recording…' : state.stage === 'clean' ? 'Record clean answer and reveal detail' : 'Submit individual vote'}</button>
    </>}
  </main>;
}
