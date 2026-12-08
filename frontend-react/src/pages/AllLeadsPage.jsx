import { useState, useEffect, useCallback } from 'react';
import { CheckSquare, Download, Plus, Search, Target, X } from 'lucide-react';
import Navbar from '../components/layout/Navbar';
import LeadCard from '../components/cards/LeadCard';
import Pagination from '../components/common/Pagination';
import CreateLeadModal from '../components/modals/CreateLeadModal';
import BulkImportModal from '../components/modals/BulkImportModal';
import BulkAssignModal from '../components/modals/BulkAssignModal';
import { getLeads, getLeadsPage, claimLead, getLeadsSummary, bulkDeleteLeads, getSources } from '../api/leadsApi';
import { getLeadTransferRequests, updateLeadTransfer, getUsers } from '../api/usersApi';
import { useAuth } from '../context/AuthContext';
import { useSearchParams } from 'react-router-dom';
import toast from 'react-hot-toast';

const TABS_MANAGER = ['All', 'My Clients', 'Unassigned', 'Active', 'Non-Potential', 'Converted', 'Investors', 'Transfers'];
const TABS_REP     = ['All', 'My Clients', 'Unassigned', 'Active', 'Non-Potential', 'Converted'];
const TABS_ADMIN   = ['All', 'Unassigned', 'Active', 'Non-Potential', 'Converted', 'Investors', 'Transfers'];

const STATUS_OPTIONS = [
  { value: '', label: 'All Statuses' },
  { value: 'unassigned',            label: 'Unassigned' },
  { value: 'in_progress',           label: 'In Progress' },
  { value: 'potential',             label: 'Potential' },
  { value: 'non_potential',         label: 'Non-Potential' },
  { value: 'converted_to_investor', label: 'Converted' },
  { value: 'existing_investor',     label: 'Existing Investor' },
];

