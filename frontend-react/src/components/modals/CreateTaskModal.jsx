import { useState, useEffect } from 'react';
import Modal from '../common/Modal';
import LeadSearchSelect from '../common/LeadSearchSelect';
import { getTransferTargets } from '../../api/usersApi';
import { createTask } from '../../api/tasksApi';
import { useAuth } from '../../context/AuthContext';
import toast from 'react-hot-toast';

export default function CreateTaskModal({ leadId, defaultAssigneeId, onClose, onCreated }) {
  const { isManagerOrAdmin, user } = useAuth();
  const [reps, setReps]   = useState([]);
  const [form, setForm] = useState({
    lead_id: leadId || '',
    title: '',
    notes: '',
    due: '',
    due_time: '',
    assigned_to_id: defaultAssigneeId ? String(defaultAssigneeId) : '',   // e.g. opened from a team member's page
    priority: 'medium',
  });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    // Only people the server lets you assign to: a manager's direct reports, or for an admin everyone
    // except other admins (same rule as lead transfers).
    if (isManagerOrAdmin) {
      getTransferTargets().then(setReps).catch(() => toast.error('Could not load your team list'));
    }
  }, [isManagerOrAdmin]);

  // Lead search is limited to the leads of the person the task is for (the chosen rep, or yourself).
  const leadOwnerId = (isManagerOrAdmin && form.assigned_to_id) ? parseInt(form.assigned_to_id, 10) : user?.id;

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (form.title.trim().length < 3) { toast.error('Task title must be at least 3 characters'); return; }
    if (!form.lead_id) { toast.error('Lead is required'); return; }
    setSaving(true);
    try {
      let endTime = null;
      if (form.due && form.due_time) {
        endTime = new Date(`${form.due}T${form.due_time}:00`).toISOString();
      }

      const payload = {
        title:   form.title.trim(),
        lead_id: parseInt(form.lead_id, 10),
        priority: form.priority,
        notes:   form.notes.trim() || null,
        due:     form.due || null,
        end_time: endTime,
        user_id: form.assigned_to_id ? parseInt(form.assigned_to_id, 10) : user?.id,
      };
      await createTask(payload);
      onCreated?.();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to create task');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal title="Create Task" onClose={onClose}>
      <form onSubmit={handleSubmit} id="create-task-form">
        {!leadId && (
          <div className="form-group">
            <label className="form-label" htmlFor="task-lead-search">Lead *</label>
            <LeadSearchSelect id="task-lead-search" value={form.lead_id} assignedRepId={leadOwnerId}
              onChange={(id) => set('lead_id', id)} />
          </div>
        )}
        <div className="form-group">
          <label className="form-label">Title *</label>
          <input className="form-input" placeholder="e.g. Follow up with client" value={form.title}
            onChange={(e) => set('title', e.target.value)} id="task-title" />
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <div className="form-group">
            <label className="form-label">Due Date</label>
            <input type="date" className="form-input" value={form.due}
              onChange={(e) => set('due', e.target.value)} id="task-due" />
          </div>
          <div className="form-group">
            <label className="form-label">Due / End Time</label>
            <input type="time" className="form-input" value={form.due_time}
              onChange={(e) => set('due_time', e.target.value)} id="task-due-time" />
          </div>
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="task-priority">Priority</label>
          <select className="form-select" value={form.priority} onChange={(e) => set('priority', e.target.value)} id="task-priority">
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>
        {isManagerOrAdmin && (
          <div className="form-group">
            <label className="form-label">Assign To</label>
            <select className="form-select" value={form.assigned_to_id}
              onChange={(e) => setForm((f) => ({ ...f, assigned_to_id: e.target.value, lead_id: leadId || '' }))} id="task-assignee-select">
              <option value="">Myself</option>
              {reps.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          </div>
        )}
        <div className="form-group">
          <label className="form-label">Notes</label>
          <textarea className="form-textarea" placeholder="Task description…" value={form.notes}
            onChange={(e) => set('notes', e.target.value)} id="task-notes" />
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn-ghost" onClick={onClose} id="task-cancel">Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={saving} id="task-submit">
            {saving ? 'Creating…' : 'Create Task'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
