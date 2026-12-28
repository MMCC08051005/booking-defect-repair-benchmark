import { useCallback, useEffect, useState } from "react";
import {
  fetchReservations,
  fetchSlots,
  fetchUsers,
  postCancel,
  postReservation,
  searchBookings,
} from "./api";
import { applyOptimisticCancel, applyOptimisticReserve } from "./bookingClient";
import type { Reservation, Slot, Snapshot, User } from "./types";

export default function App() {
  const [date, setDate] = useState("2026-12-31");
  const [tz, setTz] = useState("Asia/Shanghai");
  const [userId, setUserId] = useState(1);
  const [query, setQuery] = useState("");
  const [users, setUsers] = useState<User[]>([]);
  const [snapshot, setSnapshot] = useState<Snapshot>({
    slots: [],
    reservations: [],
    error: null,
  });
  const [searchResults, setSearchResults] = useState<Array<Record<string, unknown>>>([]);

  const reload = useCallback(async (d: string, z: string) => {
    const [slots, reservations, allUsers] = await Promise.all([
      fetchSlots(d, z),
      fetchReservations(),
      fetchUsers(),
    ]);
    setUsers(allUsers);
    setSnapshot({ slots, reservations, error: null });
  }, []);

  useEffect(() => {
    reload(date, tz).catch((e) =>
      setSnapshot((s) => ({ ...s, error: String(e) }))
    );
  }, [date, tz, reload]);

  async function onReserve(slot: Slot) {
    const next = await applyOptimisticReserve(snapshot, slot.id, userId, {
      commit: async () => ({ reservation: await postReservation(slot.id, userId, "") }),
    });
    setSnapshot(next);
    if (!next.error) await reload(date, tz);
  }

  async function onCancel(reservation: Reservation) {
    const next = await applyOptimisticCancel(snapshot, reservation.id, {
      commit: async () => ({ cancelledId: await postCancel(reservation.id).then((r) => r.id) }),
    });
    setSnapshot(next);
    if (!next.error) await reload(date, tz);
  }

  async function onSearch() {
    setSearchResults(await searchBookings(query));
  }

  return (
    <main>
      <h1>Booking Console</h1>
      <section>
        <label>
          Date <input value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label>
          Timezone <input value={tz} onChange={(e) => setTz(e.target.value)} />
        </label>
        <label>
          User
          <select value={userId} onChange={(e) => setUserId(Number(e.target.value))}>
            {users.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
              </option>
            ))}
          </select>
        </label>
        <button onClick={() => reload(date, tz)}>Refresh</button>
      </section>

      {snapshot.error && <p role="alert">{snapshot.error}</p>}

      <h2>Calendar</h2>
      <ul>
        {snapshot.slots.map((s) => (
          <li key={s.id}>
            <span>{s.local_start}</span> — {s.service} — remaining {s.remaining}/{s.capacity}
            <button onClick={() => onReserve(s)}>Reserve</button>
          </li>
        ))}
      </ul>

      <h2>My reservations</h2>
      <ul>
        {snapshot.reservations
          .filter((r) => r.user_id === userId && r.status === "confirmed")
          .map((r) => (
            <li key={r.id}>
              Reservation #{r.id} (slot {r.slot_id})
              <button onClick={() => onCancel(r)}>Cancel</button>
            </li>
          ))}
      </ul>

      <h2>Search</h2>
      <input value={query} onChange={(e) => setQuery(e.target.value)} />
      <button onClick={onSearch}>Search</button>
      <ul>
        {searchResults.map((r, i) => (
          <li key={i}>{JSON.stringify(r)}</li>
        ))}
      </ul>
    </main>
  );
}
