const BUSINESS_TIMEZONE = "Asia/Tbilisi";

function intlLocaleTag(locale: string): string {
  if (locale === "ka") return "ka-GE";
  if (locale === "ru") return "ru-RU";
  return "en-GB";
}

const MONEY_SYMBOLS: Record<string, string> = {
  GEL: "₾",
  USD: "$",
};

export function formatMoney(amount: string | number, currency: string): string {
  const value = typeof amount === "string" ? Number.parseFloat(amount) : amount;
  const symbol = MONEY_SYMBOLS[currency] ?? currency;
  if (Number.isNaN(value)) return `0.00 ${symbol}`;
  const [intPart, fracPart] = value.toFixed(2).split(".");
  const sign = intPart.startsWith("-") ? "-" : "";
  const digits = sign ? intPart.slice(1) : intPart;
  const grouped = digits.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  return `${sign}${grouped}.${fracPart} ${symbol}`;
}

export function formatAed(amount: string | number): string {
  return formatMoney(amount, "GEL");
}

export function formatAmount(amount: string | number): string {
  const value = typeof amount === "string" ? Number.parseFloat(amount) : amount;
  if (Number.isNaN(value)) return "0";
  if (Number.isInteger(value)) return String(value);
  return value.toFixed(2);
}

export function crmOrderTotal(order: { cake_price: string; delivery_price: string }): number {
  return Number.parseFloat(order.cake_price) + Number.parseFloat(order.delivery_price);
}

export function toGel(
  amount: string | number,
  currency: string,
  rates: Record<string, string>,
): number {
  const value = typeof amount === "string" ? Number.parseFloat(amount) : amount;
  if (currency === "GEL") return value;
  const rate = rates[currency];
  if (rate === undefined) {
    throw new Error(`Missing exchange rate for ${currency}`);
  }
  return value * Number.parseFloat(rate);
}

export function formatMoneyWithGel(
  amount: string | number,
  currency: string,
  rates: Record<string, string>,
): string {
  const native = formatMoney(amount, currency);
  if (currency === "GEL") return native;
  return `${native} (${formatAed(toGel(amount, currency, rates))})`;
}

export function formatAedWhole(amount: string | number): string {
  const value = typeof amount === "string" ? Number.parseFloat(amount) : amount;
  if (Number.isNaN(value)) return "0 ₾";
  const rounded = Math.round(value);
  const sign = rounded < 0 ? "-" : "";
  const digits = String(Math.abs(rounded));
  const grouped = digits.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  return `${sign}${grouped} ₾`;
}

export function sumCrmCakePrices(
  orders: { cake_price: string | null; delivery_price: string | null }[],
): number {
  return orders.reduce((sum, order) => {
    if (order.cake_price === null || order.delivery_price === null) return sum;
    return sum + crmOrderTotal({ cake_price: order.cake_price, delivery_price: order.delivery_price });
  }, 0);
}

export function formatPriceDelta(delta: string | number): string {
  const value = typeof delta === "string" ? Number.parseFloat(delta) : delta;
  if (Number.isNaN(value) || value === 0) return "";
  const sign = value > 0 ? "+" : "−";
  return `${sign}${Math.abs(value).toFixed(2)} ₾`;
}

export function formatTimeslot(start: string, end: string): string {
  const [sh, sm] = start.split(":");
  const [eh, em] = end.split(":");
  return `${sh}:${sm} – ${eh}:${em}`;
}

export function formatPrepTime(start: string, durationSeconds: number | null): string {
  const [h, m] = start.slice(0, 5).split(":").map(Number);
  const lead =
    durationSeconds === null
      ? 30
      : Math.ceil(Math.max(30, 1.5 * (durationSeconds / 60) + 7) / 5) * 5;
  let total = h * 60 + m - lead;
  if (total < 0) {
    total += 24 * 60;
  }
  const hh = String(Math.floor(total / 60)).padStart(2, "0");
  const mm = String(total % 60).padStart(2, "0");
  return `${hh}:${mm}`;
}

export function formatTimeSlot(
  start: string | null,
  end: string | null,
  whenReady: boolean,
  unknownLabel: string,
  whenReadyLabel: string,
): string {
  if (whenReady) return whenReadyLabel;
  if (!start) return unknownLabel;
  const s = start.slice(0, 5);
  if (!end) return s;
  return `${s} – ${end.slice(0, 5)}`;
}

export function formatTimeslotDateLabel(date: string, locale: string): string {
  const d = new Date(`${date}T00:00:00`);
  return d.toLocaleDateString(intlLocaleTag(locale), {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

export function formatOrderTimeslot(
  startIso: string | null,
  endIso: string | null,
  locale: string,
): string {
  if (!startIso || !endIso) return "";
  const start = new Date(startIso);
  const end = new Date(endIso);
  const tag = intlLocaleTag(locale);
  const datePart = start.toLocaleDateString(tag, {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: BUSINESS_TIMEZONE,
  });
  const timeOpts: Intl.DateTimeFormatOptions = {
    hour: "2-digit",
    minute: "2-digit",
    hour12: locale === "en",
    timeZone: BUSINESS_TIMEZONE,
  };
  const startTime = start.toLocaleTimeString(tag, timeOpts);
  const endTime = end.toLocaleTimeString(tag, timeOpts);
  return `${datePart} ${startTime} – ${endTime}`;
}

export function todayIsoDate(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function formatAttendanceDate(date: string): string {
  const d = new Date(`${date}T00:00:00`);
  return d.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
  });
}

export function formatAttendanceTime(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: BUSINESS_TIMEZONE,
  });
}

