import { useQuery } from "@tanstack/react-query";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card } from "../components/ui/Card";
import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { Skeleton } from "../components/ui/Skeleton";
import { businessApi, type RunOut } from "../lib/api";
import { formatINR } from "../lib/format";

const COLUMNS: DataTableColumn<RunOut>[] = [
  { key: "analysis_date", header: "Analysis date" },
  { key: "low", header: "Low", align: "right" },
  { key: "medium", header: "Medium", align: "right" },
  { key: "high", header: "High", align: "right" },
  { key: "revenue_at_risk", header: "Revenue at risk", align: "right", render: (row) => formatINR(row.revenue_at_risk) },
];

export function HistoryPage() {
  const { data, isLoading } = useQuery({ queryKey: ["history"], queryFn: businessApi.getHistory });

  if (isLoading) return <Skeleton className="h-96 w-full" />;

  if (!data || data.length === 0) {
    return (
      <EmptyState
        title="No analysis history yet"
        description="Run an analysis from the Uploads page to start tracking trends over time."
      />
    );
  }

  // Runs come back newest-first (queries.run_history_with_revenue) - charts
  // read left-to-right as time passing, so reverse for the trend lines only.
  const chronological = [...data].reverse();

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-xl font-semibold text-text">Is churn getting better or worse?</h1>

      <Card>
        <DataTable columns={COLUMNS} rows={data} getRowKey={(row) => row.run_id} pageSize={10} />
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="mb-3 text-sm font-semibold text-text">High-risk customers over time</h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={chronological}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
              <XAxis dataKey="analysis_date" tick={{ fill: "var(--color-text-muted)", fontSize: 12 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: "var(--color-text-muted)", fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
              <Tooltip contentStyle={{ background: "var(--color-surface)", border: "1px solid var(--color-border)", borderRadius: 8, fontSize: 12 }} />
              <Line type="monotone" dataKey="high" stroke="#C0392B" strokeWidth={2} dot={{ r: 3 }} />
            </LineChart>
          </ResponsiveContainer>
        </Card>

        <Card>
          <h2 className="mb-3 text-sm font-semibold text-text">Revenue at risk over time</h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={chronological}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
              <XAxis dataKey="analysis_date" tick={{ fill: "var(--color-text-muted)", fontSize: 12 }} axisLine={false} tickLine={false} />
              <YAxis
                tick={{ fill: "var(--color-text-muted)", fontSize: 12 }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v) => formatINR(v)}
                width={80}
              />
              <Tooltip
                contentStyle={{ background: "var(--color-surface)", border: "1px solid var(--color-border)", borderRadius: 8, fontSize: 12 }}
                formatter={(value) => formatINR(Number(value))}
              />
              <Line type="monotone" dataKey="revenue_at_risk" stroke="#4A7FB5" strokeWidth={2} dot={{ r: 3 }} />
            </LineChart>
          </ResponsiveContainer>
        </Card>
      </div>
    </div>
  );
}
