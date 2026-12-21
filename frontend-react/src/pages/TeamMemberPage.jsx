import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Calendar, CheckSquare, AlertTriangle, Plus, PhoneIncoming } from 'lucide-react';
import Navbar from '../components/layout/Navbar';
import CreateTaskModal from '../components/modals/CreateTaskModal';
import { ActivityLine, WeekPicker } from '../components/team/TeamWeekOverview';
import { getMemberClients, getMemberWeek } from '../api/teamApi';
import { ago, formatDate, formatDay, formatTime, todayIso } from '../utils/dates';

/**
 * One team member, for their manager (IWS meeting, 10 Dec 2026): their 7-day calendar (appointments and
 * tasks), what is overdue, and their clients with when each was last met and last contacted, so the
 * manager can see whether the week is full and whether any client is being neglected.
 */
const PRIORITY = { high: 'High', medium: 'Medium', low: 'Low' };
const PAGE = 25;

export default function TeamMemberPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const start = params.get('start') || todayIso();

  const [week, setWeek] = useState(null);
  const [clients, setClients] = useState(null);
  const [notMetOnly, setNotMetOnly] = useState(false);
  const [page, setPage] = useState(0);
  const [error, setError] = useState('');
  const [showTask, setShowTask] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    getMemberWeek(id, start).then(setWeek)
      .catch((e) => setError(e.response?.data?.detail || 'Could not load this person.'));
  }, [id, start, reloadKey]);

  useEffect(() => {
    getMemberClients(id, { skip: page * PAGE, limit: PAGE, not_met_only: notMetOnly }).then(setClients)
      .catch(() => {});
  }, [id, page, notMetOnly]);

  const setStart = (s) => setParams({ start: s }, { replace: true });
  const today = todayIso();

  if (error) return (
    <>
      <Navbar title="Team member" />
      <div className="page-container"><div className="empty-state"><div className="empty-state-title">{error}</div>
        <button className="btn btn-ghost btn-sm" onClick={() => navigate('/my-team')}>Back to my team</button></div></div>
    </>
  );

  return (
    <>
      <Navbar title="Team member" />
      <div className="page-container">
        <button className="btn btn-ghost btn-sm" onClick={() => navigate(`/my-team`)} style={{ marginBottom: 12 }} id="member-back">
          <ArrowLeft size={14} /> My team
        </button>

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 16 }}>
          <h1 style={{ margin: 0 }}>{week?.member.name || '…'}</h1>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <WeekPicker start={start} onChange={setStart} />
            <button className="btn btn-primary btn-sm" onClick={() => setShowTask(true)} id="member-give-task">
              <Plus size={14} /> Give a task
            </button>
          </div>
        </div>

        {week && (
          <section className="glass-card" style={{ padding: '12px 16px', marginBottom: 16 }} aria-label="Activity" id="member-activity">
            <ActivityLine activity={week.activity} from={week.activity_from} to={week.activity_to} big />
          </section>
        )}

        {/* Clients who called and are still waiting for a meeting (overdue first) */}
        {week?.calls_waiting?.length > 0 && (
          <section className="glass-card" style={{ padding: 16, marginBottom: 16 }} aria-label="Clients waiting for a meeting" id="member-calls-waiting">
            <h2 style={{ margin: '0 0 8px', fontSize: '1.05rem', display: 'flex', gap: 6, alignItems: 'center' }}>
              <PhoneIncoming size={16} /> Clients who called, waiting for a meeting ({week.calls_waiting.length})
            </h2>
            {week.calls_waiting.map((c) => (
              <div key={c.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', padding: '6px 0', borderTop: '1px solid var(--border)', fontSize: '0.85rem' }}>
                <span>
                  <Link to={`/leads/${c.lead_id}`} style={{ fontWeight: 600 }}>{c.lead_name}</Link> called {formatDate(c.called_at)}
                  {c.note && <span style={{ color: 'var(--text-muted)' }}> · {c.note}</span>}
                  {c.next_booked && <span style={{ color: 'var(--text-muted)' }}> · meeting booked for {formatDate(c.next_booked)}</span>}
                </span>
                <span style={{ color: c.state === 'overdue' ? 'var(--danger)' : 'var(--warning)', fontWeight: c.state === 'overdue' ? 700 : 500 }}>
                  {c.state === 'overdue' ? `Not met · ${c.days_waiting} days` : `Waiting · ${c.days_waiting || 0} day${c.days_waiting === 1 ? '' : 's'}`}
                </span>
              </div>
            ))}
          </section>
        )}

        {/* Calendar: 7 days, appointments then tasks */}
        <section className="glass-card" style={{ padding: 16, marginBottom: 20 }} aria-label="Calendar">
          <div>
            {/* 7 columns on a wide screen; on a narrow one the days wrap onto more rows instead of widening the page. */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 8 }}>
              {week?.days.map((d) => {
                const empty = d.appointments.length + d.tasks.length === 0;
                return (
                  <div key={d.date} style={{ border: `1px solid ${d.date === today ? 'var(--primary)' : 'var(--border)'}`, borderRadius: 10, padding: 8, minHeight: 140, background: empty ? 'rgba(239,68,68,0.05)' : 'transparent' }}>
                    <div style={{ fontWeight: 700, fontSize: '0.82rem', marginBottom: 6, color: d.date === today ? 'var(--primary)' : 'inherit' }}>
                      {formatDay(d.date)}{d.date === today ? ' · today' : ''}
                    </div>
                    {empty && <div style={{ fontSize: '0.75rem', color: 'var(--danger)' }}>Nothing planned</div>}
                    {d.appointments.map((a) => (
                      <Link key={`a${a.id}`} to={`/leads/${a.lead_id}`} style={{ display: 'block', fontSize: '0.75rem', padding: '5px 6px', marginBottom: 4, borderRadius: 6, background: 'rgba(99,102,241,0.12)', color: 'inherit', textDecoration: 'none' }}>
                        <Calendar size={11} /> <strong>{formatTime(a.start_time)}</strong> {a.title}
                        {a.lead_name && <div style={{ color: 'var(--text-muted)' }}>{a.lead_name}</div>}
                      </Link>
                    ))}
                    {d.tasks.map((t) => (
                      <div key={`t${t.id}`} style={{ fontSize: '0.75rem', padding: '5px 6px', marginBottom: 4, borderRadius: 6, border: '1px solid var(--border)' }}>
                        <CheckSquare size={11} /> {t.title}{' '}
                        <span className={`badge badge-priority-${t.priority}`} style={{ fontSize: '0.62rem' }}>{PRIORITY[t.priority] || t.priority}</span>
                        {t.lead_name && <div style={{ color: 'var(--text-muted)' }}>{t.lead_name}</div>}
                      </div>
                    ))}
                  </div>
                );
              })}
            </div>
          </div>
          {week && (week.overdue_tasks.length > 0 || week.tasks_without_date > 0) && (
            <div style={{ marginTop: 12, fontSize: '0.85rem' }}>
              {week.overdue_tasks.length > 0 && (
                <div style={{ color: 'var(--danger)', fontWeight: 600, marginBottom: 4 }}>
                  <AlertTriangle size={14} /> Overdue: {week.overdue_tasks.map((t) => `${t.title} (due ${formatDate(t.due)})`).join(' · ')}
                </div>
              )}
              {week.tasks_without_date > 0 && <div style={{ color: 'var(--text-muted)' }}>{week.tasks_without_date} task(s) have no due date.</div>}
            </div>
          )}
        </section>

        {/* Clients: longest not met first */}
        <section className="glass-card" style={{ padding: 16 }} aria-label="Clients">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 10 }}>
            <h2 style={{ margin: 0, fontSize: '1.05rem' }}>
              Clients {clients && <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>({clients.total})</span>}
            </h2>
            <label style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: '0.85rem', cursor: 'pointer' }}>
              <input type="checkbox" checked={notMetOnly} onChange={(e) => { setNotMetOnly(e.target.checked); setPage(0); }} id="member-not-met-only" />
              Only clients not met in 6 months {clients && `(${clients.not_met_6_months})`}
            </label>
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.85rem', minWidth: 560 }}>
              <thead>
                <tr style={{ textAlign: 'left', color: 'var(--text-muted)', fontSize: '0.75rem', textTransform: 'uppercase' }}>
                  <th style={{ padding: '6px 8px' }}>Client</th><th style={{ padding: '6px 8px' }}>Last met</th><th style={{ padding: '6px 8px' }}>Last contacted</th><th style={{ padding: '6px 8px' }}>Status</th>
                </tr>
              </thead>
              <tbody>
                {clients?.items.map((c) => (
                  <tr key={c.lead_id} style={{ borderTop: '1px solid var(--border)' }}>
                    <td style={{ padding: '8px' }}><Link to={`/leads/${c.lead_id}`} style={{ fontWeight: 600 }}>{c.name}</Link></td>
                    <td style={{ padding: '8px', color: c.not_met_6_months ? 'var(--danger)' : 'inherit', fontWeight: c.not_met_6_months ? 600 : 400 }}>
                      {c.last_met ? `${formatDate(c.last_met)} (${ago(c.last_met)})` : 'Never met'}
                    </td>
                    <td style={{ padding: '8px' }}>{c.last_contact ? `${formatDate(c.last_contact)} (${ago(c.last_contact)})` : 'No contact logged'}</td>
                    <td style={{ padding: '8px', color: 'var(--text-muted)' }}>{c.status.replace(/_/g, ' ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {clients && clients.total > PAGE && (
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 10, fontSize: '0.85rem' }}>
              <span style={{ color: 'var(--text-muted)' }}>Showing {page * PAGE + 1}–{Math.min(clients.total, (page + 1) * PAGE)} of {clients.total}</span>
              <span style={{ display: 'flex', gap: 6 }}>
                <button className="btn btn-ghost btn-sm" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
                <button className="btn btn-ghost btn-sm" disabled={(page + 1) * PAGE >= clients.total} onClick={() => setPage(page + 1)}>Next</button>
              </span>
            </div>
          )}
        </section>
      </div>

      {showTask && (
        <CreateTaskModal defaultAssigneeId={id} onClose={() => setShowTask(false)}
          onCreated={() => { setShowTask(false); setReloadKey((k) => k + 1); }} />
      )}
    </>
  );
}
