import { useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { Mail, ArrowDownLeft, ArrowUpRight, ExternalLink, RefreshCw } from 'lucide-react';
import { getClientEmails, fetchClientEmails } from '../../api/clientEmailsApi';
import { formatDateTime } from '../../utils/dates';

/**
 * Client email history from Gmail (IWS uses Google Workspace; RMs share fin@ / fin2@). Emails written in
 * Gmail to or from this client, next to the ones sent from the CRM (those are on the Activity tab). "Fetch
 * from my Gmail" reads only the mailbox the signed-in person connected; each email shows which mailbox it
 * is in. Only the subject and first lines are kept.
 * Hidden completely until the admin switches the feature on.
 */
export default function ClientEmails({ leadId }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    let live = true;
    setData(null);
    getClientEmails(leadId).then((d) => { if (live) setData(d); }).catch(() => {});
    return () => { live = false; };
  }, [leadId]);

  if (!data || !data.enabled) return null;

  const run = async () => {
    setBusy(true);
    try {
      const d = await fetchClientEmails(leadId);
      setData(d);
      toast.success(d.added ? `${d.added} new email(s) added` : 'No new emails');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not fetch emails. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  const muted = { color: 'var(--text-muted)', fontSize: '0.78rem' };
  const items = showAll ? data.items : data.items.slice(0, 5);

  return (
    <div className="glass-card" style={{ padding: 20, marginBottom: 20 }} id="client-emails">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <h3 style={{ margin: 0, fontSize: '1rem', display: 'flex', gap: 6, alignItems: 'center' }}>
          <Mail size={16} /> Client emails {data.items.length > 0 && <span style={muted}>({data.items.length})</span>}
        </h3>
        {data.client_has_email && (
          <button className="btn btn-ghost btn-sm" onClick={run} disabled={busy} id="client-emails-fetch"
            title={data.google_connected ? 'Looks in the Gmail you connected (e.g. fin@) for emails with this client' : 'Connect Google on the Appointments page first'}>
            <RefreshCw size={13} /> {busy ? 'Looking…' : 'Fetch from my Gmail'}
          </button>
        )}
      </div>
      <p style={{ ...muted, margin: '4px 0 10px' }}>
        {data.client_has_email
          ? 'Emails with this client from Gmail (subject and first lines only). Emails sent from the CRM are on the Activity tab.'
          : 'This client has no email address yet.'}
      </p>

      {data.items.length === 0 && data.client_has_email && (
        <p style={{ margin: 0, fontSize: '0.88rem' }}>Nothing fetched yet. Click "Fetch from my Gmail".</p>
      )}
      {items.map((e) => (
        <div key={e.id} style={{ padding: '8px 0', borderTop: '1px solid var(--border)', fontSize: '0.88rem' }}>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            {e.direction === 'in'
              ? <ArrowDownLeft size={14} aria-label="From the client" color="#16a34a" />
              : <ArrowUpRight size={14} aria-label="To the client" color="#2563eb" />}
            <strong style={{ overflowWrap: 'anywhere' }}>{e.subject || '(no subject)'}</strong>
            <span style={muted}>{formatDateTime(e.sent_at)} · {e.direction === 'in' ? 'from client' : 'to client'}{e.mailbox ? ` · ${e.mailbox}` : ''}</span>
            {e.open_url && (
              <a href={e.open_url} target="_blank" rel="noreferrer" style={{ ...muted, display: 'inline-flex', gap: 3, alignItems: 'center' }}>
                Open in Gmail <ExternalLink size={11} />
              </a>
            )}
          </div>
          {e.snippet && <div style={{ color: 'var(--text-secondary)', marginTop: 2, overflowWrap: 'anywhere' }}>{e.snippet}</div>}
        </div>
      ))}
      {data.items.length > 5 && (
        <button className="btn btn-ghost btn-sm" style={{ marginTop: 6 }} onClick={() => setShowAll(!showAll)}>
          {showAll ? 'Show fewer' : `Show all ${data.items.length}`}
        </button>
      )}
    </div>
  );
}
