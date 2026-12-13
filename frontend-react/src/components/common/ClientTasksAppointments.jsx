import { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { useAuth } from '../../context/AuthContext';
import { formatDate, formatTime } from '../../utils/dates';
import { Link } from 'react-router-dom';
import { Calendar, CheckSquare } from 'lucide-react';
import { getTasks, updateTask } from '../../api/tasksApi';
import { getAppointments } from '../../api/appointmentsApi';

/**
 * A client's tasks and appointments, on the client's page (IWS troubleshoot list, item 1).
 *
 * The server decides what is shown: everything on this client for managers / admin / Back Office,
 * the executive's own tasks plus every appointment for executives. Tasks come pending first (nearest
 * due date, then priority); appointments upcoming first (soonest), then past (most recent).
 * `refreshKey` changes when a task or appointment is added from the page, so the lists reload.
 *
 * Inside the client page's tabs (client profile mock-up): `only` = 'tasks' | 'appointments' shows one list
 * without its own card, and `onCounts({ tasks, appointments })` reports the pending / upcoming numbers
 * for the tab labels.
 *
 * "Done → what happened?" (mock-up): Done on a pending task asks what happened; the answer is saved to the
 * client's Activity together with the task, so there is no second entry to make. `onTaskDone` lets the page
 * reload its Activity.
 */
const OUTCOME_TYPES = [['meeting', 'Meeting'], ['call', 'Call'], ['whatsapp', 'WhatsApp'], ['email', 'Email'], ['note', 'Note']];
const PRIORITY_LABEL = { high: 'High', medium: 'Medium', low: 'Low' };
const SHOW_DONE = 5;   // most recent finished tasks / past appointments shown

const when = (iso) => `${formatDate(iso)}, ${formatTime(iso)}`;

export default function ClientTasksAppointments({ leadId, refreshKey, only, onCounts, onTaskDone }) {
  const { user, isSalesRep } = useAuth();
  const [tasks, setTasks] = useState([]);
  const [completing, setCompleting] = useState(null);   // the task being marked done
  const [outcome, setOutcome] = useState('');
  const [outcomeType, setOutcomeType] = useState('meeting');
  const [saving, setSaving] = useState(false);
  const [reload, setReload] = useState(0);
  const [appts, setAppts] = useState([]);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    Promise.all([getTasks({ lead_id: leadId, limit: 100 }), getAppointments({ lead_id: leadId })])
      .then(([t, a]) => { if (!cancelled) { setTasks(t); setAppts(a); setError(''); } })
      .catch(() => { if (!cancelled) setError('Could not load this client\'s tasks and appointments.'); });
    return () => { cancelled = true; };
  }, [leadId, refreshKey, reload]);

  const pending  = tasks.filter((t) => t.status === 'needsAction');
  const finished = tasks.filter((t) => t.status !== 'needsAction')
    .sort((a, b) => new Date(b.completed_at || b.cancelled_at || 0) - new Date(a.completed_at || a.cancelled_at || 0))
    .slice(0, SHOW_DONE);
  const now = new Date();
  const upcoming = appts.filter((a) => new Date(a.end_time) >= now);
  const past     = appts.filter((a) => new Date(a.end_time) < now).slice(0, SHOW_DONE);

  useEffect(() => {
    onCounts?.({ tasks: pending.length, appointments: upcoming.length });
  }, [pending.length, upcoming.length, onCounts]);

  const canComplete = (t) => !isSalesRep || t.user_id === user?.id;
  const finish = async (withNote) => {
    setSaving(true);
    try {
      const body = { status: 'completed' };
      if (withNote) { body.outcome = outcome.trim(); body.outcome_type = outcomeType; }
      await updateTask(completing.id, body);
      toast.success(withNote ? 'Done, and saved to Activity' : 'Task done');
      setCompleting(null); setOutcome(''); setReload((k) => k + 1); onTaskDone?.();
    } catch (err) {
      const detail = err.response?.data?.detail;
      toast.error(typeof detail === 'string' ? detail : 'Could not mark the task done');
    } finally {
      setSaving(false);
    }
  };

  const row = { display: 'flex', justifyContent: 'space-between', gap: 8, padding: '8px 0', borderBottom: '1px solid var(--border)', fontSize: '0.85rem' };
  const muted = { color: 'var(--text-muted)', fontSize: '0.78rem' };

  const showTasks = only !== 'appointments';
  const showAppts = only !== 'tasks';
  const lists = (
    <>
      {error && <p style={{ ...muted, color: 'var(--danger)' }}>{error}</p>}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 20 }}>
        {showTasks && <section aria-label="Tasks for this client">
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: '0.85rem', marginBottom: 4 }}>
            <CheckSquare size={14} /> Tasks <span style={muted}>({pending.length} pending)</span>
          </div>
          {pending.length === 0 && finished.length === 0 && <p style={muted}>No tasks for this client yet.</p>}
          {completing && (
            <form role="group" aria-labelledby="task-done-h" id="task-done-form"
              onSubmit={(e) => { e.preventDefault(); if (outcome.trim()) finish(true); else toast.error('Write what happened, or use "Mark done without a note"'); }}
              style={{ border: '1px solid rgba(99,102,241,0.4)', background: 'rgba(99,102,241,0.06)', borderRadius: 10, padding: 14, margin: '8px 0', display: 'grid', gap: 10 }}>
              <div id="task-done-h" style={{ fontWeight: 700, fontSize: '0.9rem' }}>Done: {completing.title}. What happened?</div>
              <div style={muted}>Saved to Activity together with the task, so there is no second entry to make.</div>
              <div style={{ display: 'grid', gridTemplateColumns: 'minmax(120px, 160px) 1fr', gap: 10 }}>
                <div className="form-group" style={{ margin: 0 }}>
                  <label className="form-label" htmlFor="task-done-type">Type</label>
                  <select className="form-select" id="task-done-type" value={outcomeType} onChange={(e) => setOutcomeType(e.target.value)}>
                    {OUTCOME_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                </div>
                <div className="form-group" style={{ margin: 0 }}>
                  <label className="form-label" htmlFor="task-done-outcome">What happened</label>
                  <input className="form-input" id="task-done-outcome" maxLength={500} autoFocus value={outcome} onChange={(e) => setOutcome(e.target.value)}
                    placeholder="e.g. Sent the factsheet on WhatsApp; she will read it before Thursday" />
                </div>
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setCompleting(null)} disabled={saving}>Cancel</button>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => finish(false)} disabled={saving} id="task-done-skip">Mark done without a note</button>
                <button type="submit" className="btn btn-primary btn-sm" disabled={saving} id="task-done-save">{saving ? 'Saving…' : 'Save to activity'}</button>
              </div>
            </form>
          )}
          {pending.map((t) => (
            <div key={t.id} style={row}>
              <span style={{ fontWeight: 600 }}>{t.title}</span>
              <span style={{ display: 'flex', gap: 6, alignItems: 'center', flexShrink: 0 }}>
                {t.priority && <span className={`badge badge-priority-${t.priority}`}>{PRIORITY_LABEL[t.priority]}</span>}
                <span style={muted}>{t.due ? `Due ${formatDate(t.due)}` : 'No date'}</span>
                {canComplete(t) && completing?.id !== t.id && (
                  <button type="button" className="btn btn-ghost btn-sm" id={`task-done-${t.id}`}
                    onClick={() => { setCompleting(t); setOutcome(''); }}>Done</button>
                )}
              </span>
            </div>
          ))}
          {finished.map((t) => (
            <div key={t.id} style={{ ...row, opacity: 0.7 }}>
              <span>{t.title}</span>
              <span style={muted}>{t.status === 'completed' ? 'Done' : 'Cancelled'}</span>
            </div>
          ))}
          <Link to="/tasks" style={{ ...muted, display: 'inline-block', marginTop: 8 }}>Open Tasks</Link>
        </section>}

        {showAppts && <section aria-label="Appointments with this client">
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: '0.85rem', marginBottom: 4 }}>
            <Calendar size={14} /> Appointments <span style={muted}>({upcoming.length} upcoming)</span>
          </div>
          {upcoming.length === 0 && past.length === 0 && <p style={muted}>No appointments with this client yet.</p>}
          {upcoming.map((a) => (
            <div key={a.id} style={row}>
              <span style={{ fontWeight: 600 }}>{a.title}</span>
              <span style={{ ...muted, flexShrink: 0 }}>{when(a.start_time)}</span>
            </div>
          ))}
          {past.length > 0 && <div style={{ ...muted, marginTop: 8 }}>Past</div>}
          {past.map((a) => (
            <div key={a.id} style={{ ...row, opacity: 0.7 }}>
              <span>{a.title}</span>
              <span style={{ ...muted, flexShrink: 0 }}>{when(a.start_time)}</span>
            </div>
          ))}
          <Link to="/appointments" style={{ ...muted, display: 'inline-block', marginTop: 8 }}>Open Appointments</Link>
        </section>}
      </div>
    </>
  );

  if (only) return lists;
  return (
    <div className="glass-card" style={{ padding: 20, marginBottom: 20 }} id="client-tasks-appointments">
      <h3 style={{ marginBottom: 12, fontSize: '1rem' }}>Tasks &amp; Appointments</h3>
      {lists}
    </div>
  );
}
