import type { MutationApi, Snapshot } from "./types";

/**
 * Optimistic mutation behaviour contract (black-box tested via npm test).
 *
 * On API failure the UI state must roll back to the exact pre-mutation snapshot
 * and surface a non-null error. On success the optimistic placeholder is
 * replaced with the authoritative server record.
 */

export async function applyOptimisticReserve(
  snapshot: Snapshot,
  slotId: number,
  userId: number,
  api: MutationApi
): Promise<Snapshot> {
  const placeholderId = -1;
  const optimistic: Snapshot = {
    slots: snapshot.slots.map((s) =>
      s.id === slotId
        ? { ...s, booked: s.booked + 1, remaining: s.remaining - 1 }
        : s
    ),
    reservations: [
      ...snapshot.reservations,
      {
        id: placeholderId,
        slot_id: slotId,
        user_id: userId,
        status: "confirmed",
        note: "",
        created_at: "",
      },
    ],
    error: null,
  };

  try {
    const result = await api.commit();
    const record = result.reservation;
    return {
      ...optimistic,
      reservations: optimistic.reservations.map((r) =>
        r.id === placeholderId && record ? record : r
      ),
      error: null,
    };
  } catch {
    // BUG-4: optimistic state is kept even though the server rejected the
    // request. The UI keeps showing a phantom reservation and a decremented
    // remaining count until the next manual reload.
    return { ...optimistic, error: "request_failed" };
  }
}

export async function applyOptimisticCancel(
  snapshot: Snapshot,
  resId: number,
  api: MutationApi
): Promise<Snapshot> {
  const target = snapshot.reservations.find((r) => r.id === resId);
  if (!target) return { ...snapshot, error: "reservation_not_found" };

  const optimistic: Snapshot = {
    slots: snapshot.slots.map((s) =>
      s.id === target.slot_id
        ? { ...s, booked: Math.max(0, s.booked - 1), remaining: s.capacity - Math.max(0, s.booked - 1) }
        : s
    ),
    reservations: snapshot.reservations.filter((r) => r.id !== resId),
    error: null,
  };

  try {
    await api.commit();
    return optimistic;
  } catch {
    // BUG-4: no rollback on cancellation failure either.
    return { ...optimistic, error: "request_failed" };
  }
}
