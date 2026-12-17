import { bookingSources, bookings, business, calendarMode, dayDate, dayKey, fmtLongDay, fmtTime, hoursOn, relDay, spacedPhone } from "@/lib/data";
import AppointmentList, { type Day } from "./AppointmentList";

export const dynamic = "force-dynamic";

export default function Appointments() {
  const biz = business();
  const tz = biz.timezone;
  const now = new Date();
  const today = dayKey(now, tz);
  const sources = bookingSources();
  const upcoming = bookings().filter((b) => dayKey(new Date(b.start), tz) >= today);

  const byDay = new Map<string, Day>();
  for (const b of upcoming) {
    const key = dayKey(new Date(b.start), tz);
    if (!byDay.has(key)) {
      const rel = relDay(dayDate(key), tz, now);
      const hours = hoursOn(key, biz);
      byDay.set(key, {
        key,
        title: rel === "today" ? `Today, ${fmtLongDay(dayDate(key), tz)}` : fmtLongDay(dayDate(key), tz),
        note: hours.closed ? (hours.closed === "Closed" ? "Clinic closed this day" : `Closed for ${hours.closed}`) : "",
        rows: [],
      });
    }
    byDay.get(key)!.rows.push({
      id: b.booking_id,
      time: `${fmtTime(new Date(b.start), tz)} to ${fmtTime(new Date(b.end), tz)}`,
      name: b.name,
      service: b.service,
      phone: spacedPhone(b.phone),
      call: sources.get(b.booking_id) ?? null,
    });
  }

  return (
    <>
      <div className="head">
        <div>
          <h1>Appointments</h1>
          <p className="lede">
            <strong>{upcoming.length} coming up</strong> from today. Search by name, phone number or treatment.
            {calendarMode() === "google" && <> Shows bookings {biz.agent_name ?? "the receptionist"} made; ones added straight in Google Calendar aren&apos;t listed.</>}
          </p>
        </div>
      </div>
      <AppointmentList days={[...byDay.values()]} />
    </>
  );
}
