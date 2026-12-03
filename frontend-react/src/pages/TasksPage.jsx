import { useState, useEffect, useCallback } from 'react';
import { Link } from 'react-router-dom';
import { AlertCircle, Calendar, CheckCircle2, CheckSquare, Clock, Plus, User } from 'lucide-react';
import Navbar from '../components/layout/Navbar';
import Pagination from '../components/common/Pagination';
import CreateTaskModal from '../components/modals/CreateTaskModal';
import RequestDueDateModal from '../components/modals/RequestDueDateModal';
import EditTaskModal from '../components/modals/EditTaskModal';
import CancelTaskModal from '../components/modals/CancelTaskModal';
import { getTasks, updateTask, getDueDateRequests, updateDueDateRequest } from '../api/tasksApi';
import { useAuth } from '../context/AuthContext';
import toast from 'react-hot-toast';

const PAGE_SIZE = 15;
const PRIORITY_LABEL = { high: 'High', medium: 'Medium', low: 'Low' };

function TaskCard({ task, onComplete, onExtend, onEdit, onCancel, onReopen, isManagerOrAdmin, isSelf, currentUserId }) {
  const isPending   = task.status === 'needsAction';
  const isCompleted = task.status === 'completed';
  const isCancelled = task.status === 'cancelled';
  const canEdit     = isSelf || isManagerOrAdmin;
  // A rep can cancel only tasks they gave themselves; a manager-assigned task needs the manager.
  const canCancel   = isManagerOrAdmin || task.assigned_by == null || String(task.assigned_by) === String(currentUserId);
  const targetEnd   = task.end_time ? new Date(task.end_time) : (task.due ? new Date(`${task.due}T23:59:59`) : null);
  const isOverdue   = isPending && targetEnd && targetEnd < new Date();

  const formattedEndTime = task.end_time
    ? new Date(task.end_time).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })
    : null;

  return (
    <div className="glass-card" style={{ padding: 16, display: 'grid', gridTemplateColumns: '1fr auto', gap: 12, alignItems: 'start', opacity: isCancelled ? 0.75 : 1, borderLeft: `3px solid ${isOverdue ? 'var(--danger)' : isCompleted ? 'var(--success)' : isCancelled ? 'var(--text-muted)' : 'var(--primary)'}` }}>
      <div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6, flexWrap: 'wrap' }}>
          {isCompleted ? <CheckCircle2 size={16} color="var(--success)" /> : isOverdue ? <AlertCircle size={16} color="var(--danger)" /> : <Clock size={16} color="var(--primary-light)" />}
          <span style={{ fontWeight: 700, fontSize: '0.95rem' }}>{task.title}</span>
          {task.priority && (
            <span className={`badge badge-priority-${task.priority}`} id={`task-priority-${task.id}`}>
              {PRIORITY_LABEL[task.priority] || task.priority} priority
            </span>
          )}
          {isOverdue && <span className="badge badge-non-pot">Overdue</span>}
          {isCompleted && <span className="badge badge-converted">Done</span>}
          {isCancelled && <span className="badge badge-unassigned">Cancelled</span>}
        </div>
        <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          {formattedEndTime ? (
            <span>⏰ End: {formattedEndTime}</span>
          ) : task.due ? (
            <span style={{display:'flex', gap:4, alignItems:'center'}}><Calendar size={14}/> Due: {task.due}</span>
          ) : null}
          {task.lead_id && task.lead_name && (
            <Link to={`/leads/${task.lead_id}`} style={{ fontWeight: 600, color: 'var(--primary-light)' }} id={`task-lead-${task.id}`}>
              Client: {task.lead_name}
            </Link>
          )}
          {task.user_name  && <span style={{display:'flex', gap:4, alignItems:'center'}}><User size={14}/> {task.user_name}</span>}
          {task.assigned_by_name && <span style={{display:'flex', gap:4, alignItems:'center'}}><User size={14}/> Assigned by: {task.assigned_by_name}</span>}
        </div>
        {task.notes && <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 6, fontStyle: 'italic' }}>{task.notes}</div>}
        {isCancelled && task.cancel_reason && (
          <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 6 }}>
            Cancelled{task.cancelled_at ? ` on ${new Date(task.cancelled_at).toLocaleDateString()}` : ''}: {task.cancel_reason}
          </div>
        )}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'flex-end' }}>
        {isPending && isSelf && (
          <>
            <button className="btn btn-primary btn-sm" onClick={() => onComplete(task.id)} id={`task-complete-${task.id}`}>
              <CheckCircle2 size={13} /> Done
            </button>
            <button className="btn btn-ghost btn-sm" onClick={() => onExtend(task)} id={`task-extend-${task.id}`}>
              Extend
            </button>
          </>
        )}
        {isPending && canEdit && (
          <button className="btn btn-ghost btn-sm" onClick={() => onEdit(task)} id={`task-edit-${task.id}`}>
            Edit
          </button>
        )}
        {isPending && canEdit && canCancel && (
          <button className="btn btn-ghost btn-sm" onClick={() => onCancel(task)} id={`task-cancel-${task.id}`}>
            Cancel
          </button>
        )}
        {isCancelled && canEdit && canCancel && (
          <button className="btn btn-ghost btn-sm" onClick={() => onReopen(task)} id={`task-reopen-${task.id}`}>
            Reopen
          </button>
        )}
        {isPending && !isSelf && isManagerOrAdmin && (
          <button className="btn btn-primary btn-sm" onClick={() => onComplete(task.id)} id={`task-complete-mgr-${task.id}`}>
            <CheckCircle2 size={13} /> Done
          </button>
        )}
      </div>
    </div>
  );
}


