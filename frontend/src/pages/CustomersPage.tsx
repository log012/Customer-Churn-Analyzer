import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { Bar, BarChart, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, riskTone } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { Gauge } from "../components/ui/Gauge";
import { Skeleton } from "../components/ui/Skeleton";
import { ApiError, businessApi, type CustomerDetailOut, type ScoreRowOut } from "../lib/api";
import { formatINR } from "../lib/format";

const PAGE_SIZE = 20;

// Same completed/cancelled/refunded triad already validated for the Stage A
// (streamlit_demo) purchase-history chart - reused as-is for visual
// consistency across the product.
const STATUS_COLORS: Record<string, string> = {
  completed: "#4C9A6A",
  cancelled: "#4A7FB5",
  refunded: "#C0392B",
};

const RISK_LEVELS = ["Low", "Medium", "High"] as const;

const COLUMNS: DataTableColumn<ScoreRowOut>[] = [
  { key: "name", header: "Customer" },
  { key: "city", header: "City" },
  { key: "risk_level", header: "Risk", render: (row) => <Badge tone={riskTone(row.risk_level)}>{row.risk_level}</Badge> },
  { key: "risk_score", header: "Score", align: "right" },
  { key: "total_spend", header: "Total spend", align: "right", render: (row) => formatINR(row.total_spend) },
];

