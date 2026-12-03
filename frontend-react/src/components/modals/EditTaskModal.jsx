import { useState } from 'react';
import Modal from '../common/Modal';
import LeadSearchSelect from '../common/LeadSearchSelect';
import { updateTask } from '../../api/tasksApi';
import { useAuth } from '../../context/AuthContext';
import toast from 'react-hot-toast';

const toTimeInput = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
};

/**
 * Edit a task's title, notes, priority, client and dates. A sales rep cannot move the dates of a task their
 * manager assigned (the server refuses it too); they use "Extend" to ask for a new date instead.
 */
export default function EditTaskModal({ task, onClose, onSaved }) {
  const { user, isSalesRep } = useAuth();
  const datesLocked = isSalesRep && task.assigned_by != null && String(task.assigned_by) !== String(user?.id);
  const [form, setForm] = useState({
    title: task.title || '',
    notes: task.notes || '',
    priority: task.priority || 'medium',
    lead_id: task.lead_id || '',
    due: task.due || '',
    due_time: toTimeInput(task.end_time),
  });
  const [saving, setSaving] = useState(false);
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (form.title.trim().length < 3) { toast.error('Task title must be at least 3 characters'); return; }
    const changes = {};
    if (form.title.trim() !== task.title) changes.title = form.title.trim();
    if ((form.notes.trim() || null) !== (task.notes || null)) changes.notes = form.notes.trim() || null;
    if (form.priority !== (task.priority || 'medium')) changes.priority = form.priority;
    const leadId = form.lead_id ? parseInt(form.lead_id, 10) : null;
    if (leadId !== (task.lead_id || null)) changes.lead_id = leadId;
    if (!datesLocked) {
      if ((form.due || null) !== (task.due || null)) changes.due = form.due || null;
      const newEnd = form.due && form.due_time ? new Date(`${form.due}T${form.due_time}:00`).toISOString() : null;
      const oldEnd = task.end_time ? new Date(task.end_time).toISOString() : null;
      if (newEnd !== oldEnd) changes.end_time = newEnd;
    }
    if (Object.keys(changes).length === 0) { onClose(); return; }
    setSaving(true);
    try {
      await updateTask(task.id, changes);
      toast.success('Task updated');
      onSaved?.();
    } catch (err) {
      const detail = err.response?.data?.detail;
      toast.error(typeof detail === 'string' ? detail : (Array.isArray(detail) ? detail[0].msg : 'Failed to update task'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal title="Edit Task" onClose={onClose}>
      <form onSubmit={handleSubmit} id="edit-task-form">
        <div className="form-group">
          <label className="form-label" htmlFor="edit-task-title">Title *</label>
          <input className="form-input" value={form.title} onChange={(e) => set('title', e.target.value)} id="edit-task-title" />
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="edit-task-lead">Client</label>
          <LeadSearchSelect id="edit-task-lead" value={form.lead_id} assignedRepId={task.user_id}
            initialLead={task.lead_id ? { id: task.lead_id, name: task.lead_name } : null}
            onChange={(id) => set('lead_id', id)} />
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="edit-task-priority">Priority</label>
          <select className="form-select" value={form.priority} onChange={(e) => set('priority', e.target.value)} id="edit-task-priority">
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <div className="form-group">
            <label className="form-label" htmlFor="edit-task-due">Due Date</label>
            <input type="date" className="form-input" value={form.due} disabled={datesLocked}
              onChange={(e) => set('due', e.target.value)} id="edit-task-due" />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="edit-task-time">Due / End Time</label>
            <input type="time" className="form-input" value={form.due_time} disabled={datesLocked}
              onChange={(e) => set('due_time', e.target.value)} id="edit-task-time" />
          </div>
        </div>
        {datesLocked && (
          <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: -6 }}>
            Your manager assigned this task, so use "Extend" to ask for a new date.
          </p>
        )}
        <div className="form-group">
          <label className="form-label" htmlFor="edit-task-notes">Notes</label>
          <textarea className="form-textarea" value={form.notes} onChange={(e) => set('notes', e.target.value)} id="edit-task-notes" />
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn-ghost" onClick={onClose} id="edit-task-cancel">Close</button>
          <button type="submit" className="btn btn-primary" disabled={saving} id="edit-task-submit">
            {saving ? 'Saving…' : 'Save changes'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
