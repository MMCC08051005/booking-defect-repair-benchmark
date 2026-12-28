import type { Reservation, Slot, User } from "./types";

const BASE = "";

export async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(BASE + path);
  if (!res.ok) throw new Error(`${res.status} ${path}`);
  return (await res.json()) as T;
}

export async function fetchSlots(date: string, tz: string): Promise<Slot[]> {
  return getJson<Slot[]>(
    `/api/slots?date=${encodeURIComponent(date)}&tz=${encodeURIComponent(tz)}`
  );
}

export async function fetchUsers(): Promise<User[]> {
  return getJson<User[]>("/api/users");
}

export async function fetchReservations(): Promise<Reservation[]> {
  return getJson<Reservation[]>("/api/reservations");
}

export async function searchBookings(q: string) {
  return getJson<Array<Record<string, unknown>>>(
    `/api/search?q=${encodeURIComponent(q)}`
  );
}

export async function postReservation(
  slotId: number,
  userId: number,
  note: string
): Promise<Reservation> {
  const res = await fetch(BASE + "/api/reservations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ slot_id: slotId, user_id: userId, note }),
  });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return (await res.json()) as Reservation;
}

export async function postCancel(resId: number): Promise<{ id: number; status: string }> {
  const res = await fetch(BASE + `/api/reservations/${resId}/cancel`, {
    method: "POST",
  });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return (await res.json()) as { id: number; status: string };
}
