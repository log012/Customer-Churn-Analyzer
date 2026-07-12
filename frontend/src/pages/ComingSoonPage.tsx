import { EmptyState } from "../components/ui/EmptyState";

interface ComingSoonPageProps {
  title: string;
}

/** A real page replaces this in a later phase (Dashboard/Customers/History
 * in Phase 6-7, Uploads' wizard UI in Phase 7, Settings in Phase 8) - this
 * phase only needs the route/nav wired up so the shell is navigable. */
export function ComingSoonPage({ title }: ComingSoonPageProps) {
  return (
    <div>
      <h1 className="mb-6 text-xl font-semibold text-text">{title}</h1>
      <EmptyState title="Coming soon" description="This page is being built in a later phase." />
    </div>
  );
}
