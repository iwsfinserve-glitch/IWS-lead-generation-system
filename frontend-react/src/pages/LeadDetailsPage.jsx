import { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { ArrowLeft, Calendar, Edit, Lock, Mail, MapPin, Phone, Trash2, User } from 'lucide-react';
import Navbar from '../components/layout/Navbar';
import { StatusBadge, STATUS_DISPLAY } from '../components/common/StatusBadge';
import { getLead, getLeadTimeline, addTimelineNote, updateTimelineNote, correctTimelineTime, updateLead, deleteLead, claimLead, getLeadUpdateRequests } from '../api/leadsApi';
import { getLeadAIScore, triggerLeadAIScore, getLeadAIContactTiming, triggerLeadAIContactTiming } from '../api/aiApi';

import { createLeadTransfer, createDirectLeadTransfer, getTransferTargets } from '../api/usersApi';
import { useAuth } from '../context/AuthContext';
import toast from 'react-hot-toast';
import ScheduleAppointmentModal from '../components/modals/ScheduleAppointmentModal';
import CreateTaskModal from '../components/modals/CreateTaskModal';
import ClientTasksAppointments from '../components/common/ClientTasksAppointments';
import ClientCalls from '../components/common/ClientCalls';
import ClientNotes from '../components/common/ClientNotes';
import CatchUpCard from '../components/common/CatchUpCard';
import ClientEmails from '../components/common/ClientEmails';
import LeadUpdateRequestModal from '../components/modals/LeadUpdateRequestModal';
import { formatDate, formatTime } from '../utils/dates';

const EVENT_STYLES = {
  status_change:      { border: '#2196F3', bg: 'rgba(33,150,243,0.07)', icon: 'Refresh' },
  note:               { border: '#4CAF50', bg: 'rgba(76,175,80,0.07)',  icon: 'Note' },
  lead_created:       { border: '#9C27B0', bg: 'rgba(156,39,176,0.07)', icon: 'New' },
  appointment_booked: { border: '#FF9800', bg: 'rgba(255,152,0,0.07)',  icon: 'Appt' },
  client_called:      { border: '#EF4444', bg: 'rgba(239,68,68,0.07)',  icon: 'Call' },
  task_completed:     { border: '#10B981', bg: 'rgba(16,185,129,0.07)', icon: 'Done' },
};

// Activity filters on the client page (client profile mock-up). Anything not listed falls under "Other".
const ACTIVITY_GROUPS = [
  { key: 'note',     label: 'Notes',          types: ['note', 'client_notes_updated'] },
  { key: 'call',     label: 'Calls',          types: ['client_called', 'client_call_closed'] },
  { key: 'meeting',  label: 'Meetings',       types: ['appointment_booked', 'appointment_updated', 'appointment_cancelled'] },
  { key: 'email',    label: 'Emails',         types: ['email_sent'] },
  { key: 'whatsapp', label: 'WhatsApp',       types: ['whatsapp_message'] },
  { key: 'task',     label: 'Tasks',          types: ['task_completed', 'task_cancelled'] },
  { key: 'status',   label: 'Status changes', types: ['status_change'] },
];
// A task done with "what happened" counts as that kind of contact (a call, a meeting…); other task entries are Tasks.
const OUTCOME_GROUP = { meeting: 'meeting', call: 'call', whatsapp: 'whatsapp', email: 'email', note: 'note' };
const OUTCOME_LABEL = { meeting: 'Meeting', call: 'Call', whatsapp: 'WhatsApp', email: 'Email', note: 'Note' };
// Time corrections (mock-up): an entry's real time is `occurred_at` if someone corrected it, else when it was logged.
const CORRECTABLE = ['note', 'task_completed'];
const whenOf = (entry) => entry.event_metadata?.occurred_at || entry.created_at;
const toLocalInput = (iso) => {           // ISO → the "YYYY-MM-DDTHH:mm" a datetime-local box wants, in local time
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

const groupOf = (entry) => (entry.event_type === 'task_completed' && OUTCOME_GROUP[entry.event_metadata?.outcome_type])
  || ACTIVITY_GROUPS.find((g) => g.types.includes(entry.event_type))?.key || 'other';

const ALL_STATUSES = [
  { api: 'unassigned', label: 'Unassigned' },
  { api: 'new', label: 'New' },
  { api: 'in_progress', label: 'In Progress' },
  { api: 'potential', label: 'Potential' },
  { api: 'non_potential', label: 'Non-Potential' },
  { api: 'converted_to_investor', label: 'Converted to Investor' },
  { api: 'existing_investor', label: 'Existing Investor' },
];

// ── AI Insights Section ──────────────────────────────────────────────
function AIInsightsSection({ leadId, lastInteractionTime }) {
  const [score, setScore]   = useState(null);
  const [timing, setTiming] = useState(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [aiOff, setAiOff] = useState(false);   // the server has no Gemini key yet

  const fetchOrGenerateInsights = async (forceGenerate = false) => {
    try {
      let s = null;
      let t = null;

      if (!forceGenerate) {
        s = await getLeadAIScore(leadId).catch((e) => e.response?.status === 404 ? null : Promise.reject(e));
        t = await getLeadAIContactTiming(leadId).catch(() => null);
      }

      // If no score exists yet, or forceGenerate is true, trigger generation automatically (sequentially to avoid 429 rate limits)
      if (!s || forceGenerate) {
        setGenerating(true);
        const notSetUp = (e) => { if (e.response?.data?.code === 'AI_NOT_CONFIGURED') setAiOff(true); return null; };
        const genS = await triggerLeadAIScore(leadId).catch(notSetUp);
        const genT = await triggerLeadAIContactTiming(leadId).catch(() => null);
        if (genS) s = genS;
        if (genT) t = genT;
      }

      setScore(s);
      setTiming(t);
    } catch {
      // silently ignore
    } finally {
      setLoading(false);
      setGenerating(false);
    }
  };

  useEffect(() => {
    fetchOrGenerateInsights(false);
  }, [leadId]);

  useEffect(() => {
    if (!lastInteractionTime) return;
    fetchOrGenerateInsights(true);
  }, [lastInteractionTime]);

  if (loading || generating) return (
    <div style={{ padding: 20, color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: 10 }}>
      <div className="spinner spinner-sm" />
      <span>{generating ? 'Generating AI insights…' : 'Fetching AI insights…'}</span>
    </div>
  );

  const labelColors = { hot: '#ef4444', warm: '#f59e0b', cold: '#3b82f6' };

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
        <h3 style={{ margin: 0, fontSize: '1rem' }}>AI Insights</h3>
      </div>

      {score ? (
        <div className="ai-card" style={{ borderLeftColor: labelColors[score.label?.toLowerCase()] || 'var(--primary)' }}>
          <div className="ai-card-header">
            <span className="ai-card-title">{score.label?.toUpperCase()} LEAD</span>
            <span className="badge" style={{ background: labelColors[score.label?.toLowerCase()] || 'var(--primary)', color: '#fff', border: 'none' }}>
              Score: {Math.round(score.score)}/100
            </span>
          </div>
          {score.reasoning && <p style={{ fontSize: '0.87rem', color: 'var(--text-secondary)', fontStyle: 'italic', marginBottom: 8 }}>"{score.reasoning}"</p>}
          {score.key_signals?.length > 0 && (
            <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: 8 }}>
              <strong>Key signals:</strong> {score.key_signals.join(', ')}
            </div>
          )}
          {score.suggested_next_action && (
            <div style={{ padding: '8px 12px', background: 'rgba(99,102,241,0.1)', borderRadius: 6, fontSize: '0.83rem', borderLeft: '3px solid var(--primary)' }}>
              <strong>Suggested action:</strong> {score.suggested_next_action}
            </div>
          )}
        </div>
      ) : (
        <p style={{ color: 'var(--text-muted)', fontSize: '0.875rem', marginBottom: 12 }}>
          {aiOff ? "AI insights aren't set up yet. An admin needs to add the Gemini key on the server." : 'No AI insights available yet.'}
        </p>
      )}

      {timing?.has_sufficient_data ? (
        <div className="ai-card" style={{ marginTop: 12 }}>
          <div className="ai-card-header">
            <span className="ai-card-title">Best Time to Contact</span>
            <span className="badge badge-manager">Confidence: {(timing.confidence || 'medium').toUpperCase()}</span>
          </div>
          <div style={{ fontSize: '0.875rem', color: 'var(--text-secondary)' }}>
            <strong>Days:</strong> {(timing.suggested_days || []).join(', ') || 'N/A'} &nbsp;|&nbsp;
            <strong>Window:</strong> {timing.suggested_window || 'Flexible'}
          </div>
          {timing.reasoning && <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: 6, fontStyle: 'italic' }}>{timing.reasoning}</p>}
        </div>
      ) : timing ? (
        <p style={{ color: 'var(--text-muted)', fontSize: '0.82rem', marginTop: 12 }}>{timing.reasoning}</p>
      ) : null}
    </div>
  );
}

