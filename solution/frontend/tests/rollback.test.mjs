// Black-box behaviour test for optimistic UI rollback (BUG-4).
// Only the public mutation contract is exercised: given a snapshot and a
// failing API commit, the returned snapshot must equal the pre-mutation state.
// No source-code inspection, no DOM class names, no lock types.
import assert from "node:assert/strict";
import { applyOptimisticReserve, applyOptimisticCancel } from "../dist-test/bookingClient.js";

const baseSnapshot = {
  slots: [
    {
      id: 1,
      service: "Career coaching",
      starts_at: "2026-12-30T16:00:00Z",
      local_start: "2026-12-31T00:00:00Z",
      local_date: "2026-12-31",
      duration_min: 30,
      capacity: 1,
      booked: 0,
      remaining: 1,
    },
  ],
  reservations: [],
  error: null,
};

// Case 1: reservation rejected with 409 -> rollback to exact pre-mutation state
{
  const failingApi = { commit: async () => { throw new Error("409 slot_full"); } };
  const out = await applyOptimisticReserve(baseSnapshot, 1, 1, failingApi);
  assert.equal(out.slots[0].booked, 0, "booked must roll back to 0");
  assert.equal(out.slots[0].remaining, 1, "remaining must roll back to 1");
  assert.equal(out.reservations.length, 0, "optimistic reservation must be removed");
  assert.ok(out.error, "error must be surfaced");
  console.log("PASS reserve-failure-rollback");
}

// Case 2: cancellation rejected with 409 -> rollback to exact pre-mutation state
{
  const cancelledSnapshot = {
    slots: [{ ...baseSnapshot.slots[0], booked: 1, remaining: 0 }],
    reservations: [
      { id: 42, slot_id: 1, user_id: 1, status: "confirmed", note: "", created_at: "" },
    ],
    error: null,
  };
  const failingApi = { commit: async () => { throw new Error("409 already_cancelled"); } };
  const out = await applyOptimisticCancel(cancelledSnapshot, 42, failingApi);
  assert.equal(out.slots[0].booked, 1, "booked must roll back to 1");
  assert.equal(out.slots[0].remaining, 0, "remaining must roll back to 0");
  assert.equal(out.reservations.length, 1, "reservation must be restored");
  assert.equal(out.reservations[0].id, 42);
  assert.ok(out.error, "error must be surfaced");
  console.log("PASS cancel-failure-rollback");
}

// Case 3: successful mutation -> authoritative server record applied
{
  const okApi = {
    commit: async () => ({
      reservation: { id: 99, slot_id: 1, user_id: 1, status: "confirmed", note: "", created_at: "2026-12-28T00:00:00Z" },
    }),
  };
  const out = await applyOptimisticReserve(baseSnapshot, 1, 1, okApi);
  assert.equal(out.slots[0].booked, 1);
  assert.equal(out.reservations.length, 1);
  assert.equal(out.reservations[0].id, 99);
  assert.equal(out.error, null);
  console.log("PASS reserve-success-commit");
}
