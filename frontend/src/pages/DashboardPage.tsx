import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, riskTone } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { Skeleton } from "../components/ui/Skeleton";
import { StatCard } from "../components/ui/StatCard";
import { ApiError, businessApi, type ScoreRowOut } from "../lib/api";
import { formatINR } from "../lib/format";

// Same validated palette used everywhere else in the product (risk status
// colors), applied here in fixed order - never reassigned by whatever
// happens to be tallest in a given run.
const RISK_ORDER = ["Low", "Medium", "High"] as const;
const RISK_HEX: Record<string, string> = {
  Low: "#4C9A6A",
  Medium: "#E0A93B",
  High: "#C0392B",
};

const CUSTOMER_COLUMNS: DataTableColumn<ScoreRowOut>[] = [
  { key: "name", header: "Customer" },
  { key: "city", header: "City" },
  {
    key: "risk_level",
    header: "Risk",
    render: (row) => <Badge tone={riskTone(row.risk_level)}>{row.risk_level}</Badge>,
  },
  { key: "risk_score", header: "Score", align: "right" },
  {
    key: "total_spend",
    header: "Total spend",
    align: "right",
    render: (row) => formatINR(row.total_spend),
  },
  { key: "suggested_action", header: "Suggested action" },
];

export function DashboardPage() {
  const navigate = useNavigate();
  const { data, isLoading, error } = useQuery({
    queryKey: ["dashboard"],
    queryFn: businessApi.getDashboard,
    retry: false,
  });

  const topScores = useQuery({
    queryKey: ["scores", data?.run_id, "top20"],
    queryFn: () => businessApi.getRunScores(data!.run_id, { limit: 20, offset: 0 }),
    enabled: !!data,
  });

  if (isLoading) {
    return (
      <div className="flex flex-col gap-6">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
        <Skeleton className="h-72 w-full" />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <Skeleton className="h-64 w-full" />
          <Skeleton className="h-64 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      </div>
    );
  }

  if (error) {
    const isNotFound = error instanceof ApiError && error.status === 404;
    return (
      <EmptyState
        title={isNotFound ? "No analysis has been run yet" : "Something went wrong"}
        description={
          isNotFound
            ? "Upload your customer and order data, then run an analysis to see who's at risk of churning."
            : error.message
        }
        action={
          isNotFound ? <Button onClick={() => navigate("/uploads")}>Go to Uploads</Button> : undefined
        }
      />
    );
  }

  if (!data) return null;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold text-text">Dashboard</h1>
        <p className="text-sm text-text-muted">Analysis as of {data.analysis_date}</p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Total customers" value={data.total_customers} />
        <StatCard label="High risk" value={data.risk_counts.High ?? 0} />
        <StatCard label="Medium risk" value={data.risk_counts.Medium ?? 0} />
        <StatCard label="Revenue at risk" value={formatINR(data.revenue_at_risk)} hint="From high-risk customers" />
      </div>

      <Card>
        <h2 className="mb-3 text-sm font-semibold text-text">Top customers to act on</h2>
        {topScores.data && (
          <DataTable
            columns={CUSTOMER_COLUMNS}
            rows={topScores.data.items}
            getRowKey={(row) => row.customer_id}
            pageSize={20}
            onRowClick={(row) => navigate(`/customers/${row.customer_id}`)}
          />
        )}
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card>
          <h2 className="mb-3 text-sm font-semibold text-text">Risk distribution</h2>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={RISK_ORDER.map((level) => ({ level, count: data.risk_counts[level] ?? 0 }))}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
              <XAxis dataKey="level" tick={{ fill: "var(--color-text-muted)", fontSize: 12 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: "var(--color-text-muted)", fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
              <Tooltip contentStyle={{ background: "var(--color-surface)", border: "1px solid var(--color-border)", borderRadius: 8, fontSize: 12 }} />
              <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                {RISK_ORDER.map((level) => (
                  <Cell key={level} fill={RISK_HEX[level]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Card>

        <Card>
          <h2 className="mb-3 text-sm font-semibold text-text">Revenue at risk by city</h2>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={data.revenue_by_city}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
              <XAxis dataKey="city" tick={{ fill: "var(--color-text-muted)", fontSize: 12 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: "var(--color-text-muted)", fontSize: 12 }} axisLine={false} tickLine={false} tickFormatter={(v) => formatINR(v)} width={70} />
              <Tooltip
                contentStyle={{ background: "var(--color-surface)", border: "1px solid var(--color-border)", borderRadius: 8, fontSize: 12 }}
                formatter={(value) => formatINR(Number(value))}
              />
              <Bar dataKey="revenue" fill="#4A7FB5" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Card>

        <Card>
          <h2 className="mb-3 text-sm font-semibold text-text">Score distribution</h2>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={data.score_histogram}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
              <XAxis dataKey="score" tick={{ fill: "var(--color-text-muted)", fontSize: 12 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: "var(--color-text-muted)", fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
              <Tooltip contentStyle={{ background: "var(--color-surface)", border: "1px solid var(--color-border)", borderRadius: 8, fontSize: 12 }} />
              <Bar dataKey="count" fill="#4A7FB5" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Card>
      </div>
    </div>
  );
}
