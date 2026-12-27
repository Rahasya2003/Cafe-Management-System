export type StaffRole = "OWNER" | "MANAGER" | "KITCHEN";

export interface StaffUser {
  id: string;
  name: string;
  email: string;
  role: StaffRole;
  is_active: boolean;
}

export interface ApiErrorShape {
  error: {
    code: string;
    message: string;
    details?: unknown;
  };
}
