export interface Slot {
  id: number;
  service: string;
  starts_at: string;
  local_start: string;
  local_date: string;
  duration_min: number;
  capacity: number;
  booked: number;
  remaining: number;
}

export interface Reservation {
  id: number;
  slot_id: number;
  user_id: number;
  status: string;
  note: string;
  created_at: string;
}

export interface User {
  id: number;
  name: string;
  email: string;
}

export interface Snapshot {
  slots: Slot[];
  reservations: Reservation[];
  error: string | null;
}

/** Injection boundary used by the black-box frontend behaviour test. */
export interface MutationApi {
  commit: () => Promise<{ reservation?: Reservation; cancelledId?: number }>;
}
