import { create } from "zustand";

/**
 * Annotation records mirror the backend schema
 * (backend/app/formats/document.py: AnnotationRecord) so the UI log can be
 * exported as JSONL training data later.
 */
export interface AnnotationRecord {
  annotation_id: string;
  object_id: string;
  action: string;
  previous_value: unknown;
  new_value: unknown;
  timestamp: string;
  source_stage: string;
  training_eligible: boolean;
}

interface AnnotationState {
  records: AnnotationRecord[];
  counter: number;
  record: (
    objectId: string,
    action: string,
    previousValue: unknown,
    newValue: unknown,
    trainingEligible?: boolean,
  ) => void;
  clear: () => void;
  toJsonl: () => string;
}

export const useAnnotations = create<AnnotationState>((set, get) => ({
  records: [],
  counter: 0,
  record: (objectId, action, previousValue, newValue, trainingEligible = false) =>
    set((state) => {
      const counter = state.counter + 1;
      return {
        counter,
        records: [
          ...state.records,
          {
            annotation_id: `ann-${counter}`,
            object_id: objectId,
            action,
            previous_value: previousValue,
            new_value: newValue,
            timestamp: new Date().toISOString(),
            source_stage: "annotation",
            training_eligible: trainingEligible,
          },
        ],
      };
    }),
  clear: () => set({ records: [], counter: 0 }),
  toJsonl: () => get().records.map((r) => JSON.stringify(r)).join("\n") + "\n",
}));
