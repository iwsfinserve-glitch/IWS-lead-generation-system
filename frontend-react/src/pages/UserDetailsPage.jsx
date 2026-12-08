import { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { ArrowLeft, Calendar, CheckSquare, Edit, Target, Trash2 } from 'lucide-react';
import Navbar from '../components/layout/Navbar';
import { getUser, deleteUser, getMe } from '../api/usersApi';
import { getLeadsPage, getLeadsSummary } from '../api/leadsApi';
import { getTasksPage, deleteTask } from '../api/tasksApi';
import { getAppointments, deleteAppointment } from '../api/appointmentsApi';
import { RoleBadge } from '../components/common/StatusBadge';
import LeadCard from '../components/cards/LeadCard';
import ManageUserModal from '../components/modals/ManageUserModal';
import { useAuth } from '../context/AuthContext';
import toast from 'react-hot-toast';

const LEADS_PAGE = 20;
const TASKS_PAGE = 20;
const TASK_STATUS_LABEL = { needsAction: 'Pending', completed: 'Completed', cancelled: 'Cancelled' };

export default function UserDetailsPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user: currentUser, isAdmin } = useAuth();
  const [user, setUser] = useState(null);
  const [leads, setLeads] = useState([]);
  const [leadsTotal, setLeadsTotal] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [leadSummary, setLeadSummary] = useState({});
  const [tasks, setTasks] = useState([]);   // loaded tasks of the chosen status
  const [taskCounts, setTaskCounts] = useState({ needsAction: 0, completed: 0, cancelled: 0 });
  const [taskStatus, setTaskStatus] = useState('needsAction');
  const [loadingTasks, setLoadingTasks] = useState(false);
  const [appts, setAppts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState('leads');
  const [showEdit, setShowEdit] = useState(false);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);

  const isOwnProfile = currentUser && String(currentUser.id) === String(id);

  const fetchAll = async () => {
    setLoading(true);
    try {
      // For own profile, use /auth/me — no admin privilege needed.
      // For other users, use /auth/users (admin-only).
      const userPromise = isOwnProfile ? getMe() : getUser(id);
      const [u, l, ls, t, a] = await Promise.all([
        userPromise,
        // One page of their leads (newest first); more load on request instead of 200 up front.
        getLeadsPage({ assigned_rep_id: id, sort: 'created', limit: LEADS_PAGE }),
        getLeadsSummary({ assigned_rep_id: id }).catch(() => ({})),
        // One status at a time, 20 per load (was up to 200 tasks of every status at once).
        getTasksPage({ user_id: id, status: 'needsAction', limit: TASKS_PAGE }),
        getAppointments({ user_id: id }),
      ]);
      setUser(u);
      setLeads(l.items);
      setLeadsTotal(l.total);
      setLeadSummary(ls);
      setTasks(t.items);
      setTaskCounts(t.counts);
      setTaskStatus('needsAction');
      setAppts(a);
    } catch { toast.error('Failed to load user data'); }
    finally { setLoading(false); }
  };

  useEffect(() => { fetchAll(); }, [id]);

  // Loads tasks of one status; `more` appends the next 20 instead of starting over.
  const loadTasks = async (status, more = false) => {
    setLoadingTasks(true);
    try {
      const page = await getTasksPage({ user_id: id, status, limit: TASKS_PAGE, skip: more ? tasks.length : 0 });
      setTasks((prev) => (more ? [...prev, ...page.items.filter((t) => !prev.some((p) => p.id === t.id))] : page.items));
      setTaskCounts(page.counts);
      setTaskStatus(status);
    } catch { toast.error('Failed to load tasks'); }
    finally { setLoadingTasks(false); }
  };

  const loadMoreLeads = async () => {
    setLoadingMore(true);
    try {
      const page = await getLeadsPage({ assigned_rep_id: id, sort: 'created', limit: LEADS_PAGE, skip: leads.length });
      setLeads((prev) => [...prev, ...page.items.filter((l) => !prev.some((p) => p.id === l.id))]);
      setLeadsTotal(page.total);
    } catch { toast.error('Failed to load more leads'); }
    finally { setLoadingMore(false); }
  };

  const handleDelete = async () => {
    try {
      await deleteUser(user.id);
      toast.success(`${user.name} deleted successfully`);
      navigate('/users');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to delete user');
    }
  };

  const handleDeleteTask = async (taskId, taskTitle) => {
    if (!window.confirm(`Are you sure you want to delete task "${taskTitle}"?`)) return;
    try {
      await deleteTask(taskId);
      toast.success('Task deleted successfully');
      setTasks((prev) => prev.filter((t) => t.id !== taskId));
      setTaskCounts((c) => ({ ...c, [taskStatus]: Math.max(0, (c[taskStatus] || 0) - 1) }));
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to delete task');
    }
  };

  const handleDeleteAppointment = async (apptId, apptTitle) => {
    if (!window.confirm(`Are you sure you want to delete appointment "${apptTitle}"?`)) return;
    try {
      await deleteAppointment(apptId);
      toast.success('Appointment deleted successfully');
      setAppts((prev) => prev.filter((a) => a.id !== apptId));
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to delete appointment');
    }
  };

  if (loading) return (
    <>
      <Navbar title="User Details" />
      <div className="loading-center" style={{ height: 'calc(100vh - 60px)' }}>
        <div className="spinner spinner-lg" />
      </div>
    </>
  );

  if (!user) return null;

  const initials = user.name.split(' ').map((n) => n[0]).join('').toUpperCase().slice(0, 2);
  const pendingTasks = taskCounts.needsAction || 0;
  const doneTasks = taskCounts.completed || 0;
  const totalTasks = pendingTasks + doneTasks + (taskCounts.cancelled || 0);

  const TABS = [
    { key: 'leads', label: `Leads (${leadSummary.total || leadsTotal})` },
    { key: 'tasks', label: `Tasks (${totalTasks})` },
    { key: 'appts', label: `Appointments (${appts.length})` },
  ];

  return (
    <>
      <Navbar title="User Details" />
      <div className="page-container">
        <button className="btn btn-ghost btn-sm" style={{ marginBottom: 16 }} onClick={() => navigate(-1)} id="user-details-back-btn">
          <ArrowLeft size={14} /> Back
        </button>

        {/* Profile header */}
        <div className="glass-card" style={{ padding: '24px 28px', marginBottom: 24, display: 'flex', alignItems: 'center', gap: 24, flexWrap: 'wrap' }}>
          <div style={{ width: 72, height: 72, borderRadius: '50%', background: 'linear-gradient(135deg, var(--primary), var(--accent))', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '1.5rem', fontWeight: 800, color: '#fff', flexShrink: 0 }}>
            {initials}
          </div>
          <div style={{ flex: 1 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 8, flexWrap: 'wrap' }}>
              <h2 style={{ margin: 0 }}>{user.name}</h2>
              <RoleBadge role={user.role} />
            </div>
            <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap' }}>
              <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>Email: {user.email || user.username}</div>
              {user.phone_number && <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>Phone: {user.phone_number}</div>}
              <br /><div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>{leadSummary.total || leadsTotal} leads · {pendingTasks} pending tasks · {doneTasks} tasks done</div>
            </div>
          </div>
          {isAdmin && (
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn btn-secondary btn-sm" onClick={() => setShowEdit(true)} id="edit-user-btn">
                <Edit size={14} /> Edit User
              </button>
              {user.id !== currentUser?.id && (
                showDeleteConfirm ? (
                  <>
                    <button className="btn btn-danger btn-sm" onClick={handleDelete} id="confirm-delete-user-btn">
                      Confirm Delete
                    </button>
                    <button className="btn btn-ghost btn-sm" onClick={() => setShowDeleteConfirm(false)} id="cancel-delete-user-btn">
                      Cancel
                    </button>
                  </>
                ) : (
                  <button className="btn btn-danger btn-sm" onClick={() => setShowDeleteConfirm(true)} id="delete-user-btn">
                    <Trash2 size={14} /> Delete User
                  </button>
                )
              )}
            </div>
          )}
        </div>

        {/* Tabs */}
        <div className="tabs">
          {TABS.map((t) => (
            <button key={t.key} className={`tab ${tab === t.key ? 'active' : ''}`} onClick={() => setTab(t.key)} id={`user-tab-${t.key}`}>
              {t.label}
            </button>
          ))}
        </div>

        {/* Leads tab */}
        {tab === 'leads' && (
          leads.length === 0 ? (
            <div className="empty-state"><div className="empty-state-icon"><Target size={48} /></div><div className="empty-state-title">No leads assigned</div></div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {leads.map((l) => <LeadCard key={l.id} lead={l} />)}
              {leads.length < leadsTotal && (
                <button className="btn btn-ghost btn-full" onClick={loadMoreLeads} disabled={loadingMore} id="user-leads-load-more">
                  {loadingMore ? 'Loading…' : `Show more (${leads.length} of ${leadsTotal})`}
                </button>
              )}
            </div>
          )
        )}

        {/* Tasks tab */}
        {tab === 'tasks' && (
          <div className="tabs" style={{ marginBottom: 12 }}>
            {Object.entries(TASK_STATUS_LABEL).map(([key, label]) => (
              <button key={key} className={`tab ${taskStatus === key ? 'active' : ''}`} onClick={() => loadTasks(key)}
                disabled={loadingTasks} id={`user-tasks-${key}`}>
                {label} <span style={{ opacity: 0.6, fontSize: '0.75em', marginLeft: 4 }}>({taskCounts[key] || 0})</span>
              </button>
            ))}
          </div>
        )}
        {tab === 'tasks' && (
          tasks.length === 0 ? (
            <div className="empty-state"><div className="empty-state-icon"><CheckSquare size={48} /></div><div className="empty-state-title">No {TASK_STATUS_LABEL[taskStatus].toLowerCase()} tasks</div></div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {tasks.map((t) => (
                <div key={t.id} className="glass-card" style={{ padding: '14px 16px', borderLeft: `3px solid ${t.status === 'completed' ? 'var(--success)' : 'var(--primary)'}`, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                  <div>
                    <div style={{ fontWeight: 700, marginBottom: 4 }}>{t.title}</div>
                    <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                      {TASK_STATUS_LABEL[t.status] || t.status} · Due: {t.end_time ? new Date(t.end_time).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }) : (t.due || 'N/A')} {t.lead_name ? `· ${t.lead_name}` : ''}
                    </div>
                  </div>
                  {isAdmin && (
                    <button
                      className="btn btn-danger btn-sm"
                      onClick={() => handleDeleteTask(t.id, t.title)}
                      id={`user-details-delete-task-${t.id}`}
                      title="Delete Task"
                    >
                      <Trash2 size={14} /> Delete
                    </button>
                  )}
                </div>
              ))}
              {tasks.length < (taskCounts[taskStatus] || 0) && (
                <button className="btn btn-ghost btn-full" onClick={() => loadTasks(taskStatus, true)} disabled={loadingTasks} id="user-tasks-load-more">
                  {loadingTasks ? 'Loading…' : `Show more (${tasks.length} of ${taskCounts[taskStatus]})`}
                </button>
              )}
            </div>
          )
        )}

        {/* Appointments tab */}
        {tab === 'appts' && (
          appts.length === 0 ? (
            <div className="empty-state"><div className="empty-state-icon"><Calendar size={48} /></div><div className="empty-state-title">No appointments</div></div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {appts.map((a) => (
                <div key={a.id} className="glass-card" style={{ padding: '14px 16px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                  <div>
                    <div style={{ fontWeight: 700, marginBottom: 4 }}>{a.title}</div>
                    <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                      {new Date(a.start_time).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })} · {a.lead_name || `Lead #${a.lead_id}`} · {a.mode?.replace('_', ' ')}
                    </div>
                  </div>
                  {isAdmin && (
                    <button
                      className="btn btn-danger btn-sm"
                      onClick={() => handleDeleteAppointment(a.id, a.title)}
                      id={`user-details-delete-appt-${a.id}`}
                      title="Delete Appointment"
                    >
                      <Trash2 size={14} /> Delete
                    </button>
                  )}
                </div>
              ))}
            </div>
          )
        )}
      </div>

      {showEdit && <ManageUserModal user={user} onClose={() => setShowEdit(false)} onSaved={() => { setShowEdit(false); fetchAll(); }} />}
    </>
  );
}
