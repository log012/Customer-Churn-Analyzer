import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { FileDropzone } from "../components/uploads/FileDropzone";
import { IngestSummary } from "../components/uploads/IngestSummary";
import { MappingReviewGrid } from "../components/uploads/MappingReviewGrid";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { useToast } from "../components/ui/Toast";
import { ApiError, businessApi, type FileKind } from "../lib/api";
import { useUploadWizard } from "../lib/uploads";

const SLOT_LABELS: Record<FileKind, { title: string; dropzoneLabel: string }> = {
  customers: { title: "Customers file", dropzoneLabel: "Upload your customer list (CSV)" },
  transactions: { title: "Transactions file", dropzoneLabel: "Upload your order history (CSV)" },
};

export function UploadsPage() {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const wizard = useUploadWizard();

  const runAnalysisMutation = useMutation({
    mutationFn: () => businessApi.createRun(),
    onSuccess: () => navigate("/dashboard"),
    onError: (error) => showToast(error instanceof ApiError ? error.message : "Couldn't run analysis. Please try again.", "error"),
  });

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold text-text">Upload your data</h1>
        <p className="text-sm text-text-muted">
          Choose your customer list and your order history. Any messy dates, currency symbols, or duplicate rows are
          cleaned up automatically.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {(Object.keys(SLOT_LABELS) as FileKind[]).map((fileKind) => {
          const slot = wizard.slots[fileKind];
          const { title, dropzoneLabel } = SLOT_LABELS[fileKind];
          return (
            <Card key={fileKind}>
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-text">{title}</h2>
                {slot.status === "mapped" && <span className="text-sm text-risk-low">Mapped</span>}
              </div>

              {(slot.status === "idle" || slot.status === "uploading") && (
                <FileDropzone
                  label={dropzoneLabel}
                  isUploading={slot.status === "uploading"}
                  error={slot.error}
                  onFileSelected={(file) => wizard.selectFile(fileKind, file)}
                />
              )}

              {(slot.status === "reviewing" || slot.status === "mapped") && slot.upload && (
                <MappingReviewGrid
                  upload={slot.upload}
                  mapping={slot.mapping}
                  onMappingChange={(field, sourceColumn) => wizard.setMapping(fileKind, field, sourceColumn)}
                  confirmResult={slot.confirmResult}
                  onCheckMapping={() => wizard.checkMapping(fileKind)}
                  isChecking={wizard.isChecking(fileKind)}
                />
              )}
            </Card>
          );
        })}
      </div>

      {wizard.bothMapped && !wizard.ingestResult && (
        <Card>
          <h2 className="mb-2 text-sm font-semibold text-text">Both files are mapped</h2>
          <p className="mb-3 text-sm text-text-muted">Ready to bring this data in.</p>
          <Button onClick={wizard.ingest} disabled={wizard.isIngesting}>
            {wizard.isIngesting ? "Bringing in your data..." : "Ingest"}
          </Button>
          {wizard.ingestError && <p className="mt-2 text-sm text-risk-high">{wizard.ingestError}</p>}
        </Card>
      )}

      {wizard.ingestResult && (
        <Card>
          <IngestSummary
            result={wizard.ingestResult}
            onRunAnalysis={() => runAnalysisMutation.mutate()}
            isRunningAnalysis={runAnalysisMutation.isPending}
          />
        </Card>
      )}
    </div>
  );
}
