import { useRef, useState, type DragEvent } from "react";

interface FileDropzoneProps {
  label: string;
  onFileSelected: (file: File) => void;
  isUploading: boolean;
  error?: string;
}

export function FileDropzone({ label, onFileSelected, isUploading, error }: FileDropzoneProps) {
  const [isDragOver, setIsDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDragOver(false);
    const file = event.dataTransfer.files[0];
    if (file) onFileSelected(file);
  }

  return (
    <div>
      <div
        role="button"
        tabIndex={0}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(event) => event.key === "Enter" && inputRef.current?.click()}
        onDragOver={(event) => {
          event.preventDefault();
          setIsDragOver(true);
        }}
        onDragLeave={() => setIsDragOver(false)}
        onDrop={handleDrop}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-8 text-center transition-colors ${
          isDragOver ? "border-accent bg-accent/5" : "border-border hover:bg-surface-muted"
        }`}
      >
        <p className="text-sm font-medium text-text">{isUploading ? "Uploading..." : label}</p>
        <p className="mt-1 text-xs text-text-muted">Drag and drop a CSV file here, or click to choose one</p>
        <input
          ref={inputRef}
          type="file"
          accept=".csv"
          className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) onFileSelected(file);
            event.target.value = "";
          }}
        />
      </div>
      {error && <p className="mt-2 text-sm text-risk-high">{error}</p>}
    </div>
  );
}
