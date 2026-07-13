import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { InviteMemberModal } from "../components/team/InviteMemberModal";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { DataTable, type DataTableColumn } from "../components/ui/DataTable";
import { Skeleton } from "../components/ui/Skeleton";
import { useToast } from "../components/ui/Toast";
import { ApiError, authApi, teamApi, type AuditLogEntryOut, type SessionOut, type TeamMemberOut, type TeamRole } from "../lib/api";

// Role and risk are unrelated domains that happen to share Badge's Tone
// union - deliberately not riskTone() (owner/analyst/viewer has no notion
// of "bad"), just a fixed, arbitrary-but-consistent color per role.
const ROLE_TONE: Record<TeamRole, "low" | "medium" | "high" | "neutral"> = {
  owner: "medium",
  analyst: "low",
  viewer: "neutral",
};

export function SettingsPage() {
  const { businesses } = useAuth();
  const isOwner = businesses[0]?.role === "owner";

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-xl font-semibold text-text">Settings</h1>
      <BusinessProfileSection />
      <TeamSection isOwner={isOwner} />
      <AccountSection />
      {isOwner && <AuditLogSection />}
    </div>
  );
}

function BusinessProfileSection() {
  const { businesses } = useAuth();
  const membersQuery = useQuery({ queryKey: ["team", "members"], queryFn: teamApi.listMembers });

  return (
    <Card>
      <h2 className="mb-3 text-sm font-semibold text-text">Business profile</h2>
      <p className="text-sm text-text">{businesses[0]?.business_name}</p>
      <p className="text-sm text-text-muted">
        {membersQuery.data ? `${membersQuery.data.length} team member${membersQuery.data.length === 1 ? "" : "s"}` : "..."}
      </p>
    </Card>
  );
}

function TeamSection({ isOwner }: { isOwner: boolean }) {
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const [isInviteOpen, setIsInviteOpen] = useState(false);
  const membersQuery = useQuery({ queryKey: ["team", "members"], queryFn: teamApi.listMembers });

  const changeRoleMutation = useMutation({
    mutationFn: ({ businessUserId, role }: { businessUserId: number; role: TeamRole }) =>
      teamApi.changeRole(businessUserId, role),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["team", "members"] }),
    onError: (error) => showToast(error instanceof ApiError ? error.message : "Couldn't change that role.", "error"),
  });

  const removeMutation = useMutation({
    mutationFn: (businessUserId: number) => teamApi.removeMember(businessUserId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["team", "members"] }),
    onError: (error) => showToast(error instanceof ApiError ? error.message : "Couldn't remove that member.", "error"),
  });

  const columns: DataTableColumn<TeamMemberOut>[] = [
    { key: "full_name", header: "Name" },
    { key: "email", header: "Email" },
    {
      key: "role",
      header: "Role",
      render: (row) =>
        isOwner ? (
          <select
            value={row.role}
            onChange={(event) =>
              changeRoleMutation.mutate({ businessUserId: row.business_user_id, role: event.target.value as TeamRole })
            }
            className="rounded-md border border-border bg-surface px-2 py-1 text-sm text-text"
          >
            <option value="owner">Owner</option>
            <option value="analyst">Analyst</option>
            <option value="viewer">Viewer</option>
          </select>
        ) : (
          <Badge tone={ROLE_TONE[row.role]}>{row.role}</Badge>
        ),
    },
    ...(isOwner
      ? [
          {
            key: "business_user_id" as const,
            header: "",
            render: (row: TeamMemberOut) => (
              <Button
                variant="danger"
                onClick={() => {
                  if (window.confirm(`Remove ${row.full_name} from the team?`)) {
                    removeMutation.mutate(row.business_user_id);
                  }
                }}
              >
                Remove
              </Button>
            ),
          },
        ]
      : []),
  ];

  return (
    <Card>
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-text">Team</h2>
        {isOwner && <Button onClick={() => setIsInviteOpen(true)}>Invite member</Button>}
      </div>
      {membersQuery.isLoading ? (
        <Skeleton className="h-32 w-full" />
      ) : (
        <DataTable
          columns={columns}
          rows={membersQuery.data ?? []}
          getRowKey={(row) => row.business_user_id}
        />
      )}
      <InviteMemberModal open={isInviteOpen} onClose={() => setIsInviteOpen(false)} />
    </Card>
  );
}