export function CustomersPage() {
  const navigate = useNavigate();
  const { customerId } = useParams<{ customerId?: string }>();

  const [riskLevel, setRiskLevel] = useState<string>("");
  const [city, setCity] = useState<string>("");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);

  // Debounce free-text search so every keystroke doesn't fire a request.
  useEffect(() => {
    const timeout = setTimeout(() => setSearch(searchInput), 300);
    return () => clearTimeout(timeout);
  }, [searchInput]);

  useEffect(() => {
    setOffset(0);
  }, [riskLevel, city, search]);

  const dashboard = useQuery({ queryKey: ["dashboard"], queryFn: businessApi.getDashboard, retry: false });
  const runId = dashboard.data?.run_id;

  const scores = useQuery({
    queryKey: ["scores", runId, riskLevel, city, search, offset],
    queryFn: () =>
      businessApi.getRunScores(runId!, {
        riskLevel: riskLevel || undefined,
        city: city || undefined,
        search: search || undefined,
        limit: PAGE_SIZE,
        offset,
      }),
    enabled: !!runId,
  });

  const detail = useQuery({
    queryKey: ["customer", customerId],
    queryFn: () => businessApi.getCustomer(Number(customerId)),
    enabled: !!customerId,
  });

  if (dashboard.isLoading) return <Skeleton className="h-96 w-full" />;

  if (dashboard.error) {
    const isNotFound = dashboard.error instanceof ApiError && dashboard.error.status === 404;
    return (
      <EmptyState
        title={isNotFound ? "No analysis has been run yet" : "Something went wrong"}
        description={isNotFound ? "Upload your data and run an analysis to see your customers here." : dashboard.error.message}
        action={isNotFound ? <Button onClick={() => navigate("/uploads")}>Go to Uploads</Button> : undefined}
      />
    );
  }

  const cities = (dashboard.data?.revenue_by_city ?? []).map((c) => c.city);
  const total = scores.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const currentPage = Math.floor(offset / PAGE_SIZE);

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-xl font-semibold text-text">Customers</h1>

      <Card className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-sm text-text-muted">
          Risk level
          <select
            className="rounded-md border border-border bg-surface px-3 py-1.5 text-text"
            value={riskLevel}
            onChange={(e) => setRiskLevel(e.target.value)}
          >
            <option value="">All</option>
            {RISK_LEVELS.map((level) => (
              <option key={level} value={level}>{level}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm text-text-muted">
          City
          <select
            className="rounded-md border border-border bg-surface px-3 py-1.5 text-text"
            value={city}
            onChange={(e) => setCity(e.target.value)}
          >
            <option value="">All</option>
            {cities.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-1 flex-col gap-1 text-sm text-text-muted min-w-[200px]">
          Search by name
          <input
            className="rounded-md border border-border bg-surface px-3 py-1.5 text-text"
            placeholder="e.g. Priya"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
          />
        </label>
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Card>
            {scores.isLoading ? (
              <Skeleton className="h-64 w-full" />
            ) : (
              <>
                <DataTable
                  columns={COLUMNS}
                  rows={scores.data?.items ?? []}
                  getRowKey={(row) => row.customer_id}
                  pageSize={PAGE_SIZE}
                  onRowClick={(row) => navigate(`/customers/${row.customer_id}`)}
                />
                {pageCount > 1 && (
                  <div className="mt-3 flex items-center justify-between text-sm text-text-muted">
                    <span>
                      Page {currentPage + 1} of {pageCount} ({total} customers)
                    </span>
                    <div className="flex gap-2">
                      <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
                        Previous
                      </Button>
                      <Button
                        variant="secondary"
                        disabled={currentPage >= pageCount - 1}
                        onClick={() => setOffset(offset + PAGE_SIZE)}
                      >
                        Next
                      </Button>
                    </div>
                  </div>
                )}
              </>
            )}
          </Card>
        </div>

        <div>
          {!customerId && (
            <EmptyState title="No customer selected" description="Click a customer in the list to see their details." />
          )}
          {customerId && detail.isLoading && <Skeleton className="h-96 w-full" />}
          {customerId && detail.data && <CustomerDetailPanel customer={detail.data} />}
        </div>
      </div>
    </div>
  );
}

function CustomerDetailPanel({ customer }: { customer: CustomerDetailOut }) {
  const chartData = customer.transactions.map((t) => ({ ...t, label: t.order_date }));
  const sparklineData = customer.score_history.map((h) => ({ ...h, label: h.analysis_date }));

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <h2 className="text-base font-semibold text-text">{customer.name}</h2>
        <p className="text-sm text-text-muted">{customer.city} - {customer.plan} plan</p>
        <p className="text-xs text-text-muted">Customer for {customer.tenure_days} days</p>

        {customer.risk_score !== null && customer.risk_level !== null && (
          <div className="mt-4 flex justify-center">
            <Gauge value={customer.risk_score} riskLevel={customer.risk_level} />
          </div>
        )}

        {customer.suggested_action && (
          <p className="mt-3 rounded-md bg-surface-muted p-3 text-sm text-text">{customer.suggested_action}</p>
        )}

        {customer.why.length > 0 && (
          <ul className="mt-3 list-disc pl-5 text-sm text-text-muted">
            {customer.why.map((reason, i) => (
              <li key={i}>{reason}</li>
            ))}
          </ul>
        )}
      </Card>

      {chartData.length > 0 && (
        <Card>
          <h3 className="mb-2 text-sm font-semibold text-text">Purchase history</h3>
          <ResponsiveContainer width="100%" height={160}>
            <BarChart data={chartData}>
              <XAxis dataKey="label" tick={{ fill: "var(--color-text-muted)", fontSize: 10 }} axisLine={false} tickLine={false} />
              <YAxis hide />
              <Tooltip
                contentStyle={{ background: "var(--color-surface)", border: "1px solid var(--color-border)", borderRadius: 8, fontSize: 12 }}
                formatter={(value) => formatINR(Number(value))}
              />
              <Bar dataKey="amount" radius={[3, 3, 0, 0]}>
                {chartData.map((row, i) => (
                  <Cell key={i} fill={STATUS_COLORS[row.status] ?? "#4A7FB5"} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          {/* Color here is categorical (status), not magnitude - a legend is
              required so it isn't color-alone identity (dataviz non-negotiable). */}
          <div className="mt-2 flex gap-4 text-xs text-text-muted">
            {Object.entries(STATUS_COLORS)
              .filter(([status]) => customer.transactions.some((t) => t.status === status))
              .map(([status, color]) => (
                <span key={status} className="flex items-center gap-1.5">
                  <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: color }} />
                  {status}
                </span>
              ))}
          </div>
        </Card>
      )}

      {sparklineData.length > 1 && (
        <Card>
          <h3 className="mb-2 text-sm font-semibold text-text">Risk score over time</h3>
          <ResponsiveContainer width="100%" height={60}>
            <LineChart data={sparklineData}>
              <Line type="monotone" dataKey="risk_score" stroke="#4A7FB5" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </Card>
      )}
    </div>
  );
}
