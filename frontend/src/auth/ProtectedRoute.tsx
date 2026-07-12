import { Navigate, Outlet } from "react-router-dom";
import { useAuth } from "./AuthContext";
import { Skeleton } from "../components/ui/Skeleton";

/** Renders a loading state (never a redirect) until the /auth/me check has
 * actually resolved - redirecting before that resolves is the classic
 * "hard refresh kicks you to /login even though you're still logged in"
 * bug, since `user` starts null on every fresh page load regardless of
 * whether the cookie session is actually still valid. */
export function ProtectedRoute() {
  const { user, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 p-8">
        <Skeleton className="h-4 w-48" />
        <Skeleton className="h-4 w-32" />
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  return <Outlet />;
}
