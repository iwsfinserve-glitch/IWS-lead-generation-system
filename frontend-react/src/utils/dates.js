// Clear, unambiguous dates for the team dashboard (IWS asked for "15 Dec 2026", not "2/26").

const asDate = (value) => {
  if (!value) return null;
  // A bare YYYY-MM-DD is a calendar day: read it as local midnight, not UTC.
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [y, m, d] = value.split('-').map(Number);
    return new Date(y, m - 1, d);
  }
  return new Date(value);
};

/** "15 Dec 2026" */
export const formatDate = (value) =>
  value ? asDate(value).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—';

/** "Thu 10 Dec" */
export const formatDay = (value) =>
  value ? asDate(value).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' }) : '—';

/** "11:30 am" */
export const formatTime = (value) =>
  value ? asDate(value).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', hour12: true }) : '';

/** "10 – 16 Dec 2026" for a 7-day window starting on `start` (YYYY-MM-DD). */
export const formatWeek = (start) => {
  const first = asDate(start);
  const last = asDate(addDays(start, 6));
  const sameMonth = first.getMonth() === last.getMonth();
  const left = first.toLocaleDateString('en-GB', sameMonth ? { day: 'numeric' } : { day: 'numeric', month: 'short' });
  return `${left} – ${formatDate(toIso(last))}`;
};

/** "15 Dec 2026, 4:30 pm" */
export const formatDateTime = (value) => (value ? `${formatDate(value)}, ${formatTime(value)}` : '—');

/** YYYY-MM-DD of a Date, in local time. */
export const toIso = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

/** The YYYY-MM-DD `days` after `start`. */
export const addDays = (start, days) => {
  const d = asDate(start); d.setDate(d.getDate() + days); return toIso(d);
};

export const todayIso = () => toIso(new Date());

/** "3 months ago", "12 days ago", "today" */
export const ago = (value) => {
  if (!value) return 'never';
  const days = Math.floor((Date.now() - asDate(value).getTime()) / 86400000);
  if (days <= 0) return 'today';
  if (days < 45) return `${days} day${days === 1 ? '' : 's'} ago`;
  const months = Math.round(days / 30);
  return months < 12 ? `${months} months ago` : `${(days / 365).toFixed(1).replace('.0', '')} years ago`;
};