// ── Main Lead Details Page ───────────────────────────────────────────
export default function LeadDetailsPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user, isAdmin, isManagerOrAdmin } = useAuth();

  const [lead, setLead]           = useState(null);
  const [timeline, setTimeline]   = useState([]);
  const [loading, setLoading]     = useState(true);
  const [note, setNote]           = useState('');
  const [tab, setTab]             = useState('activity');   // activity | tasks | appointments
  const [activityFilter, setActivityFilter] = useState('all');
  const [counts, setCounts]       = useState({ tasks: 0, appointments: 0 });
  const [addingNote, setAddingNote] = useState(false);
  const [lastInteractionTime, setLastInteractionTime] = useState(null);

  const [editingNoteId, setEditingNoteId] = useState(null);
  const [fixing, setFixing] = useState(null);   // { id, when, reason } while correcting an entry's time
  const [editingNoteText, setEditingNoteText] = useState('');
  const [savingNoteId, setSavingNoteId] = useState(null);

  const [newStatus, setNewStatus]       = useState('');
  const [newLastContact, setNewLastContact] = useState('');
  const [newDob, setNewDob]             = useState('');
  const [saving, setSaving]             = useState(false);

  const [reps, setReps]     = useState([]);
  const [transferTo, setTransferTo] = useState('');
  const [transferReason, setTransferReason] = useState('');
  const [transferring, setTransferring] = useState(false);

  const [showApptModal, setShowApptModal] = useState(false);
  const [showTaskModal, setShowTaskModal] = useState(false);
  const [listsKey, setListsKey] = useState(0);   // bump to reload the client's tasks and appointments
  const [showUpdateReqModal, setShowUpdateReqModal] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [pendingUpdateReq, setPendingUpdateReq] = useState(null);
  const [loadError, setLoadError] = useState('');

  useEffect(() => {
    Promise.all([getLead(id), getLeadTimeline(id)])
      .then(([l, t]) => {
        setLead(l);
        setTimeline(t);
        setNewStatus(l.status);
        setNewLastContact(l.last_contact || '');
        setNewDob(l.dob || '');
      })
      .catch((err) => {
        // 403: the lead belongs to someone outside your team; 404: it no longer exists.
        const detail = err.response?.data?.detail;
        setLoadError(typeof detail === 'string' ? detail : 'Failed to load lead');
      })
      .finally(() => setLoading(false));

    getTransferTargets().then(setReps).catch(() => {});

    // Check for pending update requests on this lead (for the badge)
    getLeadUpdateRequests({ status: 'pending' })
      .then((reqs) => {
        const match = reqs.find((r) => String(r.lead_id) === String(id));
        setPendingUpdateReq(match || null);
      })
      .catch(() => {});
  }, [id]);

  const shownTimeline = (activityFilter === 'all' ? timeline : timeline.filter((e) => groupOf(e) === activityFilter))
    .slice().sort((a, b) => new Date(whenOf(b)) - new Date(whenOf(a)));   // by when it happened

  const saveTimeFix = async () => {
    if (!fixing.when) { toast.error('Pick the date and time it happened'); return; }
    if (fixing.reason.trim().length < 5) { toast.error('Please give a reason (at least 5 characters)'); return; }
    try {
      const updated = await correctTimelineTime(id, fixing.id, { occurred_at: new Date(fixing.when).toISOString(), reason: fixing.reason.trim() });
      setTimeline((t) => t.map((e) => (e.id === updated.id ? updated : e)));
      setFixing(null); toast.success('Time corrected');
    } catch (err) {
      const detail = err.response?.data?.detail;
      toast.error(typeof detail === 'string' ? detail : 'Could not correct the time');
    }
  };
  const canUpdate = user && (isManagerOrAdmin || String(lead?.assigned_rep_id) === String(user.id));

  const handleSave = async () => {
    setSaving(true);
    try {
      const updates = {};
      if (newStatus !== lead.status) updates.status = newStatus;
      if (newLastContact !== (lead.last_contact || '')) updates.last_contact = newLastContact;
      if (newDob !== (lead.dob || '')) updates.dob = newDob || null;
      if (Object.keys(updates).length === 0) { toast('No changes to save.'); return; }
      await updateLead(id, updates);
      toast.success('Lead updated!');
      const updated = await getLead(id);
      setLead(updated);
      const t = await getLeadTimeline(id);
      setTimeline(t);
    } catch {
      toast.error('Update failed');
    } finally {
      setSaving(false);
    }
  };

  const handleAddNote = async () => {
    if (!note.trim()) { toast.error('Note cannot be empty'); return; }
    setAddingNote(true);
    try {
      await addTimelineNote(id, { event_type: 'note', event_metadata: { note: note.trim() } });
      setNote('');
      toast.success('Note added!');
      setLastInteractionTime(Date.now());
      const t = await getLeadTimeline(id);
      setTimeline(t);
    } catch {
      toast.error('Failed to add note');
    } finally {
      setAddingNote(false);
    }
  };

  const handleEditNoteSubmit = async (entryId) => {
    if (!editingNoteText.trim()) return;
    setSavingNoteId(entryId);
    try {
      await updateTimelineNote(id, entryId, { note: editingNoteText.trim() });
      toast.success('Note updated!');
      setEditingNoteId(null);
      setLastInteractionTime(Date.now());
      const t = await getLeadTimeline(id);
      setTimeline(t);
    } catch {
      toast.error('Failed to update note');
    } finally {
      setSavingNoteId(null);
    }
  };

  const handleClaim = async () => {
    try {
      await claimLead(id);
      toast.success('Lead claimed!');
      const updated = await getLead(id);
      setLead(updated);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Claim failed');
    }
  };

  const handleTransfer = async () => {
    if (!transferTo) { toast.error('Select a rep'); return; }
    setTransferring(true);
    try {
      if (isManagerOrAdmin) {
        // Direct transfer — no approval needed
        await createDirectLeadTransfer({ lead_id: parseInt(id), to_user_id: parseInt(transferTo), reason: transferReason || undefined });
        toast.success('Lead transferred successfully!');
        // Refresh lead so the assigned rep updates in the UI immediately
        const updated = await getLead(id);
        setLead(updated);
        const t = await getLeadTimeline(id);
        setTimeline(t);
      } else {
        // Sales rep — submit a request for manager approval
        await createLeadTransfer({ lead_id: parseInt(id), to_user_id: parseInt(transferTo), reason: transferReason || undefined });
        toast.success('Transfer request submitted!');
      }
      setTransferTo('');
      setTransferReason('');
    } catch (err) {
      toast.error(err?.response?.data?.detail || 'Transfer failed');
    } finally {
      setTransferring(false);
    }
  };

  const handleDelete = async () => {
    setDeleting(true);
    try {
      await deleteLead(id);
      toast.success('Lead deleted');
      navigate('/leads');
    } catch {
      toast.error('Delete failed');
      setDeleting(false);
    }
  };

  if (loading) return (
    <>
      <Navbar title="Lead Details" />
      <div className="loading-center" style={{ height: 'calc(100vh - 60px)' }}>
        <div className="spinner spinner-lg" />
      </div>
    </>
  );

  if (!lead) return (
    <>
      <Navbar title="Lead Details" />
      <div className="page-container">
        <div className="empty-state">
          <div className="empty-state-title">{loadError || 'Lead not found'}</div>
          <button className="btn btn-ghost btn-sm" onClick={() => navigate('/leads')} id="lead-load-error-back">
            Back to Lead Database
          </button>
        </div>
      </div>
    </>
  );

  // For managers/admins the targets already exclude self (backend handles it);
  // for sales reps we also filter self out client-side for safety.
  const otherReps = reps.filter((r) => r.id !== user?.id);

  const formatTimelineBody = (entry) => {
    const meta = entry.event_metadata || {};
    switch (entry.event_type) {
      case 'status_change':
        return `${STATUS_DISPLAY[meta.old_status] || meta.old_status} → ${STATUS_DISPLAY[meta.new_status] || meta.new_status}${meta.note ? ` — ${meta.note}` : ''}`;
      case 'note':
        return meta.note || '';
      case 'lead_created':
        return `Lead created from ${meta.source || 'unknown'}${meta.referred_by ? ` (Referred by ${meta.referred_by})` : ''}`;
      case 'appointment_booked':
        return `Appointment: ${meta.title || ''}${meta.mode ? ` · ${meta.mode.replace('_',' ')}` : ''}`;
      case 'client_called':
        return `Client called${meta.note ? ` — ${meta.note}` : ''} (logged by ${meta.logged_by || 'someone'})`;
      case 'client_call_closed':
        return `Closed without a meeting by ${meta.closed_by || 'someone'}: ${meta.reason || ''}`;
      case 'task_completed':
        return meta.outcome
          ? `${OUTCOME_LABEL[meta.outcome_type] || 'Note'}: ${meta.outcome} (completed with the task "${meta.title}")`
          : `Task done: ${meta.title}`;
      case 'task_cancelled':
        return `Task cancelled: ${meta.title}${meta.reason ? ` — reason: ${meta.reason}` : ''}`;
      case 'client_notes_updated':
        return `Client notes updated: ${(meta.changed || []).join(', ')}`;
      case 'lead_transferred':
        return `Moved to ${meta.assigned_to || 'another RM'}${meta.reason ? ` — ${meta.reason}` : ''}`;
      default:
        return entry.event_type.replace(/_/g, ' ');
    }
  };

  return (
    <>
      <Navbar title="Lead Details" />
      <div className="page-container">
        {/* Back */}
        <button className="btn btn-ghost btn-sm" style={{ marginBottom: 16 }} onClick={() => navigate(-1)} id="lead-details-back-btn">
          <ArrowLeft size={14} /> Back
        </button>

        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 14, marginBottom: 6, flexWrap: 'wrap' }}>
          <h1 style={{ margin: 0 }}>{lead.name}</h1>
          {lead.profession && <span style={{ color: 'var(--text-secondary)', fontSize: '1.1rem' }}>{lead.profession}</span>}
          <StatusBadge status={lead.status} />
        </div>

        {/* Contact info */}
        <div className="glass-card" style={{ padding: '18px 20px', marginBottom: 24 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 16 }}>
            {[
              { icon: Mail, label: 'Email', value: lead.email },
              { icon: Phone, label: 'Phone', value: lead.phone_number },
              { icon: User, label: 'Source', value: lead.source_detail ? `${lead.source_name} (${lead.source_detail})` : lead.source_name },
              { icon: User, label: 'Assigned Rep', value: lead.assigned_rep_name || 'Unassigned' },
              { icon: Calendar, label: 'Last Contact', value: lead.last_contact ? formatDate(lead.last_contact) : 'N/A' },
              { icon: MapPin, label: 'Address', value: lead.address || 'N/A' },
              { icon: Calendar, label: 'Date of Birth', value: lead.dob ? formatDate(lead.dob) : 'N/A' },
              { icon: User, label: 'Age', value: lead.age !== null ? `${lead.age} years` : 'N/A' },
            ].map(({ icon: Icon, label, value }) => (
              <div key={label}>
                <div style={{ fontSize: '0.7rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.5px', color: 'var(--text-muted)', marginBottom: 4, display: 'flex', gap: 5, alignItems: 'center' }}>
                  <Icon size={12} /> {label}
                </div>
                <div style={{ fontWeight: 600, fontSize: '0.9rem' }}>{value || 'N/A'}</div>
              </div>
            ))}
          </div>
          
          {/* Sales reps: Request field update button */}
          {!isManagerOrAdmin && (
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 16 }}>
              {pendingUpdateReq ? (
                <div style={{
                  display: 'flex', alignItems: 'center', gap: 6,
                  padding: '6px 12px', borderRadius: 8,
                  background: 'rgba(245,158,11,0.12)',
                  border: '1px solid rgba(245,158,11,0.35)',
                  fontSize: '0.8rem', color: 'var(--warning)', fontWeight: 600,
                }}>
                  ⏳ Update Pending Approval
                </div>
              ) : (
                <button
                  className="btn btn-secondary btn-sm"
                  onClick={() => setShowUpdateReqModal(true)}
                  id="lead-request-update-btn"
                  style={{ borderColor: 'rgba(99,102,241,0.4)', color: 'var(--primary)' }}
                >
                  <Edit size={14} /> Edit Lead Info
                </button>
              )}
            </div>
          )}
        </div>

        {/* Admin delete/edit */}
        {isAdmin && (
          <div style={{ display: 'flex', gap: 10, marginBottom: 24 }}>
            {!confirmDelete ? (
              <button className="btn btn-danger btn-sm" onClick={() => setConfirmDelete(true)} id="lead-delete-btn">
                <Trash2 size={14} /> Delete Lead
              </button>
            ) : (
              <>
                <span style={{ color: 'var(--warning)', fontSize: '0.875rem', alignSelf: 'center' }}>Permanently delete this lead?</span>
                <button className="btn btn-danger btn-sm" onClick={handleDelete} disabled={deleting} id="lead-delete-confirm-btn">
                  {deleting ? 'Deleting…' : 'Yes, Delete'}
                </button>
                <button className="btn btn-ghost btn-sm" onClick={() => setConfirmDelete(false)} id="lead-delete-cancel-btn">Cancel</button>
              </>
            )}
          </div>
        )}

        {/* Lasting client notes: the RM edits, the manager reads (IWS meeting, 10 Dec 2026) */}
        <CatchUpCard leadId={id} />
        <ClientNotes leadId={id} onChange={() => getLeadTimeline(id).then(setTimeline).catch(() => {})} />

        {/* Two-column layout */}
        <div className="detail-grid">
          {/* Left — Timeline + Actions */}
          <div>
            {/* Actions */}
            {canUpdate ? (
              <div className="glass-card" style={{ padding: 20, marginBottom: 20 }}>
                <h3 style={{ marginBottom: 16, fontSize: '1rem' }}>Actions</h3>

                <div style={{ marginBottom: 16 }}>
                  <label className="form-label">Change Status</label>
                  <select className="form-select" value={newStatus} onChange={(e) => setNewStatus(e.target.value)} id="lead-status-select">
                    {ALL_STATUSES.map((s) => <option key={s.api} value={s.api}>{s.label}</option>)}
                  </select>
                </div>
                <div style={{ marginBottom: 16 }}>
                  <label className="form-label">Last Contact Date</label>
                  <input type="date" className="form-input" value={newLastContact} onChange={(e) => setNewLastContact(e.target.value)} id="lead-last-contact-input" />
                </div>
                <div style={{ marginBottom: 16 }}>
                  <label className="form-label">Date of Birth</label>
                  <input type="date" className="form-input" value={newDob} onChange={(e) => setNewDob(e.target.value)} id="lead-dob-input" />
                </div>
                <button className="btn btn-primary btn-sm" onClick={handleSave} disabled={saving} id="lead-save-btn">
                  {saving ? 'Saving…' : 'Save Changes'}
                </button>

                <hr className="divider" />

                {/* Quick actions */}
                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                  <button className="btn btn-secondary btn-sm" onClick={() => setShowApptModal(true)} id="lead-book-appt-btn">
                    <Calendar size={14} /> Book Appointment
                  </button>
                  <button className="btn btn-secondary btn-sm" onClick={() => setShowTaskModal(true)} id="lead-add-task-btn">
                    <Edit size={14} /> Add Task
                  </button>
                </div>

                {/* Transfer */}
                {otherReps.length > 0 && (
                  <>
                    <hr className="divider" />
                    <h4 style={{ marginBottom: 12, fontSize: '0.9rem' }}>Transfer Lead</h4>
                    <select className="form-select" value={transferTo} onChange={(e) => setTransferTo(e.target.value)} style={{ marginBottom: 8 }} id="lead-transfer-select">
                      <option value="">Select rep…</option>
                      {otherReps.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                    </select>
                    <textarea
                      className="form-textarea"
                      placeholder="Reason (optional)"
                      value={transferReason}
                      onChange={(e) => setTransferReason(e.target.value)}
                      style={{ marginBottom: 8 }}
                      id="lead-transfer-reason"
                    />
                    <button className="btn btn-secondary btn-sm" onClick={handleTransfer} disabled={transferring} id="lead-transfer-btn">
                      {transferring
                        ? (isManagerOrAdmin ? 'Transferring…' : 'Submitting…')
                        : (isManagerOrAdmin ? 'Transfer' : 'Request Transfer')
                      }
                    </button>
                  </>
                )}
              </div>
            ) : (
              <div className="glass-card" style={{ padding: 20, marginBottom: 20 }}>
                {(!lead.assigned_rep_id || lead.status === 'unassigned') ? (
                  <div style={{ textAlign: 'center' }}>
                    <div style={{ color: 'var(--warning)', fontWeight: 700, fontSize: '1rem', marginBottom: 8 }}>Unassigned Lead</div>
                    <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginBottom: 14 }}>Claim it to assign it to yourself and begin working.</p>
                    <button className="btn btn-primary btn-full" onClick={handleClaim} id="lead-claim-btn">Claim This Lead</button>
                  </div>
                ) : (
                  <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                    <Lock size={18} color="var(--text-muted)" style={{ marginTop: 2 }} />
                    <div>
                      <div style={{ fontWeight: 700, marginBottom: 4 }}>Read-Only Mode</div>
                      <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
                        This lead is assigned to <strong>{lead.assigned_rep_name || 'another rep'}</strong>. Only the assigned rep or a manager can modify it.
                      </p>
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Calls from this client: flagged if not met within 2 days (IWS meeting, 10 Dec 2026) */}
            <ClientCalls leadId={id} refreshKey={listsKey} />

            {/* Emails with this client from Gmail (shown once the admin switches it on) */}
            <ClientEmails leadId={id} />

            {/* Activity, tasks and appointments in one card with tabs (client profile mock-up) */}
            <div className="glass-card" style={{ padding: 20 }} id="client-tabs">
              <div role="tablist" aria-label="Client sections" style={{ display: 'flex', gap: 4, flexWrap: 'wrap', borderBottom: '1px solid var(--border)', marginBottom: 16 }}>
                {[['activity', 'Activity'], ['tasks', `Tasks (${counts.tasks})`], ['appointments', `Appointments (${counts.appointments})`]].map(([key, label]) => (
                  <button key={key} type="button" role="tab" aria-selected={tab === key} id={`client-tab-${key}`}
                    onClick={() => setTab(key)}
                    style={{ minHeight: 40, padding: '0 14px', border: 0, background: 'transparent', cursor: 'pointer', fontWeight: 700, fontSize: '0.9rem', marginBottom: -1,
                      borderBottom: `3px solid ${tab === key ? 'var(--primary)' : 'transparent'}`, color: tab === key ? 'var(--text-primary)' : 'var(--text-muted)' }}>
                    {label}
                  </button>
                ))}
              </div>

              {/* Kept mounted (hidden) on the Activity tab so the tab counts stay filled in */}
              <div hidden={tab === 'activity'}>
                <ClientTasksAppointments leadId={id} refreshKey={listsKey} only={tab === 'appointments' ? 'appointments' : 'tasks'} onCounts={setCounts}
                  onTaskDone={() => getLeadTimeline(id).then(setTimeline).catch(() => {})} />
              </div>

              {tab === 'activity' && (<>

              {canUpdate && (
                <div style={{ marginBottom: 20 }}>
                  <textarea
                    className="form-textarea"
                    placeholder="Add a note or interaction…"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    id="lead-note-textarea"
                  />
                  <button className="btn btn-primary btn-sm" style={{ marginTop: 8 }} onClick={handleAddNote} disabled={addingNote} id="lead-add-note-btn">
                    {addingNote ? 'Adding…' : 'Add Note'}
                  </button>
                </div>
              )}

              {timeline.length > 0 && (
                <div role="group" aria-label="Filter activity" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 14 }}>
                  {[{ key: 'all', label: 'All' }, ...ACTIVITY_GROUPS, { key: 'other', label: 'Other' }].map((g) => {
                    const n = g.key === 'all' ? timeline.length : timeline.filter((e) => groupOf(e) === g.key).length;
                    if (n === 0 && g.key !== activityFilter) return null;
                    const on = activityFilter === g.key;
                    return (
                      <button key={g.key} type="button" aria-pressed={on} onClick={() => setActivityFilter(g.key)} id={`activity-filter-${g.key}`}
                        style={{ minHeight: 32, padding: '0 12px', borderRadius: 999, cursor: 'pointer', fontSize: '0.8rem', fontWeight: 600,
                          border: `1px solid ${on ? 'var(--primary)' : 'var(--border)'}`, background: on ? 'var(--primary)' : 'transparent', color: on ? '#fff' : 'var(--text-primary)' }}>
                        {g.label} ({n})
                      </button>
                    );
                  })}
                </div>
              )}

              {shownTimeline.length === 0 ? (
                <p style={{ color: 'var(--text-muted)', fontSize: '0.875rem' }}>{timeline.length === 0 ? 'No timeline entries yet.' : 'Nothing of this kind yet.'}</p>
              ) : (
                <div className="timeline">
                  {shownTimeline.map((entry) => {
                    const style = EVENT_STYLES[entry.event_type] || { border: '#999', bg: 'rgba(100,116,139,0.07)', icon: '•' };
                    const isNote = entry.event_type === 'note';
                    const canEdit = isNote && canUpdate && (entry.user_id === user?.id || isManagerOrAdmin);

                    return (
                      <div key={entry.id} className="timeline-entry" style={{ borderLeftColor: style.border, background: style.bg }}>
                        <div className="timeline-entry-header">
                          <span className="timeline-event-type" style={{ color: style.border }}>
                            {style.icon} {entry.event_type.replace(/_/g,' ')}
                          </span>
                          <span className="timeline-ts">{formatDate(whenOf(entry))}, {formatTime(whenOf(entry))}</span>
                        </div>
                        
                        {editingNoteId === entry.id ? (
                          <div style={{ marginTop: 8 }}>
                            <textarea
                              className="form-textarea"
                              value={editingNoteText}
                              onChange={(e) => setEditingNoteText(e.target.value)}
                              style={{ minHeight: '60px', marginBottom: '8px' }}
                            />
                            <div style={{ display: 'flex', gap: '8px' }}>
                              <button 
                                className="btn btn-primary btn-sm" 
                                onClick={() => handleEditNoteSubmit(entry.id)}
                                disabled={savingNoteId === entry.id}
                              >
                                {savingNoteId === entry.id ? 'Saving...' : 'Save'}
                              </button>
                              <button 
                                className="btn btn-ghost btn-sm" 
                                onClick={() => setEditingNoteId(null)}
                                disabled={savingNoteId === entry.id}
                              >
                                Cancel
                              </button>
                            </div>
                          </div>
                        ) : (
                          <>
                            <div style={{ fontSize: '0.9rem', color: 'var(--text-secondary)' }}>
                              {formatTimelineBody(entry)}
                            </div>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 4 }}>
                              <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                                {entry.user_name ? `by ${entry.user_name}` : (entry.event_metadata?.added_by || entry.event_metadata?.created_by ? `by ${entry.event_metadata.added_by || entry.event_metadata.created_by}` : '')}
                                {entry.event_metadata?.edited_at && ' (edited)'}
                              </div>
                              <span style={{ display: 'flex', gap: 4 }}>
                              {CORRECTABLE.includes(entry.event_type) && (entry.user_id === user?.id || isManagerOrAdmin) && fixing?.id !== entry.id && (
                                <button className="btn btn-ghost btn-sm" style={{ padding: '2px 6px', height: 'auto', fontSize: '0.75rem' }}
                                  id={`timeline-fix-${entry.id}`}
                                  onClick={() => setFixing({ id: entry.id, when: toLocalInput(whenOf(entry)), reason: '' })}>
                                  Correct time
                                </button>
                              )}
                              {canEdit && (
                                <button 
                                  className="btn btn-ghost btn-sm" 
                                  style={{ padding: '2px 6px', height: 'auto', fontSize: '0.75rem' }}
                                  onClick={() => {
                                    setEditingNoteId(entry.id);
                                    setEditingNoteText(entry.event_metadata?.note || '');
                                  }}
                                >
                                  <Edit size={12} style={{ marginRight: 4 }} /> Edit
                                </button>
                              )}
                              </span>
                            </div>
                            {(entry.event_metadata?.time_corrections || []).map((c) => (
                              <div key={c.at} style={{ fontSize: '0.75rem', color: 'var(--warning)', marginTop: 2 }}>
                                Time corrected by {c.by} · was {formatDate(c.was)}, {formatTime(c.was)} · reason: {c.reason}
                              </div>
                            ))}
                            {fixing?.id === entry.id && (
                              <div role="group" aria-label="Correct the time" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 8, marginTop: 8, alignItems: 'end' }}>
                                <div className="form-group" style={{ margin: 0 }}>
                                  <label className="form-label" htmlFor="timeline-fix-when">When it really happened</label>
                                  <input type="datetime-local" className="form-input" id="timeline-fix-when" value={fixing.when}
                                    max={toLocalInput(new Date().toISOString())} onChange={(e) => setFixing({ ...fixing, when: e.target.value })} />
                                </div>
                                <div className="form-group" style={{ margin: 0 }}>
                                  <label className="form-label" htmlFor="timeline-fix-reason">Reason</label>
                                  <input className="form-input" id="timeline-fix-reason" maxLength={300} placeholder="e.g. Logged the next morning"
                                    value={fixing.reason} onChange={(e) => setFixing({ ...fixing, reason: e.target.value })} />
                                </div>
                                <div style={{ display: 'flex', gap: 6 }}>
                                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setFixing(null)}>Cancel</button>
                                  <button type="button" className="btn btn-primary btn-sm" onClick={saveTimeFix} id="timeline-fix-save">Save time</button>
                                </div>
                              </div>
                            )}
                          </>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
              </>)}
            </div>
          </div>

          {/* Right — AI Insights */}
          <div className="glass-card" style={{ padding: 20 }}>
            <AIInsightsSection leadId={id} lastInteractionTime={lastInteractionTime} />
          </div>
        </div>
      </div>

      {showApptModal && <ScheduleAppointmentModal leadId={id} onClose={() => setShowApptModal(false)} onCreated={() => { setShowApptModal(false); setListsKey((k) => k + 1); toast.success('Appointment booked!'); }} />}
      {showTaskModal && <CreateTaskModal leadId={id} onClose={() => setShowTaskModal(false)} onCreated={() => { setShowTaskModal(false); setListsKey((k) => k + 1); toast.success('Task added!'); }} />}
      {showUpdateReqModal && (
        <LeadUpdateRequestModal
          lead={lead}
          onClose={() => setShowUpdateReqModal(false)}
          onSubmitted={() => {
            // Refresh pending badge
            getLeadUpdateRequests({ status: 'pending' })
              .then((reqs) => setPendingUpdateReq(reqs.find((r) => String(r.lead_id) === String(id)) || null))
              .catch(() => {});
          }}
        />
      )}
    </>
  );
}
