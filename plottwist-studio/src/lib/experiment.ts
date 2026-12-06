import { newBoxId, type Box, type Item, type RecordData } from './dataset.ts';
export type Decision = { kind: 'choices' | 'none' | 'unclear'; options: string[]; reason: string };
export type NeutralReview = { revision: string; reason: string; exposes_evidence: boolean; obscures_evidence: boolean };
export type ComparisonReview = { revision: string; reason: string; eligible: boolean };
export type ContentPair = {
  id: string; lure_id: string; neutralized_image_path: string; changed_region?: Box | null;
  overlay_components: string[];
  review?: { revision: string; gold_answer: string; gold_survives: boolean; diagnostic_survives: boolean; reason: string };
};
export type ExperimentPreparation = {
  enabled?: boolean;
  candidate_regions?: Record<string, Box | null>;
  assignments?: Record<string, { candidate?: string; feature?: string; neutral_box_id?: string }>;
  neutral_reviews?: Record<string, NeutralReview>;
  comparison_reviews?: Record<string, ComparisonReview>;
  content_pairs?: ContentPair[];
};
export type ExperimentCondition = {
  id: string; condition_id: string; question_id: string; image_id: string; boxes: Box[];
  components: { component_id: string; layout: string; box_ids: string[]; targets: string[] }[];
  eligible: boolean; filename: string | null; overlay_signature: string;
  history: { mode: string; baseline_condition_id?: string; [key: string]: unknown };
};
export type ExperimentComparison = {
  id: string; layout_ids: string[]; condition_ids: string[]; eligible: boolean; reasons: string[];
  shared_components: { id: string; layout: string }[];
  curator_review: ComparisonReview | null;
};
export type ExperimentPlan = {
  revision: string; item_version: number; question_id: string; image_id: string; enabled: boolean;
  components: Record<string, { id: string; boxes: Box[]; neutral_boxes: Box[]; targets: string[]; reasons: string[] }>;
  conditions: ExperimentCondition[]; comparisons: ExperimentComparison[];
  votes: { id: string; clue_id: string; stimulus_revision: string; rater: string; current: boolean; clean_response: Decision; vote: Decision }[];
  adjudications: { id: string; clue_id: string; stimulus_revision: string; current: boolean; decision: Decision; actor: { name: string } }[];
};
export function isExperimentTarget(target: string) {
  return target.startsWith('candidate:') || target.startsWith('content:');
}
export function preparationBoxes(preparation?: ExperimentPreparation) {
  return [
    ...Object.entries(preparation?.candidate_regions ?? {}).flatMap(([key, box]) => box ? [{ box, target: 'candidate:' + key, label: 'Candidate ' + key, solution: false }] : []),
    ...(preparation?.content_pairs ?? []).flatMap(pair => pair.changed_region ? [{ box: pair.changed_region, target: 'content:' + pair.id, label: 'Changed region', solution: false }] : []),
  ];
}
export function setPreparationBox(preparation: ExperimentPreparation, target: string, box: Box | null) {
  if (target.startsWith('candidate:')) preparation.candidate_regions = { ...preparation.candidate_regions, [target.slice(10)]: box };
  if (target.startsWith('content:')) {
    const pair = preparation.content_pairs?.find(p => p.id === target.slice(8));
    if (pair) pair.changed_region = box;
  }
}
export function assignEvidence(preparation: ExperimentPreparation, boxId: string, field: 'candidate' | 'feature', value: string) {
  const previous = Object.hasOwn(preparation.assignments ?? {}, boxId) ? preparation.assignments![boxId] : {};
  preparation.assignments = { ...preparation.assignments, [boxId]: { ...previous, [field]: value } };
}
export function copyMatchedNeutral(data: RecordData, preparation: ExperimentPreparation, boxId: string, id = newBoxId()) {
  const box = [...data.answer.bounding_boxes, ...data.ordered_deceptions.flatMap(d => d.bounding_boxes)].find(b => b.box_id === boxId);
  const assignment = Object.hasOwn(preparation.assignments ?? {}, boxId) ? preparation.assignments![boxId] : undefined;
  if (!box || !assignment?.candidate || !Object.hasOwn(data.choices, assignment.candidate) || !assignment.feature?.trim())
    throw new Error('Assign the active box to its containing candidate and feature group first.');
  const neutral = { ...box, box_id: id };
  (data.neutral_evidence ??= { bounding_boxes: [] }).bounding_boxes.push(neutral);
  assignment.neutral_box_id = id;
  return neutral;
}
export function matchedActiveBox(preparation: ExperimentPreparation | undefined, neutralId: string) {
  return Object.entries(preparation?.assignments ?? {}).find(([, a]) => a.neutral_box_id === neutralId)?.[0];
}
export function componentLabel(data: RecordData, id: string) {
  if (id === 'solution') return 'Diagnostic evidence';
  const index = data.ordered_deceptions.findIndex(d => 'deception:' + String(d.id) === id);
  return index < 0 ? id : `Misleading clue ${index + 1} (ID ${String(data.ordered_deceptions[index].id)})`;
}
export function currentExperiment(item: Item): ExperimentPreparation { return item.experiment ?? {}; }
