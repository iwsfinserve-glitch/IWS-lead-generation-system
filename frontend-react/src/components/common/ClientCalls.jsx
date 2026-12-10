import { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { PhoneIncoming } from 'lucide-react';
import { closeClientCall, getClientCalls, logClientCall } from '../../api/clientCallsApi';
import { formatDate, formatTime } from '../../utils/dates';

/**
 * "Client called" on the client's page (IWS meeting, 10 Dec 2026): "If a client calls, you don't meet him,
 * it's a problem." Log the call here; if nobody meets the client within 2 days it is flagged to the RM and
 * their manager. Holding a meeting with the client clears it; closing it without a meeting needs a reason.
 * `refreshKey` changes when an appointment is added from the page, so the states reload.
 */
const SHOW = 5;

const STATE = {
  waiting: { label: (c) => `Waiting for a meeting · ${c.days_waiting ? `${c.days_waiting} day${c.days_waiting === 1 ? '' : 's'}` : 'today'}`, bg: 'rgba(245,158,11,0.14)' },
  overdue: { label: (c) => `Not met · waiting ${c.days_waiting} days`, bg: 'rgba(239,68,68,0.14)', strong: true },
  met:     { label: (c) => `Met on ${formatDate(c.met_at)}`, bg: 'rgba(16,185,129,0.14)' },
  closed:  { label: (c) => `Closed without a meeting by ${c.closed_by_name || '—'}`, bg: 'rgba(148,163,184,0.16)' },
};

export default function ClientCalls({ leadId, refreshKey, onChange }) {
  const [calls, setCalls] = useState([]);
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState('');
  const [when, setWhen] = useState('');
  const [saving, setSaving] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let cancelled = false;
    getClientCalls(leadId).then((c) => { if (!cancelled) setCalls(c); }).catch(() => {});
    return () => { cancelled = true; };
  }, [leadId, refreshKey, reload]);

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await logClientCall(leadId, { note: note.trim() || null, called_at: when ? new Date(when).toISOString() : null });
      toast.success('Call logged. Meet the client within 2 days, or it will be flagged.');
      setNote(''); setWhen(''); setOpen(false); setReload((k) => k + 1); onChange?.();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not log the call');
    } finally {
      setSaving(false);
    }
  };

  const close = async (c) => {
    const reason = window.prompt('Why is no meeting needed? (kept on record, e.g. "Client will call back in January")');
    if (reason === null) return;
    if (reason.trim().length < 5) { toast.error('Please give a reason (at least 5 characters)'); return; }
    try {
      await closeClientCall(c.id, reason.trim());
      toast.success('Closed'); setReload((k) => k + 1); onChange?.();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not close it');
    }
  };

  const waiting = calls.filter((c) => c.state === 'waiting' || c.state === 'overdue');
  const shown = [...waiting, ...calls.filter((c) => c.state === 'met' || c.state === 'closed').slice(0, SHOW)];
  const muted = { color: 'var(--text-muted)', fontSize: '0.78rem' };

  return (
    <div className="glass-card" style={{ padding: 20, marginBottom: 20 }} id="client-calls">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 8 }}>
        <h3 style={{ margin: 0, fontSize: '1rem', display: 'flex', gap: 6, alignItems: 'center' }}>
          <PhoneIncoming size={16} /> Client called {waiting.length > 0 && <span style={muted}>({waiting.length} waiting for a meeting)</span>}
        </h3>
        {!open && <button className="btn btn-ghost btn-sm" onClick={() => setOpen(true)} id="client-call-log">Client called</button>}
      </div>

      {open && (
        <form onSubmit={save} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10, alignItems: 'end', marginBottom: 12 }}>
          <div className="form-group" style={{ margin: 0 }}>
            <label className="form-label" htmlFor="client-call-note">What did they want? (optional)</label>
            <input className="form-input" id="client-call-note" maxLength={500} placeholder="e.g. Wants to review his SIP"
              value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          <div className="form-group" style={{ margin: 0 }}>
            <label className="form-label" htmlFor="client-call-when">When (leave empty for now)</label>
            <input type="datetime-local" className="form-input" id="client-call-when" value={when} onChange={(e) => setWhen(e.target.value)} />
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary btn-sm" disabled={saving} id="client-call-save">{saving ? 'Saving…' : 'Log call'}</button>
          </div>
        </form>
      )}

      {calls.length === 0 && !open && (
        <p style={{ ...muted, margin: 0 }}>When this client phones and asks to meet, log it here. If nobody meets them within 2 days, the RM and their manager are told.</p>
      )}
      {shown.map((c) => {
        const s = STATE[c.state];
        return (
          <div key={c.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', padding: '8px 0', borderTop: '1px solid var(--border)', fontSize: '0.85rem' }}>
            <div>
              <div><strong>Called {formatDate(c.called_at)}</strong> <span style={muted}>{formatTime(c.called_at)}{c.logged_by_name ? ` · logged by ${c.logged_by_name}` : ''}</span></div>
              {c.note && <div>{c.note}</div>}
              {c.state === 'closed' && <div style={muted}>Reason: {c.closed_reason}</div>}
              {c.next_booked && (c.state === 'waiting' || c.state === 'overdue') && (
                <div style={muted}>Meeting booked for {formatDate(c.next_booked)}, {formatTime(c.next_booked)}</div>
              )}
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexShrink: 0 }}>
              <span style={{ padding: '3px 8px', borderRadius: 6, background: s.bg, fontWeight: s.strong ? 700 : 500, fontSize: '0.78rem' }}>{s.label(c)}</span>
              {(c.state === 'waiting' || c.state === 'overdue') && (
                <button className="btn btn-ghost btn-sm" onClick={() => close(c)} id={`client-call-close-${c.id}`}>No meeting needed</button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
