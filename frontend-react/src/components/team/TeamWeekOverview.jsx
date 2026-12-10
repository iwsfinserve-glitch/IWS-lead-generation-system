import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ChevronLeft, ChevronRight, AlertTriangle, UserX, Mail, MessageCircle, StickyNote, Handshake, PhoneIncoming } from 'lucide-react';
import { getTeamOverview } from '../../api/teamApi';
import { addDays, ago, formatDate, formatDay, formatWeek, todayIso } from '../../utils/dates';

/**
 * The manager's first view (IWS meeting, 10 Dec 2026): for each person in the team, how full their next
 * 7 days are, what is overdue, and how many clients have not been met in 6 months. Click a person to
 * open their calendar, tasks and clients.
 */
export function WeekPicker({ start, onChange }) {
  const btn = { minHeight: 36, padding: '0 10px' };
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
      <button className="btn btn-ghost btn-sm" style={btn} onClick={() => onChange(addDays(start, -7))} aria-label="Previous 7 days" id="week-prev">
        <ChevronLeft size={16} />
      </button>
      <strong style={{ minWidth: 150, textAlign: 'center' }}>{formatWeek(start)}</strong>
      <button className="btn btn-ghost btn-sm" style={btn} onClick={() => onChange(addDays(start, 7))} aria-label="Next 7 days" id="week-next">
        <ChevronRight size={16} />
      </button>
      {start !== todayIso() && (
        <button className="btn btn-ghost btn-sm" style={btn} onClick={() => onChange(todayIso())} id="week-today">From today</button>
      )}
    </div>
  );
}

function DayBars({ days, appointments, tasks }) {
  const max = Math.max(1, ...appointments.map((a, i) => a + tasks[i]));
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, minmax(0, 1fr))', gap: 4 }}>
      {days.map((d, i) => {
        const total = appointments[i] + tasks[i];
        return (
          <div key={d} title={`${formatDay(d)}: ${appointments[i]} appointment(s), ${tasks[i]} task(s)`}
            style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 3 }}>
            <div style={{ height: 34, width: '100%', display: 'flex', alignItems: 'flex-end', background: 'var(--bg-tertiary, rgba(148,163,184,0.12))', borderRadius: 4 }}>
              <div style={{ width: '100%', height: `${(total / max) * 100}%`, minHeight: total ? 4 : 0, background: total ? 'var(--primary)' : 'transparent', borderRadius: 4 }} />
            </div>
            <span style={{ fontSize: '0.68rem', color: total ? 'var(--text-secondary)' : 'var(--danger)', fontWeight: total ? 400 : 700 }}>
              {formatDay(d).split(' ')[0]} {total || '–'}
            </span>
          </div>
        );
      })}
    </div>
  );
}

/** "Last 7 days" or "1 – 7 Dec 2026": the period the activity counts cover. */
const activityLabel = (from, to) => (to === todayIso() ? 'Last 7 days' : formatWeek(from));

/**
 * What the person actually did (IWS call, 10 Dec 2026): emails and WhatsApp messages sent from the CRM,
 * notes written, meetings held, and when they last did anything. Zero is shown in red.
 */
export function ActivityLine({ activity, from, to, big = false }) {
  const items = [
    { icon: Mail, n: activity.emails, label: 'emails' },
    { icon: MessageCircle, n: activity.whatsapp_sent, label: 'WhatsApp sent' },
    { icon: StickyNote, n: activity.notes, label: 'notes' },
    { icon: Handshake, n: activity.meetings_held, label: 'meetings' },
  ];
  const size = big ? 15 : 12;
  return (
    <div style={{ fontSize: big ? '0.9rem' : '0.78rem', color: 'var(--text-secondary)' }}>
      <div style={{ color: 'var(--text-muted)', marginBottom: 3 }}>{activityLabel(from, to)} — done through the CRM</div>
      <div style={{ display: 'flex', gap: big ? 16 : 10, flexWrap: 'wrap' }}>
        {items.map(({ icon: Icon, n, label }) => (
          <span key={label} title={label} style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: n ? 'inherit' : 'var(--danger)', fontWeight: n ? 400 : 600 }}>
            <Icon size={size} /> {n} {label}
          </span>
        ))}
      </div>
      <div style={{ marginTop: 3, color: 'var(--text-muted)' }}>
        Last active: {activity.last_active ? `${formatDate(activity.last_active)} (${ago(activity.last_active)})` : 'no activity recorded'}
      </div>
    </div>
  );
}