function AccountSection() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const changePasswordMutation = useMutation({
    mutationFn: () => authApi.changePassword({ current_password: currentPassword, new_password: newPassword }),
    onSuccess: async () => {
      showToast("Password changed. Please log in again.", "success");
      await logout();
      navigate("/login");
    },
    onError: (error) =>
      showToast(error instanceof ApiError ? error.message : "Couldn't change your password.", "error"),
  });

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (newPassword !== confirmPassword) {
      showToast("New passwords don't match.", "error");
      return;
    }
    changePasswordMutation.mutate();
  }

  const sessionsQuery = useQuery({ queryKey: ["sessions"], queryFn: authApi.listSessions });
  const revokeMutation = useMutation({
    mutationFn: (id: number) => authApi.revokeSession(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["sessions"] }),
    onError: (error) => showToast(error instanceof ApiError ? error.message : "Couldn't revoke that session.", "error"),
  });

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <h2 className="mb-3 text-sm font-semibold text-text">Change password</h2>
        <form onSubmit={handleSubmit} className="flex max-w-sm flex-col gap-4">
          <label className="flex flex-col gap-1 text-sm text-text">
            Current password
            <input
              type="password"
              required
              value={currentPassword}
              onChange={(event) => setCurrentPassword(event.target.value)}
              className="rounded-md border border-border px-3 py-2 text-sm outline-none focus:border-accent"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm text-text">
            New password
            <input
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              className="rounded-md border border-border px-3 py-2 text-sm outline-none focus:border-accent"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm text-text">
            Confirm new password
            <input
              type="password"
              required
              minLength={8}
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              className="rounded-md border border-border px-3 py-2 text-sm outline-none focus:border-accent"
            />
          </label>
          <Button type="submit" disabled={changePasswordMutation.isPending} className="self-start">
            {changePasswordMutation.isPending ? "Changing..." : "Change password"}
          </Button>
        </form>
      </Card>

      <Card>
        <h2 className="mb-3 text-sm font-semibold text-text">Active sessions</h2>
        {sessionsQuery.isLoading ? (
          <Skeleton className="h-16 w-full" />
        ) : (
          <ul className="flex flex-col gap-2">
            {(sessionsQuery.data ?? []).map((session: SessionOut) => (
              <li key={session.id} className="flex items-center justify-between rounded-md border border-border px-3 py-2 text-sm">
                <div>
                  <p className="text-text">
                    Started {new Date(session.created_at).toLocaleString()}
                    {session.is_current && (
                      <span className="ml-2">
                        <Badge tone="low">This device</Badge>
                      </span>
                    )}
                  </p>
                  <p className="text-xs text-text-muted">Expires {new Date(session.expires_at).toLocaleString()}</p>
                </div>
                <Button variant="secondary" onClick={() => revokeMutation.mutate(session.id)}>
                  Revoke
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function AuditLogSection() {
  const auditLogQuery = useQuery({ queryKey: ["team", "audit-log"], queryFn: teamApi.getAuditLog });

  return (
    <Card>
      <h2 className="mb-3 text-sm font-semibold text-text">Activity log</h2>
      {auditLogQuery.isLoading ? (
        <Skeleton className="h-32 w-full" />
      ) : (
        <ul className="flex flex-col gap-2">
          {(auditLogQuery.data ?? []).map((entry: AuditLogEntryOut) => (
            <li key={entry.id} className="rounded-md border border-border px-3 py-2 text-sm">
              <p className="text-text">{entry.detail}</p>
              <p className="text-xs text-text-muted">
                {entry.user_email ?? "Unknown"} - {new Date(entry.created_at).toLocaleString()}
              </p>
            </li>
          ))}
          {(auditLogQuery.data ?? []).length === 0 && <p className="text-sm text-text-muted">No activity yet.</p>}
        </ul>
      )}
    </Card>
  );
}
