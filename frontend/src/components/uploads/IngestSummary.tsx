import { Button } from "../ui/Button";
import type { IngestResultOut } from "../../lib/api";
import { describeIngestResult } from "../../lib/uploads";

interface IngestSummaryProps {
  result: IngestResultOut;
  onRunAnalysis: () => void;
  isRunningAnalysis: boolean;
}

export function IngestSummary({ result, onRunAnalysis, isRunningAnalysis }: IngestSummaryProps) {
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm font-medium text-text">Your files are in.</p>
      <ul className="list-disc pl-5 text-sm text-text-muted">
        {describeIngestResult(result).map((line, i) => (
          <li key={i}>{line}</li>
        ))}
      </ul>
      <Button onClick={onRunAnalysis} disabled={isRunningAnalysis} className="self-start">
        {isRunningAnalysis ? "Analyzing..." : "Run analysis now"}
      </Button>
    </div>
  );
}
