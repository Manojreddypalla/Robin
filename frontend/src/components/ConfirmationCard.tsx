import { ShieldAlert } from "lucide-react";
import type { PendingConfirmation } from "../types";

export function ConfirmationCard({
  confirmation,
  busy,
  onDecision,
}: {
  confirmation: PendingConfirmation;
  busy: boolean;
  onDecision: (approved: boolean) => void;
}) {
  return (
    <div
      className="card"
      style={{
        borderColor: "rgba(250, 204, 21, 0.45)",
        background: "rgba(250, 204, 21, 0.06)",
        maxWidth: 880,
        margin: "0 auto",
        width: "100%",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600, color: "#facc15" }}>
        <ShieldAlert size={18} />
        <span>Confirmation Required: {confirmation.tool_name}</span>
      </div>
      <p style={{ margin: "8px 0", fontSize: "0.86rem", color: "var(--text-secondary)" }}>
        {confirmation.summary}
      </p>
      <div style={{ display: "flex", gap: 8 }}>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => onDecision(true)}>
          Approve & Execute
        </button>
        <button type="button" className="btn btn-danger" disabled={busy} onClick={() => onDecision(false)}>
          Reject
        </button>
      </div>
    </div>
  );
}
