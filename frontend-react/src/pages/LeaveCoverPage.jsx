import { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { CalendarOff, ArrowRight } from 'lucide-react';
import Navbar from '../components/layout/Navbar';
import { endCover, getCoverOptions, getCovers, startCover } from '../api/coversApi';
import { useAuth } from '../context/AuthContext';
import { formatDate } from '../utils/dates';

/**
 * Leave cover (IWS call, 10 Dec 2026): when an RM is away, their clients go to a colleague until a return
 * date, with all their history (notes, emails, WhatsApp). On that date they come back automatically.
 * An RM arranges it for themselves; a manager for their team; admin and Back Office for anyone.
 */
export default function LeaveCoverPage() {
  const { user } = useAuth();
  const [options, setOptions] = useState(null);
  const [covers, setCovers] = useState([]);
  const [form, setForm] = useState({ away_user_id: '', cover_user_id: '', return_date: '', reason: '' });
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => {
    getCovers().then(setCovers).catch(() => toast.error('Could not load leave cover'));
  }, []);

  useEffect(() => {
    getCoverOptions().then((o) => {
      setOptions(o);
      if (o.away.length === 1) setForm((f) => ({ ...f, away_user_id: String(o.away[0].id) }));
    }).catch(() => toast.error('Could not load your team'));
    load();
  }, [load]);

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const awayName = options?.away.find((p) => String(p.id) === form.away_user_id)?.name;
  const coverName = options?.cover.find((p) => String(p.id) === form.cover_user_id)?.name;
  const coverChoices = (options?.cover || []).filter((p) => String(p.id) !== form.away_user_id);
  const ready = form.away_user_id && form.cover_user_id && form.return_date;

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) { toast.error('Choose who is away, who covers, and the return date'); return; }
    const isMe = Number(form.away_user_id) === user?.id;
    const sure = window.confirm(
      `${isMe ? 'All your clients' : `All of ${awayName}'s clients`} will move to ${coverName} until ${formatDate(form.return_date)}, ` +
      `then come back automatically. ${coverName} will see their notes, emails and WhatsApp history. Continue?`);
    if (!sure) return;
    setSaving(true);
    try {
      const c = await startCover({ away_user_id: Number(form.away_user_id), cover_user_id: Number(form.cover_user_id),
        return_date: form.return_date, reason: form.reason.trim() || null });
      toast.success(`${c.clients} client(s) moved to ${c.cover_name} until ${formatDate(c.return_date)}`);
      setForm((f) => ({ ...f, cover_user_id: '', return_date: '', reason: '' }));
      load();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not start the cover');
    } finally {
      setSaving(false);
    }
  };

  const finish = async (c) => {
    if (!window.confirm(`End the cover now? ${c.away_name}'s clients go back to ${c.away_name} straight away.`)) return;
    try {
      const r = await endCover(c.id);
      toast.success(`${r.given_back} client(s) back with ${r.away_name}` +
        (r.left_with_others ? `; ${r.left_with_others} had been moved to someone else and stay there` : ''));
      load();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not end the cover');
    }
  };

  const active = covers.filter((c) => c.status === 'active');
  const past = covers.filter((c) => c.status !== 'active');
  const cell = { padding: '8px', verticalAlign: 'top' };

  return (
    <>
      <Navbar title="Leave cover" />
      <div className="page-container" style={{ maxWidth: 980 }}>
        <section className="glass-card" style={{ padding: 20, marginBottom: 20 }}>
          <h2 style={{ margin: '0 0 4px', fontSize: '1.1rem', display: 'flex', gap: 8, alignItems: 'center' }}>
            <CalendarOff size={18} /> Hand clients over while someone is away
          </h2>
          <p style={{ margin: '0 0 14px', fontSize: '0.85rem', color: 'var(--text-muted)' }}>
            The colleague gets all the clients, with their notes, emails and WhatsApp history. On the return date the
            clients go back automatically. A client someone moves to another person in the meantime stays there.
          </p>
          {options && options.away.length === 0 && (
            <p style={{ color: 'var(--text-muted)' }}>There is nobody you can arrange cover for.</p>
          )}
          {options && options.away.length > 0 && options.cover.length === 0 && (
            <p style={{ color: 'var(--text-muted)' }}>Nobody else is in your team yet, so there is no one to hand over to. Ask your manager.</p>
          )}
          {options && options.away.length > 0 && options.cover.length > 0 && (
            <form onSubmit={submit} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 12, alignItems: 'end' }}>
              <div className="form-group" style={{ margin: 0 }}>
                <label className="form-label" htmlFor="cover-away">Who is away</label>
                <select className="form-select" id="cover-away" value={form.away_user_id} disabled={options.away.length === 1}
                  onChange={(e) => setForm((f) => ({ ...f, away_user_id: e.target.value, cover_user_id: '' }))}>
                  <option value="">Choose…</option>
                  {options.away.map((p) => <option key={p.id} value={p.id}>{p.id === user?.id ? `${p.name} (me)` : p.name}</option>)}
                </select>
              </div>
              <div className="form-group" style={{ margin: 0 }}>
                <label className="form-label" htmlFor="cover-by">Who covers</label>
                <select className="form-select" id="cover-by" value={form.cover_user_id} onChange={(e) => set('cover_user_id', e.target.value)}>
                  <option value="">Choose…</option>
                  {coverChoices.map((p) => <option key={p.id} value={p.id}>{p.name}{p.role === 'manager' ? ' (manager)' : ''}</option>)}
                </select>
              </div>
              <div className="form-group" style={{ margin: 0 }}>
                <label className="form-label" htmlFor="cover-return">Back on</label>
                <input type="date" className="form-input" id="cover-return" value={form.return_date}
                  min={options.earliest_return} max={options.latest_return} onChange={(e) => set('return_date', e.target.value)} />
              </div>
              <div className="form-group" style={{ margin: 0 }}>
                <label className="form-label" htmlFor="cover-reason">Reason (optional)</label>
                <input className="form-input" id="cover-reason" maxLength={300} placeholder="e.g. Annual leave" value={form.reason}
                  onChange={(e) => set('reason', e.target.value)} />
              </div>
              <div style={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                <span style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
                  {ready && <>{awayName} <ArrowRight size={13} /> {coverName} until {formatDate(form.return_date)}</>}
                </span>
                <button type="submit" className="btn btn-primary" disabled={saving || !ready} id="cover-start">
                  {saving ? 'Handing over…' : 'Start cover'}
                </button>
              </div>
            </form>
          )}
        </section>

        <section className="glass-card" style={{ padding: 20, marginBottom: 20 }} id="cover-active">
          <h2 style={{ margin: '0 0 10px', fontSize: '1.05rem' }}>Now ({active.length})</h2>
          {active.length === 0 ? <p style={{ color: 'var(--text-muted)', margin: 0 }}>Nobody is on leave cover.</p> : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.88rem', minWidth: 560 }}>
                <tbody>
                  {active.map((c) => (
                    <tr key={c.id} style={{ borderTop: '1px solid var(--border)' }}>
                      <td style={cell}><strong>{c.away_name}</strong> is away · <strong>{c.cover_name}</strong> covers {c.clients} client(s)
                        {c.reason && <div style={{ color: 'var(--text-muted)' }}>{c.reason}</div>}
                      </td>
                      <td style={cell}>Back on <strong>{formatDate(c.return_date)}</strong></td>
                      <td style={{ ...cell, textAlign: 'right' }}>
                        <button className="btn btn-ghost btn-sm" onClick={() => finish(c)} id={`cover-end-${c.id}`}>End now</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {past.length > 0 && (
          <section className="glass-card" style={{ padding: 20 }}>
            <h2 style={{ margin: '0 0 10px', fontSize: '1.05rem' }}>Earlier</h2>
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.85rem', minWidth: 560, color: 'var(--text-secondary)' }}>
                <tbody>
                  {past.map((c) => (
                    <tr key={c.id} style={{ borderTop: '1px solid var(--border)' }}>
                      <td style={cell}>{c.cover_name} covered {c.away_name} ({c.clients} client(s))</td>
                      <td style={cell}>{formatDate(c.created_at)} – {formatDate(c.ended_at)}</td>
                      <td style={cell}>{c.ended_by_name ? `Ended early by ${c.ended_by_name}` : 'Ended on the return date'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>
    </>
  );
}