export function getTbilisiTodayIsoDate(): string {
  const formatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: BUSINESS_TIMEZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  return formatter.format(new Date());
}

export function formatCrmDate(dateStr: string, locale: string): string {
  const d = new Date(`${dateStr}T00:00:00`);
  return d.toLocaleDateString(intlLocaleTag(locale), {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

export function formatCrmDateTime(iso: string, locale: string): string {
  return new Date(iso).toLocaleString(intlLocaleTag(locale), {
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    timeZone: BUSINESS_TIMEZONE,
  });
}

export function formatCrmMonth(yyyyMm: string, locale: string): string {
  const d = new Date(`${yyyyMm}-01T00:00:00`);
  return d.toLocaleDateString(intlLocaleTag(locale), {
    month: "long",
    year: "numeric",
  });
}

export function formatCrmCompactDate(dateStr: string, locale: string): string {
  const d = new Date(`${dateStr}T00:00:00`);
  return d.toLocaleDateString(intlLocaleTag(locale), {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

export function mondayFirstWeekdayLabels(locale: string): string[] {
  const tag = intlLocaleTag(locale);
  const monday = new Date(Date.UTC(2021, 5, 7));
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(monday);
    d.setUTCDate(monday.getUTCDate() + i);
    return d.toLocaleDateString(tag, { weekday: "short", timeZone: "UTC" });
  });
}

export function formatCrmMonthYear(year: number, month: number, locale: string): string {
  const d = new Date(Date.UTC(year, month - 1, 1));
  return d.toLocaleDateString(intlLocaleTag(locale), {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function parseIsoDateParts(iso: string): { year: number; month: number; day: number } {
  const [yearStr, monthStr, dayStr] = iso.split("-");
  return { year: Number(yearStr), month: Number(monthStr), day: Number(dayStr) };
}

export function toIsoDate(year: number, month: number, day: number): string {
  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

export function daysInUtcMonth(year: number, month: number): number {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

export function mondayFirstOffset(year: number, month: number): number {
  const dow = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  return (dow + 6) % 7;
}

function crmOrderTimeSortValue(timeStart: string | null): number {
  if (timeStart === null) {
    return Number.NEGATIVE_INFINITY;
  }
  const hours = Number(timeStart.slice(0, 2));
  const minutes = Number(timeStart.slice(3, 5));
  if (hours === 0 && minutes === 0) {
    return 24 * 60;
  }
  return hours * 60 + minutes;
}

export function minutesUntilTbilisiSlot(dateIso: string, timeStart: string, nowMs: number): number {
  const clock = timeStart.slice(0, 8);
  const target = new Date(`${dateIso}T${clock}+04:00`).getTime();
  return Math.round((target - nowMs) / 60_000);
}

export function sortCrmBoardOrders<T extends { date: string; time_start: string | null }>(
  orders: T[],
): T[] {
  return [...orders].sort((left, right) => {
    if (left.date !== right.date) {
      return left.date < right.date ? -1 : 1;
    }
    return crmOrderTimeSortValue(left.time_start) - crmOrderTimeSortValue(right.time_start);
  });
}

const CRM_MAP_SLOT_MINUTES = 120;
const MINUTES_IN_DAY = 24 * 60;

export type CrmMapTimeSlot = {
  startMinutes: number;
  endMinutes: number;
};

export function crmMapTimeSlotValue(slot: CrmMapTimeSlot): string {
  return String(slot.startMinutes);
}

export function formatCrmMapTimeSlot(slot: CrmMapTimeSlot): string {
  return `${formatClockMinutes(slot.startMinutes)} – ${formatClockMinutes(slot.endMinutes)}`;
}

function formatClockMinutes(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const mins = minutes % 60;
  return `${String(hours).padStart(2, "0")}:${String(mins).padStart(2, "0")}`;
}

function parseClockMinutes(time: string): number {
  return Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));
}

function crmMapOrderDeliveryRange(order: {
  time_start: string | null;
  time_end: string | null;
  when_ready: boolean;
}): { start: number; end: number } | null {
  if (order.when_ready || order.time_start === null) {
    return null;
  }
  const start = parseClockMinutes(order.time_start);
  if (start === 0) {
    return null;
  }
  let end = order.time_end === null ? start : parseClockMinutes(order.time_end);
  if (end < start) {
    end = MINUTES_IN_DAY;
  }
  return { start, end };
}

export function crmMapOrderOverlapsTimeSlot(
  order: {
    time_start: string | null;
    time_end: string | null;
    when_ready: boolean;
  },
  slotStart: number,
  slotEnd: number,
): boolean {
  const range = crmMapOrderDeliveryRange(order);
  if (range === null) {
    return false;
  }
  return range.start < slotEnd && (range.end > slotStart || range.start >= slotStart);
}

export function crmMapTimeSlotsForOrders(
  orders: Array<{
    time_start: string | null;
    time_end: string | null;
    when_ready: boolean;
  }>,
): CrmMapTimeSlot[] {
  const slots: CrmMapTimeSlot[] = [];
  for (let start = 0; start < MINUTES_IN_DAY; start += CRM_MAP_SLOT_MINUTES) {
    const end = start + CRM_MAP_SLOT_MINUTES;
    if (orders.some((order) => crmMapOrderOverlapsTimeSlot(order, start, end))) {
      slots.push({ startMinutes: start, endMinutes: end });
    }
  }
  return slots;
}
