import { Trash2 } from 'lucide-react';
import { clampBox, type Box } from '@/lib/dataset';
export function BoxProperties({ box, width, height, lockedSize, onChange, onDelete }: {
  box: Box; width: number; height: number; lockedSize: boolean; onChange: (box: Box) => void; onDelete: () => void;
}) {
  return <div className="box-properties"><p>Selected box <span className="muted">· original pixels · press Delete to remove</span></p>
    {lockedSize && <p className="micro">Matched-neutral dimensions are locked; move the box within its candidate.</p>}
    <div className="coord-grid">{(['x', 'y', 'width', 'height'] as const).map(key => <label key={key}>{key}<input aria-label={`Box ${key}`} type="number" step="0.1" readOnly={lockedSize && (key === 'width' || key === 'height')} value={Math.round(box[key] * 100) / 100} onChange={e => { const value = Number(e.target.value); if (Number.isFinite(value)) onChange(clampBox({ ...box, [key]: value }, width, height)); }} /></label>)}</div>
    <button className="danger-link" onClick={onDelete}><Trash2 />Delete box</button>
  </div>;
}
