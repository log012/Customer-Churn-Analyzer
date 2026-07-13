import { useMemo } from "react";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import type { ConfirmMappingOut, UploadOut } from "../../lib/api";
import { applyMappingToRows, confidenceTone, fieldsFor, statusTone } from "../../lib/uploads";

interface MappingReviewGridProps {
  upload: UploadOut;
  mapping: Record<string, string | null>;
  onMappingChange: (field: string, sourceColumn: string | null) => void;
  confirmResult?: ConfirmMappingOut;
  onCheckMapping: () => void;
  isChecking: boolean;
}

const NOT_MAPPED = "";

export function MappingReviewGrid({
  upload,
  mapping,
  onMappingChange,
  confirmResult,
  onCheckMapping,
  isChecking,
}: MappingReviewGridProps) {
  const fields = fieldsFor(upload.file_kind);
  const previewRows = useMemo(
    () => applyMappingToRows(upload.sample_rows.slice(0, 5), mapping, fields),
    [upload.sample_rows, mapping, fields],
  );

  return (
    <div className="flex flex-col gap-4">
      {upload.applied_saved_template && (
        <div className="rounded-md bg-accent/10 px-3 py-2 text-sm text-accent">
          We recognized this format from your last upload - the mapping below was filled in automatically. You can
          still change anything.
        </div>
      )}

      <div className="overflow-hidden rounded-lg border border-border">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-border bg-surface-muted text-text-muted">
            <tr>
              <th className="px-4 py-2 font-medium">Your column</th>
              <th className="px-4 py-2 font-medium">Maps to</th>
            </tr>
          </thead>
          <tbody>
            {fields.map(({ field, label, required }) => {
              const guess = upload.guessed_mapping[field];
              const result = confirmResult?.results[field];
              return (
                <tr key={field} className="border-b border-border last:border-0 align-top">
                  <td className="px-4 py-2 text-text-muted">
                    {label}
                    {required && <span className="text-risk-high"> *</span>}
                  </td>
                  <td className="px-4 py-2">
                    <div className="flex items-center gap-2">
                      <select
                        className="rounded-md border border-border bg-surface px-2 py-1 text-sm text-text"
                        value={mapping[field] ?? NOT_MAPPED}
                        onChange={(event) => onMappingChange(field, event.target.value || null)}
                      >
                        <option value={NOT_MAPPED}>Not mapped</option>
                        {upload.headers.map((header) => (
                          <option key={header} value={header}>
                            {header}
                          </option>
                        ))}
                      </select>
                      {!confirmResult && guess?.confidence && (
                        <Badge tone={confidenceTone(guess.confidence)}>{guess.confidence} confidence</Badge>
                      )}
                    </div>
                    {result && (
                      <div className="mt-1 flex items-start gap-1.5">
                        <Badge tone={statusTone(result.status)}>{result.status}</Badge>
                        <span className="text-xs text-text-muted">{result.message}</span>
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div>
        <p className="mb-2 text-xs font-medium text-text-muted">Preview (first 5 rows, after mapping)</p>
        <div className="overflow-x-auto rounded-lg border border-border">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-surface-muted text-text-muted">
              <tr>
                {fields.map(({ field, label }) => (
                  <th key={field} className="whitespace-nowrap px-3 py-1.5 font-medium">
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {previewRows.map((row, i) => (
                <tr key={i} className="border-b border-border last:border-0">
                  {fields.map(({ field }) => (
                    <td key={field} className="whitespace-nowrap px-3 py-1.5 text-text">
                      {row[field] === null || row[field] === undefined ? (
                        <span className="text-text-muted">-</span>
                      ) : (
                        String(row[field])
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <Button onClick={onCheckMapping} disabled={isChecking} className="self-start">
        {isChecking ? "Checking..." : "Check this mapping"}
      </Button>
    </div>
  );
}