export default function AllLeadsPage() {
  const { isManagerOrAdmin, isAdmin, isManager, isBackOffice, isSalesRep, user } = useAuth();
  // Only executives and managers may claim a lead for themselves (PATCH /leads/{id}/claim); admin and
  // Back Office assign leads instead, so they get no Claim button.
  const canClaim = isSalesRep || isManager;
  // Back Office works across every team, like admin (IWS decision C2).
  const TABS = (isAdmin || isBackOffice) ? TABS_ADMIN : isManager ? TABS_MANAGER : TABS_REP;

  const [searchParams, setSearchParams] = useSearchParams();
  const tab          = searchParams.get('tab') || 'All';
  const search       = searchParams.get('search') || '';
  const filterStatus = searchParams.get('status') || '';
  const filterSource = searchParams.get('source') || '';
  const filterRep    = searchParams.get('rep') || '';
  const pageParam    = parseInt(searchParams.get('page') || '1', 10);
  const page         = isNaN(pageParam) ? 1 : pageParam;

  const updateParams = (newParams) => {
    // Need to use searchParams.entries() but React Router updates are batched/async, 
    // so consecutive updateParams calls in the same render cycle can overwrite each other.
    // Instead of using searchParams.entries(), we can pass a function to setSearchParams!
    setSearchParams(prev => {
      const current = Object.fromEntries(prev.entries());
      Object.keys(newParams).forEach(k => {
        if (newParams[k] === '' || newParams[k] === null || newParams[k] === undefined) {
          delete current[k];
        } else {
          current[k] = newParams[k];
        }
      });
      return current;
    }, { replace: true });
  };
  const setTab = (val) => updateParams({ tab: val, page: 1 });
  const setSearch = (val) => updateParams({ search: val, page: 1 });
  const setFilterStatus = (val) => updateParams({ status: val, page: 1 });
  const setFilterSource = (val) => updateParams({ source: val, page: 1 });
  const setFilterRep = (val) => updateParams({ rep: val, page: 1 });
  const setPage = (val) => updateParams({ page: val });

  const [pageSize, setPageSize]   = useState(15);
  const [pageLeads, setPageLeads] = useState([]);   // only the leads on the current page
  const [total, setTotal]         = useState(0);    // how many leads match the tab + filters
  const [summary, setSummary]     = useState({});
  const [mySummary, setMySummary] = useState({});
  const [transfers, setTransfers] = useState([]);
  const [sources, setSources]     = useState([]);
  const [reps, setReps]           = useState([]);
  const [loading, setLoading]     = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [showBulkImport, setShowBulkImport] = useState(false);
  const [showBulkAssign, setShowBulkAssign] = useState(false);
  // Selected leads, kept across pages (id -> lead) so Bulk Assign knows each lead's current rep.
  const [selected, setSelected] = useState(new Map());
  
  // Local state for search to avoid lag on every keystroke
  const [localSearch, setLocalSearch] = useState(search);
  useEffect(() => { setLocalSearch(search); }, [search]);
  useEffect(() => {
    const handler = setTimeout(() => {
      if (localSearch !== search) {
        setSearch(localSearch);
      }
    }, 400);
    return () => clearTimeout(handler);
  }, [localSearch, search]);

  // Server query for the current tab + filters. Returns null when the combination can never match
  // (e.g. the "Active" tab with the status filter set to "Converted"), so no request is needed.
  const TAB_STATUSES = {
    'Unassigned': ['unassigned'], 'Active': ['in_progress', 'potential'], 'Non-Potential': ['non_potential'],
    'Converted': ['converted_to_investor'], 'Investors': ['existing_investor'],
  };
  const buildQuery = () => {
    const q = { sort: 'name' };
    let statuses = TAB_STATUSES[tab] || null;
    if (filterStatus) {
      if (statuses && !statuses.includes(filterStatus)) return null;
      statuses = [filterStatus];
    }
    if (statuses) q.statuses = statuses.join(',');
    if (filterSource) q.source_id = filterSource;
    if (tab === 'My Clients') {
      if (filterRep && filterRep !== String(user?.id)) return null;
      q.assigned_rep_id = user?.id;
    } else if (filterRep === 'unassigned') {
      q.unassigned_only = true;
    } else if (filterRep) {
      q.assigned_rep_id = filterRep;
    }
    if (search.trim()) q.search = search.trim();
    return q;
  };
  const queryKey = JSON.stringify(buildQuery());

  // Counts, sources, staff and pending transfers: loaded once and after changes.
  const fetchData = useCallback(async () => {
    try {
      const [s, mine, src, usersRes] = await Promise.all([
        getLeadsSummary().catch(() => ({})),
        user?.id ? getLeadsSummary({ assigned_rep_id: user.id }).catch(() => ({})) : Promise.resolve({}),
        getSources().catch(() => []),
        getUsers().catch(() => []),
      ]);
      setSummary(s);
      setMySummary(mine);
      setSources(src);
      setReps(usersRes.filter(u => u.role === 'manager' || u.role === 'sales_rep'));
      if (isManagerOrAdmin) {
        const t = await getLeadTransferRequests({ status: 'pending' });
        setTransfers(t);
      }
    } catch {
      toast.error('Failed to load lead counts');
    }
  }, [isManagerOrAdmin, user?.id]);

  useEffect(() => { fetchData(); }, [fetchData]);

  // The current page of leads: only `pageSize` leads come from the server, never the whole database.
  const [reloadTick, setReloadTick] = useState(0);
  const reloadPage = () => setReloadTick((n) => n + 1);
  useEffect(() => {
    if (tab === 'Transfers') { setLoading(false); return undefined; }
    const q = JSON.parse(queryKey);
    if (q === null) { setPageLeads([]); setTotal(0); setLoading(false); return undefined; }
    let cancelled = false;
    setLoading(true);
    getLeadsPage({ ...q, skip: (page - 1) * pageSize, limit: pageSize })
      .then((res) => { if (!cancelled) { setPageLeads(res.items); setTotal(res.total); } })
      .catch(() => { if (!cancelled) toast.error('Failed to load leads'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [queryKey, page, pageSize, tab, reloadTick]);

  const refreshAll = () => { fetchData(); reloadPage(); };

  const handleClaim = async (leadId) => {
    try {
      await claimLead(leadId);
      toast.success('Lead claimed!');
      refreshAll();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not claim lead');
    }
  };

  const handleTransfer = async (id, status) => {
    try {
      await updateLeadTransfer(id, { status });
      toast.success(status === 'approved' ? 'Transfer approved!' : 'Transfer rejected.');
      setTransfers((prev) => prev.filter((t) => t.id !== id));
      refreshAll();
    } catch {
      toast.error('Action failed');
    }
  };

  const handleBulkDelete = async () => {
    if (!window.confirm(`Are you sure you want to permanently delete ${selected.size} leads? This action cannot be undone.`)) {
      return;
    }
    try {
      const res = await bulkDeleteLeads({ lead_ids: Array.from(selected.keys()) });
      toast.success(`Deleted ${res.deleted_count} leads.`);
      setSelected(new Map());
      refreshAll();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to delete leads');
    }
  };

  const resetFilters = () => {
    updateParams({ search: '', status: '', source: '', rep: '', page: 1 });
  };

  const hasActiveFilters = search.trim() || filterStatus || filterSource || filterRep;

  const tabCount = (t) => {
    switch (t) {
      case 'All':           return summary.total || 0;
      case 'My Clients':    return mySummary.total || 0;
      case 'Unassigned':    return summary.unassigned || 0;
      case 'Active':        return (summary.in_progress || 0) + (summary.potential || 0);
      case 'Non-Potential': return summary.non_potential || 0;
      case 'Converted':     return summary.converted_to_investor || 0;
      case 'Investors':     return summary.existing_investor || 0;
      case 'Transfers':     return transfers.filter((t) => t.status === 'pending').length;
      default: return 0;
    }
  };

  const STATUS_LABELS = {
    unassigned: 'Unassigned',
    in_progress: 'In Progress',
    potential: 'Potential',
    non_potential: 'Non-Potential',
    converted_to_investor: 'Converted to Investor',
    existing_investor: 'Existing Investor',
  };

  const exportLeadsToCSV = (leadsToExport, filename) => {
    if (leadsToExport.length === 0) {
      toast.error('No leads to export.');
      return;
    }

    const rows = leadsToExport.map((l) => ({
      'Name':              l.name || '',
      'Email':             l.email || '',
      'Phone':             l.phone_number || '',
      'Profession':        l.profession || '',
      'Address':           l.address || '',
      'Date of Birth':     l.date_of_birth || '',
      'Age':               l.age != null ? l.age : '',
      'Source':            l.source_name || '',
      'Status':            STATUS_LABELS[l.status] || l.status || '',
      'Last Contact Date': l.last_contact_date || '',
      'Assigned Rep':      l.assigned_rep_name || '',
    }));

    const headers = Object.keys(rows[0]);
    const csvContent = [
      headers.join(','),
      ...rows.map(row =>
        headers.map(h => `"${String(row[h]).replace(/"/g, '""')}"`).join(',')
      )
    ].join('\n');

    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${filename}-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    toast.success(`Exported ${leadsToExport.length} leads to CSV!`);
  };

  // Exports fetch their list only when the button is clicked (the page itself never holds all leads).
  const byName = (a, b) => (a.name || '').localeCompare(b.name || '');
  const handleExportMyClients = async () => {
    try {
      const rows = await getLeads({ assigned_rep_id: user?.id, limit: 20000 });
      exportLeadsToCSV(rows.sort(byName), 'my-clients');
    } catch { toast.error('Export failed'); }
  };

  const handleExportUnassigned = async () => {
    try {
      const rows = await getLeads({ status: 'unassigned', limit: 20000 });
      exportLeadsToCSV(rows.sort(byName), 'unassigned-leads');
    } catch { toast.error('Export failed'); }
  };

  return (
    <>
      <Navbar title="Lead Database" />
      <div className="page-container">
        {/* Header */}
        <div className="page-header">
          <div>
            <h1 style={{ marginBottom: 4 }}>Lead Database</h1>
            <p style={{ color: 'var(--text-muted)' }}>Manage and track all your leads in one place.</p>
          </div>
          <div className="page-header-actions">
            {tab === 'My Clients' && (
              <button className="btn btn-ghost" onClick={handleExportMyClients} id="export-my-clients-btn">
                <Download size={16} /> Export CSV
              </button>
            )}
            {tab === 'Unassigned' && (
              <button className="btn btn-ghost" onClick={handleExportUnassigned} id="export-unassigned-btn">
                <Download size={16} /> Export CSV
              </button>
            )}
            {isManagerOrAdmin && (
              <button className="btn btn-ghost" onClick={() => setShowBulkImport(true)}>
                Bulk Import
              </button>
            )}
            <button className="btn btn-primary" onClick={() => setShowCreate(true)} id="all-leads-create-btn">
              <Plus size={16} /> New Lead
            </button>
          </div>
        </div>

        {/* Filter Toolbar */}
        <div className="filter-toolbar">
          {/* Text Search */}
          <div className="search-wrap">
            <Search size={15} className="search-icon" />
            <input
              className="search-input"
              placeholder="Search by name, profession, source…"
              value={localSearch}
              onChange={(e) => setLocalSearch(e.target.value)}
              id="all-leads-search"
            />
          </div>

          {/* Status Filter */}
          <select
            className="form-select filter-select"
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            id="all-leads-filter-status"
          >
            {STATUS_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>

          {/* Source Filter */}
          <select
            className="form-select filter-select"
            value={filterSource}
            onChange={(e) => setFilterSource(e.target.value)}
            id="all-leads-filter-source"
          >
            <option value="">All Sources</option>
            {sources.map((s) => (
              <option key={s.id} value={String(s.id)}>{s.name}</option>
            ))}
          </select>

          {/* Assigned Rep Filter */}
          {isManagerOrAdmin && (
            <select
              className="form-select filter-select"
              value={filterRep}
              onChange={(e) => setFilterRep(e.target.value)}
              id="all-leads-filter-rep"
            >
              <option value="">All Reps</option>
              <option value="unassigned">Unassigned</option>
              {reps.map((r) => (
                <option key={r.id} value={String(r.id)}>{r.name}</option>
              ))}
            </select>
          )}

          {/* Clear Filters */}
          {hasActiveFilters && (
            <button
              className="btn btn-ghost btn-sm"
              onClick={resetFilters}
              id="all-leads-clear-filters"
              style={{ whiteSpace: 'nowrap' }}
            >
              <X size={14} /> Clear
            </button>
          )}
        </div>

        {/* Tabs */}
        <div className="tabs">
          {TABS.map((t) => (
            <button 
              key={t} 
              className={`tab ${tab === t ? 'active' : ''}`} 
              onClick={() => setTab(t)}
              id={`all-leads-tab-${t.toLowerCase().replace(' ', '-')}`}
            >
              {t} <span style={{ opacity: 0.6, fontSize: '0.75em', marginLeft: 4 }}>({tabCount(t)})</span>
            </button>
          ))}
        </div>

        {/* Transfer requests tab */}
        {tab === 'Transfers' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {transfers.filter((r) => r.status === 'pending').length === 0 ? (
              <div className="empty-state">
                <div className="empty-state-icon"><CheckSquare size={48} /></div>
                <div className="empty-state-title">No pending transfer requests</div>
              </div>
            ) : transfers.filter((r) => r.status === 'pending').map((r) => (
              <div key={r.id} className="glass-card transfer-card">
                <div>
                  <div style={{ fontWeight: 700 }}>{r.lead_name}</div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: 4 }}>
                    <b>{r.from_user_name}</b> → <b>{r.to_user_name}</b>
                  </div>
                  {r.reason && <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: 2 }}>{r.reason}</div>}
                </div>
                <div className="transfer-actions">
                  <button className="btn btn-primary btn-sm" onClick={() => handleTransfer(r.id, 'approved')} id={`approve-transfer-${r.id}`}>Approve</button>
                  <button className="btn btn-danger btn-sm"  onClick={() => handleTransfer(r.id, 'rejected')} id={`reject-transfer-${r.id}`}>Reject</button>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <>
            {loading ? (
              <div className="loading-center"><div className="spinner" /> Loading leads…</div>
            ) : pageLeads.length === 0 ? (
              <div className="empty-state">
                <div className="empty-state-icon"><Target size={48} /></div>
                <div className="empty-state-title">No leads found</div>
                <p>Try adjusting your search or filters.</p>
              </div>
            ) : (
              <>
                <div className="results-bar">
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: 12 }}>
                    <span>Showing {pageLeads.length} of {total} leads
                    {hasActiveFilters && <span style={{ marginLeft: 6, color: 'var(--primary)', fontWeight: 600 }}>· Filtered</span>}</span>
                    <select 
                      className="form-select" 
                      style={{ padding: '4px 24px 4px 8px', fontSize: '0.75rem', width: 'auto', minHeight: 0 }}
                      value={pageSize}
                      onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }}
                    >
                      <option value="15">15 per page</option>
                      <option value="30">30 per page</option>
                      <option value="50">50 per page</option>
                      <option value="100">100 per page</option>
                    </select>
                  </div>
                  {isManagerOrAdmin && (
                    <label className="select-all-label">
                      <input 
                        type="checkbox" 
                        className="form-input" 
                        style={{ width: 14, height: 14 }}
                        checked={pageLeads.length > 0 && pageLeads.every(l => selected.has(l.id))}
                        onChange={(e) => {
                          const next = new Map(selected);
                          if (e.target.checked) {
                            pageLeads.forEach(l => next.set(l.id, l));
                          } else {
                            pageLeads.forEach(l => next.delete(l.id));
                          }
                          setSelected(next);
                        }}
                      /> Select All on Page
                    </label>
                  )}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {pageLeads.map((l) => (
                    <LeadCard
                      key={l.id}
                      lead={l}
                      showClaimBtn={(tab === 'Unassigned' || tab === 'All') && canClaim}
                      onClaim={handleClaim}
                      selectable={isManagerOrAdmin}
                      isSelected={selected.has(l.id)}
                      onSelect={(id, checked) => {
                        const next = new Map(selected);
                        if (checked) next.set(id, l);
                        else next.delete(id);
                        setSelected(next);
                      }}
                    />
                  ))}
                </div>
                <Pagination total={total} page={page} pageSize={pageSize} onPage={setPage} />
              </>
            )}
          </>
        )}
      </div>

      {selected.size > 0 && isManagerOrAdmin && (
        <div className="bulk-action-bar">
          <span style={{ fontWeight: 600 }}>{selected.size} leads selected</span>
          <div className="bulk-action-buttons">
            <button className="btn btn-ghost btn-sm" onClick={() => setSelected(new Map())}>Clear</button>
            {user?.role === 'admin' && (
              <button className="btn btn-danger btn-sm" onClick={handleBulkDelete}>Delete</button>
            )}
            <button className="btn btn-primary btn-sm" onClick={() => setShowBulkAssign(true)}>Bulk Assign</button>
          </div>
        </div>
      )}

      {showCreate && <CreateLeadModal onClose={() => setShowCreate(false)} onCreated={() => { setShowCreate(false); refreshAll(); }} />}
      {showBulkImport && <BulkImportModal onClose={() => setShowBulkImport(false)} onImported={() => { setShowBulkImport(false); refreshAll(); }} />}
      {showBulkAssign && (
        <BulkAssignModal 
          onClose={() => setShowBulkAssign(false)} 
          selectedLeads={Array.from(selected.values())}
          onAssigned={() => { setShowBulkAssign(false); setSelected(new Map()); refreshAll(); }} 
        />
      )}
    </>
  );
}
