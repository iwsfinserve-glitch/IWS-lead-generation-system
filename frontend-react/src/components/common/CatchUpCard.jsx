import { useEffect, useState } from 'react';
import { Sparkles, RefreshCw } from 'lucide-react';
import { getCatchUp, makeCatchUp } from '../../api/aiApi';
import { formatDateTime } from '../../utils/dates';

/**
 * "Catch me up" on the client page (IWS mock-up: AI catch-up summary).
 * A short summary of where things stand, made by AI from the client's notes, open tasks, meetings and
 * history only. Useful after a break, when covering for a colleague, or for a manager. Nothing is made
 * until someone clicks the button; the latest summary is kept and shown with its date.
 */
export default function CatchUpCard({ leadId }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let live = true;
    setData(null);
    setError('');
    getCatchUp(leadId).then((d) => { if (live) setData(d); }).catch(() => {});   // 404 = none yet
    return () => { live = false; };
  }, [leadId]);

  const run = async () => {
    setBusy(true);
    setError('');
    try {
      setData(await makeCatchUp(leadId));
    } catch (err) {
      setError(err.response?.data?.detail || 'Could not make the summary. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  const box = { padding: 20, marginBottom: 20, background: 'rgba(99,102,241,0.07)', border: '1px solid rgba(99,102,241,0.3)', borderRadius: 14 };
  const muted = { color: 'var(--text-muted)', fontSize: '0.78rem' };
  const label = { fontWeight: 600, fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 10 };

  return (
    <section style={box} id="catch-up" aria-labelledby="catch-up-h">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <h3 id="catch-up-h" style={{ margin: 0, fontSize: '1rem', display: 'flex', gap: 6, alignItems: 'center' }}>
          <Sparkles size={16} /> Catch me up
        </h3>
        <button className="btn btn-ghost btn-sm" onClick={run} disabled={busy} id="catch-up-run">
          {busy ? 'Reading the history…' : data ? <><RefreshCw size={13} /> Refresh</> : 'Catch me up'}
        </button>
      </div>

      {!data && !error && !busy && (
        <p style={{ ...muted, margin: '6px 0 0' }}>
          A short AI summary of where things stand with this client, from the notes, tasks, meetings and history.
        </p>
      )}
      {error && <p style={{ color: 'var(--danger, #dc2626)', margin: '8px 0 0', fontSize: '0.88rem' }}>{error}</p>}

      {data && (
        <div style={{ fontSize: '0.9rem', marginTop: 8 }}>
          <p style={{ margin: 0 }}>{data.summary}</p>
          <div style={label}>Last contact</div>
          <div>{data.last_contact}</div>
          {data.open_items?.length > 0 && (
            <>
              <div style={label}>Still open</div>
              <ul style={{ margin: '2px 0 0', paddingLeft: 20 }}>
                {data.open_items.map((item, i) => <li key={i}>{item}</li>)}
              </ul>
            </>
          )}
          <div style={label}>Suggested next step</div>
          <div>{data.next_step}</div>
          <p style={{ ...muted, margin: '10px 0 0' }}>
            {data.has_sufficient_data
              ? <>Made by AI{data.generated_at ? ` on ${formatDateTime(data.generated_at)}` : ''}. Check the history before acting on it.</>
              : 'Nothing to summarise yet, so no AI was used.'}
          </p>
        </div>
      )}
    </section>
  );
}
