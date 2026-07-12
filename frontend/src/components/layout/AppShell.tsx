import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../../auth/AuthContext";
import { Button } from "../ui/Button";

const NAV_ITEMS = [
  { to: "/dashboard", label: "Dashboard" },
  { to: "/customers", label: "Customers" },
  { to: "/uploads", label: "Uploads" },
  { to: "/history", label: "History" },
  { to: "/settings", label: "Settings" },
];

export function AppShell() {
  const { user, businesses, logout } = useAuth();
  const activeBusiness = businesses[0];

  return (
    <div className="flex min-h-screen">
      <aside className="flex w-56 shrink-0 flex-col border-r border-border bg-surface p-4">
        <div className="mb-6">
          <p className="truncate text-sm font-semibold text-text">
            {activeBusiness?.business_name ?? "Customer Churn Analyzer"}
          </p>
          <p className="truncate text-xs text-text-muted">{user?.email}</p>
        </div>
        <nav className="flex flex-1 flex-col gap-1">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                `rounded-md px-3 py-2 text-sm ${
                  isActive
                    ? "bg-accent/10 font-medium text-accent"
                    : "text-text-muted hover:bg-surface-muted"
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <Button variant="secondary" onClick={() => void logout()}>
          Log out
        </Button>
      </aside>
      <main className="flex-1 overflow-y-auto bg-surface-muted p-8">
        <Outlet />
      </main>
    </div>
  );
}
