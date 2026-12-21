import { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { StickyNote } from 'lucide-react';
import { getClientNotes, saveClientNotes } from '../../api/clientNotesApi';
import { formatDate } from '../../utils/dates';

/**
 * Client notes on the client's page (IWS meeting, 10 Dec 2026, and the client profile mock-up).
 * Lasting preferences kept apart from day-to-day activity so they never get buried. The client's RM,
 * Back Office and admin edit them ("RMs can edit the client notes directly"); a manager reads them.
 * The server decides who may edit (`can_edit`) and refuses PAN, Aadhaar and bank numbers.
 */
const HINTS = {
  risk_appetite: 'e.g. Conservative; prefers low-volatility funds',
  meeting_preference: 'e.g. Thursdays after 5 pm, at home',
  review_frequency: 'e.g. Every 3 months',
  avoid: 'e.g. Calls before 10 am',
  family: "e.g. Daughter's education goal, 2032",
  contact_preference: 'e.g. Prefers email; calls only after 6 pm',
  other: 'Anything else worth remembering',
};

export default function ClientNotes({ leadId, onChange }) {
  const [notes, setNotes] = useState(null);
  const [draft, setDraft] = useState({});
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getClientNotes(leadId).then((n) => { if (!cancelled) setNotes(n); }).catch(() => {});
    return () => { cancelled = true; };
  }, [leadId]);

  if (!notes) return null;

  const filled = notes.fields.filter((f) => f.value);
  const startEdit = () => {
    setDraft(Object.fromEntries(notes.fields.map((f) => [f.key, f.value || ''])));
    setEditing(true);
  };

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const saved = await saveClientNotes(leadId, draft);
      setNotes(saved); setEditing(false); toast.success('Client notes saved'); onChange?.();
    } catch (err) {
      const detail = err.response?.data?.detail;
      toast.error(typeof detail === 'string' ? detail : 'Could not save the notes (each note is at most 500 characters)');
    } finally {
      setSaving(false);
    }
  };

  const box = { padding: 20, marginBottom: 20, background: 'rgba(245,158,11,0.08)', border: '1px solid rgba(245,158,11,0.35)', borderRadius: 14 };
  const muted = { color: 'var(--text-muted)', fontSize: '0.78rem' };

  return (
    <section style={box} id="client-notes" aria-labelledby="client-notes-h">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 4 }}>
        <h3 id="client-notes-h" style={{ margin: 0, fontSize: '1rem', display: 'flex', gap: 6, alignItems: 'center' }}>
          <StickyNote size={16} /> Client notes
        </h3>
        {notes.can_edit && !editing && (
          <button className="btn btn-ghost btn-sm" onClick={startEdit} id="client-notes-edit">{filled.length ? 'Edit' : '+ Add notes'}</button>
        )}
      </div>
      <p style={{ ...muted, margin: '0 0 12px' }}>
        Lasting preferences, kept apart from day-to-day activity. No PAN, Aadhaar or bank details here.
      </p>

      {editing ? (
        <form onSubmit={save} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 12 }}>
          {notes.fields.map((f) => (
            <div className="form-group" style={{ margin: 0 }} key={f.key}>
              <label className="form-label" htmlFor={`client-notes-${f.key}`}>{f.label}</label>
              <textarea className="form-input" id={`client-notes-${f.key}`} rows={2} maxLength={500} placeholder={HINTS[f.key]}
                value={draft[f.key]} onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })} />
            </div>
          ))}
          <div style={{ display: 'flex', gap: 8, gridColumn: '1 / -1', justifyContent: 'flex-end' }}>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary btn-sm" disabled={saving} id="client-notes-save">{saving ? 'Saving…' : 'Save notes'}</button>
          </div>
        </form>
      ) : filled.length === 0 ? (
        <p style={{ margin: 0, fontSize: '0.85rem' }}>
          {notes.can_edit ? 'Nothing yet. Add how this client likes to be met, how often to review, and anything to avoid.' : 'The RM has not added notes for this client yet.'}
        </p>
      ) : (
        <dl style={{ margin: 0, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '10px 24px', fontSize: '0.88rem' }}>
          {filled.map((f) => (
            <div key={f.key}>
              <dt style={{ fontWeight: 700 }}>{f.label}</dt>
              <dd style={{ margin: '2px 0 0', whiteSpace: 'pre-wrap' }}>{f.value}</dd>
            </div>
          ))}
        </dl>
      )}

      {notes.updated_at && !editing && (
        <div style={{ ...muted, marginTop: 12 }}>Last updated by {notes.updated_by_name || '—'} · {formatDate(notes.updated_at)}</div>
      )}
    </section>
  );
}
