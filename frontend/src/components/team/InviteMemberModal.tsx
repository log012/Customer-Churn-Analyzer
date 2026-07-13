import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button } from "../ui/Button";
import { Modal } from "../ui/Modal";
import { useToast } from "../ui/Toast";
import { ApiError, teamApi, type TeamRole } from "../../lib/api";

interface InviteMemberModalProps {
  open: boolean;
  onClose: () => void;
}

export function InviteMemberModal({ open, onClose }: InviteMemberModalProps) {
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState<TeamRole>("viewer");
  const [temporaryPassword, setTemporaryPassword] = useState<string | null>(null);

  const inviteMutation = useMutation({
    mutationFn: () => teamApi.invite({ email, full_name: fullName, role }),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["team", "members"] });
      if (result.temporary_password) {
        setTemporaryPassword(result.temporary_password);
      } else {
        showToast("Added as a member - they can log in with their existing password.", "success");
        handleClose();
      }
    },
    onError: (error) => {
      showToast(error instanceof ApiError ? error.message : "Couldn't invite that person. Please try again.", "error");
    },
  });

  function handleClose() {
    setEmail("");
    setFullName("");
    setRole("viewer");
    setTemporaryPassword(null);
    onClose();
  }

  return (
    <Modal open={open} onClose={handleClose} title="Invite a team member">
      {temporaryPassword ? (
        <div className="flex flex-col gap-3">
          <p className="text-sm text-text">
            Share this temporary password with them - it won't be shown again.
          </p>
          <code className="rounded-md bg-surface-muted px-3 py-2 text-sm text-text">{temporaryPassword}</code>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => navigator.clipboard.writeText(temporaryPassword)}>
              Copy
            </Button>
            <Button onClick={handleClose}>Done</Button>
          </div>
        </div>
      ) : (
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            inviteMutation.mutate();
          }}
        >
          <label className="flex flex-col gap-1 text-sm text-text">
            Email
            <input
              type="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className="rounded-md border border-border px-3 py-2 text-sm outline-none focus:border-accent"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm text-text">
            Full name
            <input
              required
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              className="rounded-md border border-border px-3 py-2 text-sm outline-none focus:border-accent"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm text-text">
            Role
            <select
              value={role}
              onChange={(event) => setRole(event.target.value as TeamRole)}
              className="rounded-md border border-border bg-surface px-3 py-2 text-sm text-text"
            >
              <option value="owner">Owner</option>
              <option value="analyst">Analyst</option>
              <option value="viewer">Viewer</option>
            </select>
          </label>
          <Button type="submit" disabled={inviteMutation.isPending}>
            {inviteMutation.isPending ? "Inviting..." : "Send invite"}
          </Button>
        </form>
      )}
    </Modal>
  );
}
