import { useState } from 'react';
import Modal from '../common/Modal';
import { updateTask } from '../../api/tasksApi';
import toast from 'react-hot-toast';

/** Cancel a task with a reason. The task stays in the history (Cancelled tab); nothing is deleted. */
export default function CancelTaskModal({ task, onClose, onCancelled }) {
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (reason.trim().length < 3) { toast.error('Please give a reason for cancelling'); return; }
    setSaving(true);
    try {
      await updateTask(task.id, { status: 'cancelled', cancel_reason: reason.trim() });
      toast.success('Task cancelled');
      onCancelled?.();
    } catch (err) {
      const detail = err.response?.data?.detail;
      toast.error(typeof detail === 'string' ? detail : 'Failed to cancel task');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal title="Cancel Task" onClose={onClose}>
      <form onSubmit={handleSubmit} id="cancel-task-form">
        <p style={{ marginTop: 0 }}><strong>{task.title}</strong>{task.lead_name ? ` · ${task.lead_name}` : ''}</p>
        <div className="form-group">
          <label className="form-label" htmlFor="cancel-task-reason">Why is it being cancelled? *</label>
          <textarea className="form-textarea" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder="e.g. Client chose a lump sum instead of a SIP" id="cancel-task-reason" />
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn-ghost" onClick={onClose} id="cancel-task-close">Keep task</button>
          <button type="submit" className="btn btn-primary" disabled={saving} id="cancel-task-submit">
            {saving ? 'Cancelling…' : 'Cancel task'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