export default function TeamWeekOverview({ compact = false }) {
  const navigate = useNavigate();
  const [start, setStart] = useState(todayIso());
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    getTeamOverview(start)
      .then((d) => { if (!cancelled) { setData(d); setError(''); } })
      .catch(() => { if (!cancelled) setError('Could not load your team.'); });
    return () => { cancelled = true; };
  }, [start]);

  return (
    <section className="glass-card" style={{ padding: 20, marginBottom: 24 }} id="team-week-overview">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 14 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>My team this week</h2>
          <p style={{ margin: '2px 0 0', fontSize: '0.8rem', color: 'var(--text-muted)' }}>
            Appointments and tasks per day. A red day has nothing planned. Flags: clients who called and were not met within 2 days, overdue tasks, clients not met in 6 months. Click a person for details.
          </p>
        </div>
        <WeekPicker start={start} onChange={setStart} />
      </div>

      {error && <p style={{ color: 'var(--danger)' }}>{error}</p>}
      {data && data.members.length === 0 && <p style={{ color: 'var(--text-muted)' }}>Nobody reports to you yet. An admin sets each executive's manager on the Users page.</p>}

      <div style={{ display: 'grid', gridTemplateColumns: `repeat(auto-fill, minmax(${compact ? 280 : 300}px, 1fr))`, gap: 12 }}>
        {data?.members.map((m) => (
          <button key={m.id} type="button" onClick={() => navigate(`/my-team/${m.id}?start=${start}`)} id={`team-member-${m.id}`}
            className="glass-card" style={{ textAlign: 'left', padding: 16, cursor: 'pointer', display: 'flex', flexDirection: 'column', gap: 10, border: '1px solid var(--border)', font: 'inherit', color: 'inherit' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'baseline' }}>
              <strong style={{ fontSize: '1rem' }}>{m.name}</strong>
              <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>{m.clients} clients</span>
            </div>
            <DayBars days={data.days} appointments={m.appointments} tasks={m.tasks} />
            <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              {m.week_appointments} appointment{m.week_appointments === 1 ? '' : 's'} · {m.week_tasks} task{m.week_tasks === 1 ? '' : 's'}
              {m.free_days > 0 && <span style={{ color: 'var(--danger)', fontWeight: 600 }}> · {m.free_days} free day{m.free_days === 1 ? '' : 's'}</span>}
            </div>
            {m.away_until && (
              <div style={{ fontSize: '0.8rem', padding: '6px 8px', borderRadius: 6, background: 'rgba(245,158,11,0.12)' }}>
                On leave until {formatDate(m.away_until)} · clients with {m.covered_by}
              </div>
            )}
            {m.covering_for?.map((c) => (
              <div key={c.name} style={{ fontSize: '0.8rem', padding: '6px 8px', borderRadius: 6, background: 'rgba(99,102,241,0.10)' }}>
                Covering for {c.name} until {formatDate(c.until)}
              </div>
            ))}
            <ActivityLine activity={m.activity} from={data.activity_from} to={data.activity_to} />
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {m.called_not_met > 0 && (
                <span className="badge badge-non-pot" style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}>
                  <PhoneIncoming size={12} /> {m.called_not_met} called, not met
                </span>
              )}
              {m.overdue_tasks > 0 && (
                <span className="badge badge-non-pot" style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}>
                  <AlertTriangle size={12} /> {m.overdue_tasks} overdue
                </span>
              )}
              {m.not_met_6_months > 0 && (
                <span className="badge badge-priority-medium" style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}>
                  <UserX size={12} /> {m.not_met_6_months} not met in 6 months
                </span>
              )}
            </div>
          </button>
        ))}
      </div>
    </section>
  );
}
