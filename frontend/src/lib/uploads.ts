import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ApiError, uploadsApi, type ConfirmMappingOut, type FileKind, type IngestResultOut, type MappingFieldGuess, type MappingFieldResult, type UploadOut } from "./api";

export interface FieldSpec {
  field: string;
  label: string;
  required: boolean;
}

// Order mirrors CUSTOMER_FIELD_SYNONYMS / TRANSACTION_FIELD_SYNONYMS in
// backend/app/services/uploads.py - the backend guesses in this priority
// order, so reviewing dropdowns in the same order matches the guesses.
export const CUSTOMER_FIELDS: FieldSpec[] = [
  { field: "customer_id", label: "Customer ID", required: false },
  { field: "name", label: "Name", required: false },
  { field: "city", label: "City", required: false },
  { field: "signup_date", label: "Signup date", required: true },
  { field: "email", label: "Email", required: false },
  { field: "phone", label: "Phone", required: false },
  { field: "plan", label: "Plan", required: false },
];

export const TRANSACTION_FIELDS: FieldSpec[] = [
  { field: "transaction_id", label: "Transaction ID", required: false },
  { field: "customer_id", label: "Customer ID", required: true },
  { field: "order_date", label: "Order date", required: true },
  { field: "amount", label: "Amount", required: true },
  { field: "category", label: "Category", required: false },
  { field: "status", label: "Status", required: false },
];

export function fieldsFor(fileKind: FileKind): FieldSpec[] {
  return fileKind === "customers" ? CUSTOMER_FIELDS : TRANSACTION_FIELDS;
}

type BadgeTone = "low" | "medium" | "high" | "neutral";

// Deliberately NOT Badge's riskTone() - that helper's high=red/low=green
// meaning is backwards for a "how confident is this guess" indicator: high
// confidence should read as good/green, not risky/red.
export function confidenceTone(confidence: "high" | "medium" | "low" | null): BadgeTone {
  if (confidence === "high") return "low";
  if (confidence === "medium") return "medium";
  return "neutral";
}

// ok/warning/error DOES map naturally onto low/medium/high - green=fine,
// amber=caution, red=error is exactly what those tones already mean.
export function statusTone(status: MappingFieldResult["status"]): BadgeTone {
  if (status === "ok") return "low";
  if (status === "warning") return "medium";
  return "high";
}

/** Projects raw sample rows (keyed by the file's original headers) through
 * the current field->header mapping, for a live "preview after mapping"
 * table - pure client-side, since sample_rows already came back with the
 * upload, no extra request needed. */
export function applyMappingToRows(
  sampleRows: Record<string, unknown>[],
  mapping: Record<string, string | null>,
  fields: FieldSpec[],
): Record<string, unknown>[] {
  return sampleRows.map((row) => {
    const projected: Record<string, unknown> = {};
    for (const { field } of fields) {
      const sourceColumn = mapping[field];
      projected[field] = sourceColumn ? row[sourceColumn] : null;
    }
    return projected;
  });
}

/** Turns IngestResultOut's counts into plain-English bullets, matching the
 * tone already established in streamlit_demo/pages/1_Upload.py so the
 * message a shop owner sees doesn't change between Stage A and Stage B. */
export function describeIngestResult(result: IngestResultOut): string[] {
  const lines: string[] = [];
  lines.push(`Added ${result.customers_out} customers (from ${result.customers_in} rows).`);
  lines.push(`Added ${result.transactions_out} orders (from ${result.transactions_in} rows).`);

  if (result.duplicate_transaction_rows) {
    lines.push(`${result.duplicate_transaction_rows} exact duplicate order rows were removed automatically.`);
  }
  if (result.duplicate_customer_ids) {
    lines.push(
      `${result.duplicate_customer_ids} customers appeared more than once (e.g. a name typed differently) - merged into one record each.`,
    );
  }
  if (result.orphan_transactions) {
    lines.push(`${result.orphan_transactions} orders couldn't be matched to a known customer and were set aside.`);
  }
  if (result.missing_amount) {
    lines.push(
      `${result.missing_amount} orders had no listed amount - they're kept on record (they still count as a visit) but don't count toward revenue totals.`,
    );
  }
  if (result.negative_completed_amount) {
    lines.push(
      `${result.negative_completed_amount} orders were marked completed but had a negative amount - worth double-checking with whoever manages your sales data.`,
    );
  }

  return [...lines, ...result.mapping_warnings, ...result.cleaning_log];
}