function ExtRequestCard({ req, onApprove, onReject }) {
  const reqTimeStr = req.requested_end_time
    ? new Date(req.requested_end_time).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })
    : req.requested_due_date;
  const isPending = req.status === 'pending';

  return (
    <div className="glass-card" style={{ padding: 16, display: 'grid', gridTemplateColumns: '1fr auto', gap: 12, alignItems: 'center' }}>
      <div>
        <div style={{ fontWeight: 700, marginBottom: 4 }}>{req.task_title || `Task #${req.task_id}`}</div>
        <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
          Requested by: <b>{req.requested_by_name || 'Unknown'}</b> · New due: <b>{reqTimeStr}</b>
        </div>
        {req.reason && <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 4, fontStyle: 'italic' }}>{req.reason}</div>}
      </div>
      <div>
        {isPending ? (
          <div style={{ display: 'flex', gap: 8 }}>
            <button className="btn btn-primary btn-sm" onClick={() => onApprove(req.id)} id={`ext-approve-${req.id}`}>Approve</button>
            <button className="btn btn-danger btn-sm"  onClick={() => onReject(req.id)}  id={`ext-reject-${req.id}`}>Reject</button>
          </div>
        ) : (
          <span className={`badge ${req.status === 'approved' ? 'badge-converted' : 'badge-non-pot'}`}>
            {req.status.toUpperCase()}
          </span>
        )}
      </div>
    </div>
  );
}

