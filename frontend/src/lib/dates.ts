/**
 * Date helpers for request defaults.
 *
 * The backend rejects a laycan window that has already closed, so any default
 * must be derived from today's date, never hard-coded.
 */

/** Local calendar date as YYYY-MM-DD, `offsetDays` from `from`. */
export function isoDay(offsetDays: number, from: Date = new Date()): string {
  const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + offsetDays);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/**
 * A representative planning window: laycan opens in two weeks and spans ten
 * days. Used only when the user has not entered dates.
 */
export function defaultLaycan(from: Date = new Date()) {
  return {
    laycan_start: isoDay(14, from),
    laycan_end: isoDay(24, from),
  };
}
