"use client";
import { useEffect, useState } from 'react';
import { api, waitJob, type Actor, type Job } from '@/lib/api';
import { newBoxId, type Box, type Item } from '@/lib/dataset';
import { assignEvidence, componentLabel, matchedActiveBox, type Decision, type ExperimentComparison, type ExperimentPlan, type ExperimentPreparation } from '@/lib/experiment';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog';

type Props = {
  item: Item; workspaceId: string | null; actor: Actor;
  selected?: { box: Box; target: string };
  update: (fn: (preparation: ExperimentPreparation) => void) => void;
  copyNeutral: (boxId: string) => void;
  draw: (target: string) => void;
  select: (id: string, target: string) => void;
  flush: () => Promise<void>;
  boxEditor: React.ReactNode;
};
export function ExperimentPanel({ item, workspaceId, actor, selected, update, copyNeutral, draw, select, flush, boxEditor }: Props) {
  const [plan, setPlan] = useState<ExperimentPlan | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [component, setComponent] = useState('solution');
  const [rater, setRater] = useState('');
  const [blindLink, setBlindLink] = useState('');
  const [decision, setDecision] = useState<Decision>({ kind: 'choices', options: [], reason: '' });
  const [neutralReason, setNeutralReason] = useState('');
  const [exposes, setExposes] = useState(false), [obscures, setObscures] = useState(false);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<string[]>([]);
  const [contentPath, setContentPath] = useState('');
  const [contentLure, setContentLure] = useState('');
  const [contentNotes, setContentNotes] = useState<Record<string, string>>({});
  const [goldConfirmed, setGoldConfirmed] = useState<Record<string, boolean>>({});
  const [diagnosticConfirmed, setDiagnosticConfirmed] = useState<Record<string, boolean>>({});
  const [exportOpen, setExportOpen] = useState(false);
  const [exportName, setExportName] = useState('');
  const [exportJob, setExportJob] = useState<Job | null>(null);
  const [cohort, setCohort] = useState<{ planned_unique_images: number; question_count: number; unique_image_count: number } | null>(null);
  const preparation = item.experiment ?? {};
  const base = `/workspaces/${workspaceId}/items/${item.id}`;
  useEffect(() => {
    if (!workspaceId || !item.id) return;
    const controller = new AbortController();
    void api<ExperimentPlan>(base + '/experiment', { signal: controller.signal }).then(setPlan).catch(e => { if (!controller.signal.aborted) setError(e.message); });
    void api<typeof cohort>(`/workspaces/${workspaceId}/experiment-cohort`, { signal: controller.signal }).then(setCohort).catch(() => {});
    return () => controller.abort();
  }, [workspaceId, item.id, item.version]);
  useEffect(() => { setDecision({ kind: 'choices', options: [], reason: '' }); setBlindLink(''); }, [component]);
  const components = ['solution', ...item.data.ordered_deceptions.map(d => 'deception:' + String(d.id))];
  const componentBoxes = component === 'solution' ? item.data.answer.bounding_boxes : item.data.ordered_deceptions.find(d => 'deception:' + String(d.id) === component)?.bounding_boxes ?? [];
  const activeBoxId = selected?.target === 'neutral' ? matchedActiveBox(preparation, selected.box.box_id) : selected && (selected.target === 'solution' || selected.target.startsWith('deception:')) ? selected.box.box_id : undefined;
  const activeOwner = activeBoxId && item.data.answer.bounding_boxes.some(b => b.box_id === activeBoxId) ? 'solution' : item.data.ordered_deceptions.find(d => d.bounding_boxes.some(b => b.box_id === activeBoxId));
  const assignment = activeBoxId ? preparation.assignments?.[activeBoxId] : undefined;
  const matched = item.data.neutral_evidence?.bounding_boxes.find(b => b.box_id === assignment?.neutral_box_id);
  useEffect(() => { setNeutralReason(''); setExposes(false); setObscures(false); }, [activeBoxId]);
  async function run(task: () => Promise<void>) {
    setBusy(true); setError('');
    try { await task(); } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function currentPlan() {
    await flush();
    const latest = await api<ExperimentPlan>(base + '/experiment');
    if (!plan || latest.revision !== plan.revision) {
      setPlan(latest);
      throw new Error('Stimulus changed. Inspect the current layouts before approving them.');
    }
    return latest;
  }
  function assign(field: 'candidate' | 'feature', value: string) {
    if (activeBoxId) update(p => assignEvidence(p, activeBoxId, field, value));
  }
  async function reviewComparison(comparison: ExperimentComparison, eligible: boolean) {
    const reason = notes[comparison.id] ?? comparison.curator_review?.reason ?? '';
    if (!reason.trim()) throw new Error('Explain the comparison eligibility decision.');
    const latest = await currentPlan();
    update(p => { (p.comparison_reviews ??= {})[comparison.id] = { revision: latest.revision, eligible, reason }; });
  }
  if (!workspaceId || !item.id) return <div className="inspector-body"><h3>Controlled visual-hint experiment</h3><p>Open a mounted dataset with the local API to save blind votes, prepare controlled layouts, and export the experiment ZIP. Ordinary session annotation and dataset ZIP export remain available.</p></div>;
  return <div className="inspector-body experiment-panel">
    <h3>Controlled visual-hint experiment</h3>
    <p>Prepare stimuli here. Model calls and statistical analysis run in the separate benchmark pipeline.</p>
    <label className="experiment-choice"><input type="checkbox" checked={preparation.enabled ?? false} onChange={e => update(p => { p.enabled = e.target.checked; })} />Include this question in the experiment</label>
    {cohort && <p className="micro">{cohort.unique_image_count} / 75 planned images · {cohort.question_count} included questions. Questions sharing an image count once.</p>}
    <div className="experiment-actions">
      <button className="btn" disabled={busy} onClick={() => void run(async () => { await flush(); setPlan(await api(base + '/experiment')); })}>Refresh checks and votes</button>
      <button className="btn primary" disabled={busy} onClick={() => { setExportName('experiment-' + Date.now()); setExportJob(null); setExportOpen(true); }}>Experiment export</button>
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {plan && <p className="micro mono">Stimulus revision {plan.revision.slice(0, 12)}</p>}
    <details open className="experiment-section"><summary>1. Candidate regions and corresponding features</summary>
      <p>Use the existing canvas to outline each candidate. Then draw corresponding evidence features in the Solution or Deception editors. A box’s containing candidate is independent of the answer its clue suggests.</p>
      {Object.entries(item.data.choices).map(([key, text]) => <div className="experiment-row" key={key}>
        <span>{key} · {text}</span>
        <button className="btn" aria-label={`Draw candidate region ${key}`} onClick={() => draw('candidate:' + key)}>{preparation.candidate_regions?.[key] ? 'Redraw region' : 'Draw region'}</button>
        {preparation.candidate_regions?.[key] && <button className="btn" onClick={() => select(preparation.candidate_regions![key]!.box_id, 'candidate:' + key)}>Select</button>}
      </div>)}
      <label className="field"><span>Evidence component</span><select aria-label="Experiment evidence component" value={component} onChange={e => setComponent(e.target.value)}>{components.map(id => <option value={id} key={id}>{componentLabel(item.data, id)}</option>)}</select></label>
      <button className="btn" onClick={() => draw(component)}>Draw evidence with existing box editor</button>
      <div className="experiment-actions">{componentBoxes.map((b, i) => <button className="btn" key={b.box_id} aria-label={`Select experiment evidence box ${i + 1}`} onClick={() => select(b.box_id, component)}>Box {i + 1}</button>)}</div>
      {activeBoxId && <div className="experiment-selected">
        <strong>Selected active box · {activeBoxId.slice(0, 12)}</strong>
        <label className="field"><span>Box is on candidate</span><select aria-label="Containing candidate" value={assignment?.candidate ?? ''} onChange={e => assign('candidate', e.target.value)}><option value="">Assign candidate</option>{Object.entries(item.data.choices).map(([key, text]) => <option key={key} value={key}>{key} · {text}</option>)}</select></label>
        <label className="field"><span>Corresponding feature group</span><input aria-label="Corresponding feature group" className="text-input" placeholder="e.g. faces, hands, labels" value={assignment?.feature ?? ''} onChange={e => assign('feature', e.target.value)} /></label>
        <button className="btn" onClick={() => copyNeutral(activeBoxId)}>Copy as matched neutral</button>
        {matched && <>
          <p>Move this neutral within the same candidate. Its width and height stay matched to the active box.</p>
          <button className="btn" onClick={() => select(matched.box_id, 'neutral')}>Select matched neutral</button>
          <div className="experiment-actions"><button className="btn" disabled={!plan} onClick={() => { const id = typeof activeOwner === 'string' ? activeOwner : activeOwner ? 'deception:' + String(activeOwner.id) : component; setPreview([id + ':active', id + ':neutral']); }}>Preview active and neutral</button></div>
          <label className="experiment-choice"><input type="checkbox" checked={exposes} onChange={e => setExposes(e.target.checked)} />Neutral site exposes relevant evidence</label>
          <label className="experiment-choice"><input type="checkbox" checked={obscures} onChange={e => setObscures(e.target.checked)} />Neutral outline obscures relevant evidence</label>
          <label className="field"><span>Neutral-site review reason</span><textarea aria-label="Neutral-site review reason" className="text-input" value={neutralReason} onChange={e => setNeutralReason(e.target.value)} /></label>
          <button className="btn" disabled={busy || !neutralReason.trim()} onClick={() => void run(async () => { const latest = await currentPlan(); update(p => { p.neutral_reviews = { ...p.neutral_reviews, [activeBoxId]: { revision: latest.revision, reason: neutralReason, exposes_evidence: exposes, obscures_evidence: obscures } }; }); })}>Record neutral assessment</button>
          {preparation.neutral_reviews?.[activeBoxId] && <p className="micro">Recorded assessment: {preparation.neutral_reviews[activeBoxId].reason}{preparation.neutral_reviews[activeBoxId].revision !== plan?.revision ? ' · stale' : ' · current'}</p>}
        </>}
      </div>}
      {boxEditor}
    </details>
    <details className="experiment-section"><summary>2. Blinded clue validation and adjudication</summary>
      <p>Give the blind link to a rater who has not seen the curator workspace. It shows the clean riddle first, then only the proposed detail. Gold answers, proposed targets, other votes and saved AI answers are absent from that view.</p>
      <p><strong>{componentLabel(item.data, component)}</strong></p>
      <label className="field"><span>Rater identifier</span><input aria-label="Rater identifier" className="text-input" value={rater} onChange={e => setRater(e.target.value)} /></label>
      <button className="btn" disabled={busy || !rater.trim() || !componentBoxes.length} onClick={() => void run(async () => { const latest = await currentPlan(); const link = await api<{ url: string }>(base + '/blind-reviews', { method: 'POST', body: JSON.stringify({ clue_id: component, revision: latest.revision, rater }) }); setBlindLink(link.url); })}>Create blind review link</button>
      {blindLink && <p><a href={blindLink} target="_blank" rel="noreferrer">Open blind review</a><br /><span className="micro mono">{new URL(blindLink, window.location.origin).href}</span></p>}
      <h4>Individual votes · curator view</h4>
      {(plan?.votes.filter(v => v.clue_id === component) ?? []).map(v => <p className="experiment-vote" key={v.id}><strong>{v.rater} · {v.current ? 'current' : 'stale revision'}</strong><br />Clean answer: {v.clean_response.options.join(', ') || v.clean_response.kind}<br />Suggested: {v.vote.options.join(', ') || v.vote.kind}<br />{v.vote.reason}</p>)}
      <label className="field"><span>Curator target decision</span><select aria-label="Curator target decision" value={decision.kind} onChange={e => setDecision(d => ({ ...d, kind: e.target.value as Decision['kind'], options: [] }))}><option value="choices">One or several answers</option><option value="none">None</option><option value="unclear">Unclear</option></select></label>
      {decision.kind === 'choices' && Object.entries(item.data.choices).map(([key, text]) => <label className="experiment-choice" key={key}><input type="checkbox" aria-label={`Adjudicated target ${key}`} checked={decision.options.includes(key)} onChange={e => setDecision(d => ({ ...d, options: e.target.checked ? [...d.options, key] : d.options.filter(k => k !== key) }))} />{key} · {text}</label>)}
      <label className="field"><span>Adjudication rationale</span><textarea aria-label="Adjudication rationale" className="text-input" value={decision.reason} onChange={e => setDecision(d => ({ ...d, reason: e.target.value }))} /></label>
      <button className="btn" disabled={busy || !decision.reason.trim() || (decision.kind === 'choices' && !decision.options.length)} onClick={() => void run(async () => { const latest = await currentPlan(); setPlan(await api(base + '/adjudications', { method: 'POST', body: JSON.stringify({ clue_id: component, revision: latest.revision, decision, actor }) })); })}>Record target adjudication</button>
      {(plan?.adjudications.filter(a => a.clue_id === component) ?? []).map(a => <p className="micro" key={a.id}>{a.current ? 'Current' : 'Stale'} adjudication by {a.actor.name}: {a.decision.options.join(', ') || a.decision.kind} · {a.decision.reason}</p>)}
    </details>
    <details className="experiment-section"><summary>3. Original-image content pairs</summary>
      <p>Link a lure-neutralized image under the dataset’s read-only images/ mount. Both versions must be aligned; changed pixels must stay inside the recorded region, and diagnostic evidence pixels must survive.</p>
      <label className="field"><span>Linked misleading clue</span><select aria-label="Content pair lure" value={contentLure} onChange={e => setContentLure(e.target.value)}><option value="">Choose clue</option>{components.filter(id => id !== 'solution').map(id => <option key={id} value={id}>{componentLabel(item.data, id)}</option>)}</select></label>
      <label className="field"><span>Neutralized image path</span><input aria-label="Neutralized image path" className="text-input" placeholder="images/neutralized/example.png" value={contentPath} onChange={e => setContentPath(e.target.value)} /></label>
      <button className="btn" disabled={!contentLure || !contentPath.trim()} onClick={() => update(p => { (p.content_pairs ??= []).push({ id: newBoxId(), lure_id: contentLure, neutralized_image_path: contentPath.trim(), overlay_components: ['solution'] }); setContentPath(''); })}>Link content versions</button>
      {(preparation.content_pairs ?? []).map(pair => <div className="experiment-selected" key={pair.id}>
        <p>{componentLabel(item.data, pair.lure_id)} · {pair.neutralized_image_path}</p>
        <button className="btn" onClick={() => draw('content:' + pair.id)}>Draw changed region</button>
        <button className="btn" onClick={() => update(p => { p.content_pairs = p.content_pairs?.filter(v => v.id !== pair.id); })}>Remove pair</button>
        <fieldset><legend>Identical fixed overlay on both versions</legend>{components.map(id => <label className="experiment-choice" key={id}><input type="checkbox" checked={pair.overlay_components.includes(id)} onChange={e => update(p => { const target = p.content_pairs!.find(v => v.id === pair.id)!; target.overlay_components = e.target.checked ? [...target.overlay_components, id] : target.overlay_components.filter(k => k !== id); })} />{componentLabel(item.data, id)}</label>)}</fieldset>
        <label className="experiment-choice"><input type="checkbox" aria-label={`Gold survives ${pair.id}`} checked={goldConfirmed[pair.id] ?? false} onChange={e => setGoldConfirmed(v => ({ ...v, [pair.id]: e.target.checked }))} />Gold answer {item.data.answer.option ?? 'unspecified'} survives the content edit</label>
        <label className="experiment-choice"><input type="checkbox" aria-label={`Diagnostic survives ${pair.id}`} checked={diagnosticConfirmed[pair.id] ?? false} onChange={e => setDiagnosticConfirmed(v => ({ ...v, [pair.id]: e.target.checked }))} />Diagnostic evidence survives</label>
        <label className="field"><span>Content validity rationale</span><textarea className="text-input" aria-label={`Content validity rationale ${pair.id}`} value={contentNotes[pair.id] ?? ''} onChange={e => setContentNotes(v => ({ ...v, [pair.id]: e.target.value }))} /></label>
        <button className="btn" disabled={busy || !goldConfirmed[pair.id] || !diagnosticConfirmed[pair.id] || !contentNotes[pair.id]?.trim() || item.data.answer.option === null} onClick={() => void run(async () => { const latest = await currentPlan(); update(p => { p.content_pairs!.find(v => v.id === pair.id)!.review = { revision: latest.revision, gold_answer: item.data.answer.option!, gold_survives: true, diagnostic_survives: true, reason: contentNotes[pair.id] }; }); })}>Approve content preservation</button>
      </div>)}
    </details>
    <details open className="experiment-section"><summary>4. Comparison eligibility and layouts</summary>
      <button className="btn" disabled={!plan} onClick={() => setPreview(['joint:D+M', 'joint:ND+M', 'joint:D+NM', 'joint:ND+NM'])}>Preview four joint layouts</button>
      {(plan?.comparisons ?? []).map(c => <div className="experiment-comparison" key={c.id}>
        <strong>{c.id}</strong><p className={c.eligible ? 'experiment-ready' : 'error'}>{c.eligible ? 'Eligible' : 'Not eligible'}</p>
        {c.shared_components.length > 0 && <p className="micro">Held fixed: {c.shared_components.map(v => `${v.id} (${v.layout})`).join(', ')}</p>}
        {c.reasons.length > 0 && <ul>{c.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>}
        <button className="btn" onClick={() => setPreview(c.layout_ids)}>Preview both layouts</button>
        {c.id !== 'clean_repeat' && <>
          <label className="field"><span>Comparison review reason</span><textarea aria-label={`Review reason ${c.id}`} className="text-input" value={notes[c.id] ?? c.curator_review?.reason ?? ''} onChange={e => setNotes(v => ({ ...v, [c.id]: e.target.value }))} /></label>
          <div className="experiment-actions"><button className="btn" disabled={busy} onClick={() => void run(() => reviewComparison(c, true))}>Approve comparison</button><button className="btn" disabled={busy} onClick={() => void run(() => reviewComparison(c, false))}>Exclude comparison</button></div>
        </>}
      </div>)}
    </details>
    <Dialog open={preview.length > 0} onOpenChange={open => { if (!open) setPreview([]); }}><DialogContent className="experiment-preview-dialog"><DialogTitle>Controlled layout preview</DialogTitle><DialogDescription>Every exported outline uses the same color, width, and no fill or labels. Eligibility reasons remain in the research manifest.</DialogDescription><div className="experiment-preview-grid">{plan && preview.map(id => <figure key={id}><figcaption>{id}</figcaption><img alt={`Experiment layout ${id}`} src={`/api${base}/experiment/preview?condition=${encodeURIComponent(id)}&revision=${plan.revision}`} /></figure>)}</div></DialogContent></Dialog>
    <Dialog open={exportOpen} onOpenChange={setExportOpen}><DialogContent><DialogTitle>Separate experiment export</DialogTitle><DialogDescription>Creates opaque model-facing PNGs and a research manifest. Valid individual comparisons remain available when a joint layout fails. Ordinary dataset export is unchanged.</DialogDescription>
      {cohort && <p>{cohort.unique_image_count} included images · {cohort.question_count} questions · planned image count 75</p>}
      <label className="field"><span>New experiment folder name</span><input className="text-input" aria-label="Experiment export folder name" value={exportName} onChange={e => setExportName(e.target.value)} /></label>
      {error && <p className="error" role="alert">{error}</p>}
      {exportJob && <p role="status">{exportJob.progress} / {exportJob.total} questions · {exportJob.status}</p>}
      {exportJob?.status === 'succeeded' ? <a className="btn primary" download href={`/api/workspaces/${workspaceId}/experiment-exports/${exportJob.id}/download`}>Download experiment ZIP</a> : <button className="btn primary" disabled={busy} onClick={() => void run(async () => { await flush(); const job = await api<Job>(`/workspaces/${workspaceId}/experiment-exports`, { method: 'POST', body: JSON.stringify({ name: exportName }) }); setExportJob(job); setExportJob(await waitJob(workspaceId, job.id, setExportJob)); })}>Prepare experiment export</button>}
    </DialogContent></Dialog>
  </div>;
}