export default function TasksPage() {
  const { user, isManagerOrAdmin, isSalesRep } = useAuth();
  const [tasks, setTasks]         = useState([]);
  const [extReqs, setExtReqs]     = useState([]);
  const [loading, setLoading]     = useState(true);
  const [tab, setTab]             = useState('pending');
  const [page, setPage]           = useState(1);
  const [showCreate, setShowCreate] = useState(false);
  const [extTask, setExtTask]     = useState(null);
  const [editTask, setEditTask]   = useState(null);
  const [cancelTask, setCancelTask] = useState(null);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    try {
      const [t, e] = await Promise.all([
        getTasks({ limit: 500 }),
        isManagerOrAdmin ? getDueDateRequests({ status: 'pending' }) : Promise.resolve([]),
      ]);
      setTasks(t);
      setExtReqs(e);
    } catch { toast.error('Failed to load tasks'); }
    finally { setLoading(false); }
  }, [isManagerOrAdmin]);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  const handleComplete = async (id) => {
    try {
      await updateTask(id, { status: 'completed' });
      toast.success('Task completed!');
      fetchAll();
    } catch { toast.error('Failed to update task'); }
  };

  // Puts a cancelled task back in Pending (the server clears the cancel date and reason).
  const handleReopen = async (task) => {
    if (!window.confirm(`Reopen "${task.title}"? It will move back to Pending.`)) return;
    try {
      await updateTask(task.id, { status: 'needsAction' });
      toast.success('Task reopened');
      fetchAll();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to reopen task');
    }
  };

  const handleExtRequest = (task) => setExtTask(task);

  const handleApproveExt = async (id) => {
    try {
      await updateDueDateRequest(id, { status: 'approved' });
      toast.success('Extension approved!');
      setExtReqs((prev) => prev.filter((r) => r.id !== id));
      fetchAll();
    } catch { toast.error('Failed'); }
  };

  const handleRejectExt = async (id) => {
    try {
      await updateDueDateRequest(id, { status: 'rejected' });
      toast.success('Extension rejected.');
      setExtReqs((prev) => prev.filter((r) => r.id !== id));
      fetchAll();
    } catch { toast.error('Failed'); }
  };

  const pending   = tasks.filter((t) => t.status === 'needsAction');
  // Pending keeps the server's order (nearest due date first, then priority); completed shows the latest first.
  const completed = tasks.filter((t) => t.status === 'completed')
    .sort((a, b) => new Date(b.completed_at || 0) - new Date(a.completed_at || 0));

  const cancelled = tasks.filter((t) => t.status === 'cancelled')
    .sort((a, b) => new Date(b.cancelled_at || 0) - new Date(a.cancelled_at || 0));

  const TABS = [
    { key: 'pending',   label: 'Pending',   data: pending },
    { key: 'completed', label: 'Completed',  data: completed },
    { key: 'cancelled', label: 'Cancelled',  data: cancelled },
    ...(isManagerOrAdmin ? [{ key: 'extensions', label: 'Extension Requests', data: extReqs }] : []),
  ];

  const activeTab  = TABS.find((t) => t.key === tab) || TABS[0];
  const tabData    = activeTab.data;
  const paginated  = tabData.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  return (
    <>
      <Navbar title="Tasks" />
      <div className="page-container">
        {/* Header */}
        <div className="page-header">
          <div>
            <h1 style={{ marginBottom: 4 }}>Tasks</h1>
            <p style={{ color: 'var(--text-muted)' }}>{pending.length} pending · {completed.length} completed</p>
          </div>
          <div className="page-header-actions">
            <button className="btn btn-primary" onClick={() => setShowCreate(true)} id="create-task-btn">
              <Plus size={16} /> New Task
            </button>
          </div>
        </div>

        {/* Tabs */}
        <div className="tabs">
          {TABS.map((t) => (
            <button key={t.key} className={`tab ${tab === t.key ? 'active' : ''}`}
              onClick={() => { setTab(t.key); setPage(1); }} id={`task-tab-${t.key}`}>
              {t.label} <span style={{ opacity: 0.6, fontSize: '0.75em', marginLeft: 4 }}>({t.data.length})</span>
            </button>
          ))}
        </div>

        {loading ? (
          <div className="loading-center"><div className="spinner" /> Loading…</div>
        ) : tab === 'extensions' ? (
          extReqs.length === 0 ? (
            <div className="empty-state">
              <div className="empty-state-icon"><CheckSquare size={48} /></div>
              <div className="empty-state-title">No pending extension requests</div>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {extReqs.map((r) => <ExtRequestCard key={r.id} req={r} onApprove={handleApproveExt} onReject={handleRejectExt} />)}
            </div>
          )
        ) : paginated.length === 0 ? (
          <div className="empty-state">
            <div className="empty-state-icon"><CheckSquare size={48} /></div>
            <div className="empty-state-title">No {tab} tasks</div>
          </div>
        ) : (
          <>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {paginated.map((t) => (
                <TaskCard
                  key={t.id}
                  task={t}
                  isManagerOrAdmin={isManagerOrAdmin}
                  isSelf={String(t.user_id) === String(user?.id)}
                  currentUserId={user?.id}
                  onComplete={handleComplete}
                  onExtend={handleExtRequest}
                  onEdit={setEditTask}
                  onCancel={setCancelTask}
                  onReopen={handleReopen}
                />
              ))}
            </div>
            <Pagination total={tabData.length} page={page} pageSize={PAGE_SIZE} onPage={setPage} />
          </>
        )}
      </div>

      {showCreate && <CreateTaskModal onClose={() => setShowCreate(false)} onCreated={() => { setShowCreate(false); fetchAll(); }} />}
      {editTask && <EditTaskModal task={editTask} onClose={() => setEditTask(null)} onSaved={() => { setEditTask(null); fetchAll(); }} />}
      {cancelTask && <CancelTaskModal task={cancelTask} onClose={() => setCancelTask(null)} onCancelled={() => { setCancelTask(null); fetchAll(); }} />}
      {extTask && <RequestDueDateModal task={extTask} onClose={() => setExtTask(null)} onRequested={() => { setExtTask(null); fetchAll(); }} />}
    </>
  );
}