export type SlotStatus = "idle" | "uploading" | "reviewing" | "mapped";

export interface SlotState {
  status: SlotStatus;
  upload?: UploadOut;
  mapping: Record<string, string | null>;
  confirmResult?: ConfirmMappingOut;
  error?: string;
}

const EMPTY_SLOTS: Record<FileKind, SlotState> = {
  customers: { status: "idle", mapping: {} },
  transactions: { status: "idle", mapping: {} },
};

function flattenGuess(guessedMapping: Record<string, MappingFieldGuess>): Record<string, string | null> {
  const mapping: Record<string, string | null> = {};
  for (const [field, guess] of Object.entries(guessedMapping)) {
    mapping[field] = guess.source_column;
  }
  return mapping;
}

function messageFor(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

/** Tracks the customers file and the transactions file as two independent
 * lifecycles (upload -> review mapping -> mapped) since ingest is a PAIR
 * operation server-side (services/uploads.py: ingest_pair resolves the
 * business's other most-recently-mapped upload) - there's no single linear
 * step count that fits both files at once. */
export function useUploadWizard() {
  const [slots, setSlots] = useState<Record<FileKind, SlotState>>(EMPTY_SLOTS);

  const uploadMutation = useMutation({
    mutationFn: ({ file, fileKind }: { file: File; fileKind: FileKind }) => uploadsApi.createUpload(file, fileKind),
  });
  const confirmMutation = useMutation({
    mutationFn: ({ uploadId, mapping }: { uploadId: number; mapping: Record<string, string | null> }) =>
      uploadsApi.confirmMapping(uploadId, mapping),
  });
  const ingestMutation = useMutation({
    mutationFn: (uploadId: number) => uploadsApi.ingest(uploadId),
  });

  function selectFile(fileKind: FileKind, file: File) {
    setSlots((current) => ({
      ...current,
      [fileKind]: { status: "uploading", mapping: {} },
    }));
    uploadMutation.mutate(
      { file, fileKind },
      {
        onSuccess: (upload) => {
          setSlots((current) => ({
            ...current,
            [fileKind]: { status: "reviewing", upload, mapping: flattenGuess(upload.guessed_mapping) },
          }));
        },
        onError: (error) => {
          setSlots((current) => ({
            ...current,
            [fileKind]: { status: "idle", mapping: {}, error: messageFor(error, "Couldn't upload that file. Please try again.") },
          }));
        },
      },
    );
  }

  function setMapping(fileKind: FileKind, field: string, sourceColumn: string | null) {
    setSlots((current) => ({
      ...current,
      [fileKind]: {
        ...current[fileKind],
        mapping: { ...current[fileKind].mapping, [field]: sourceColumn },
        confirmResult: undefined,
      },
    }));
  }

  function checkMapping(fileKind: FileKind) {
    const slot = slots[fileKind];
    if (!slot.upload) return;
    confirmMutation.mutate(
      { uploadId: slot.upload.upload_id, mapping: slot.mapping },
      {
        onSuccess: (result) => {
          setSlots((current) => ({
            ...current,
            [fileKind]: { ...current[fileKind], confirmResult: result, status: result.is_valid ? "mapped" : "reviewing" },
          }));
        },
      },
    );
  }

  const bothMapped = slots.customers.status === "mapped" && slots.transactions.status === "mapped";

  function ingest() {
    const uploadId = slots.customers.upload?.upload_id;
    if (!uploadId) return;
    ingestMutation.mutate(uploadId);
  }

  return {
    slots,
    selectFile,
    setMapping,
    checkMapping,
    isUploading: (fileKind: FileKind) => slots[fileKind].status === "uploading",
    isChecking: (fileKind: FileKind) =>
      confirmMutation.isPending && confirmMutation.variables?.uploadId === slots[fileKind].upload?.upload_id,
    bothMapped,
    ingest,
    ingestResult: ingestMutation.data,
    isIngesting: ingestMutation.isPending,
    ingestError: ingestMutation.error ? messageFor(ingestMutation.error, "Couldn't process those files. Please try again.") : undefined,
  };
}
