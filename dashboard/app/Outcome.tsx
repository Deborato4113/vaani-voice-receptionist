import type { Outcome } from "@/lib/data";

const LABEL: Record<Outcome, string> = {
  booked: "Booked",
  rescheduled: "Moved",
  cancelled: "Cancelled",
  transferred: "Wants a person",
  error: "Failed",
  "no booking": "No booking",
  "info only": "Question",
};

export function OutcomeTag({ outcome }: { outcome: Outcome }) {
  return <span className={`tag ${outcome.replace(" ", "-")}`}>{LABEL[outcome]}</span>;
}
