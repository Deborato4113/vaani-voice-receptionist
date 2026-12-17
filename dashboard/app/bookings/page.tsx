import { redirect } from "next/navigation";

// The page was renamed; keep old links working.
export default function Bookings() {
  redirect("/appointments");
}
