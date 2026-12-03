import { useEffect, useRef, useState } from 'react';
import { Search, X } from 'lucide-react';
import { getLeads } from '../../api/leadsApi';

/**
 * Type-to-search lead picker. Replaces the plain <select> that loaded at most 500 leads and could not be
 * typed into. Asks the server for up to 20 matches as you type (every word must match, in any order).
 *
 * Props: value (lead id or ''), onChange(id, lead), assignedRepId (optional filter), id, placeholder,
 *        initialLead ({ id, name } of an already-linked lead, shown as chosen).
 */
export default function LeadSearchSelect({ value, onChange, assignedRepId, initialLead = null, id = 'lead-search', placeholder = 'Type a name, phone or email…' }) {
  const [query, setQuery]       = useState('');
  const [results, setResults]   = useState([]);
  const [open, setOpen]         = useState(false);
  const [active, setActive]     = useState(-1);
  const [loading, setLoading]   = useState(false);
  const [selected, setSelected] = useState(initialLead && initialLead.id ? initialLead : null);
  const boxRef = useRef(null);
  const listId = `${id}-results`;

  // Clear the selection if the parent clears the value (e.g. the assignee changed).
  useEffect(() => { if (!value) setSelected(null); }, [value]);

  // Fetch matches, debounced.
  useEffect(() => {
    if (!open) return undefined;
    let cancelled = false;
    setLoading(true);
    const t = setTimeout(() => {
      const params = { limit: 20 };
      if (query.trim()) params.search = query.trim();
      if (assignedRepId) params.assigned_rep_id = assignedRepId;
      getLeads(params)
        .then((rows) => { if (!cancelled) { setResults(rows); setActive(rows.length ? 0 : -1); } })
        .catch(() => { if (!cancelled) setResults([]); })
        .finally(() => { if (!cancelled) setLoading(false); });
    }, 250);
    return () => { cancelled = true; clearTimeout(t); };
  }, [query, open, assignedRepId]);

  // Close when clicking outside.
  useEffect(() => {
    const onDoc = (e) => { if (boxRef.current && !boxRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, []);

  const choose = (lead) => {
    setSelected(lead);
    setOpen(false);
    setQuery('');
    onChange(lead.id, lead);
  };

  const onKeyDown = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setActive((i) => Math.min(i + 1, results.length - 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((i) => Math.max(i - 1, 0)); }
    else if (e.key === 'Enter') { if (open && active >= 0 && results[active]) { e.preventDefault(); choose(results[active]); } }
    else if (e.key === 'Escape') { setOpen(false); }
  };

  const detail = (l) => [l.profession, l.phone_number ? `…${String(l.phone_number).replace(/\D/g, '').slice(-4)}` : null]
    .filter(Boolean).join(' · ');

  if (selected && value) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }} id={`${id}-chosen`}>
        <div className="form-input" style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <span><strong>{selected.name}</strong>{detail(selected) && <span style={{ color: 'var(--text-muted)' }}> · {detail(selected)}</span>}</span>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setSelected(null); onChange('', null); }} aria-label="Choose a different lead" id={`${id}-clear`}>
          <X size={14} /> Change
        </button>
      </div>
    );
  }

  return (
    <div ref={boxRef} style={{ position: 'relative' }}>
      <div style={{ position: 'relative' }}>
        <Search size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} aria-hidden="true" />
        <input
          id={id}
          className="form-input"
          style={{ paddingLeft: 30 }}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && active >= 0 ? `${id}-opt-${active}` : undefined}
          autoComplete="off"
          placeholder={placeholder}
          value={query}
          onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDown}
        />
      </div>
      {open && (
        <ul id={listId} role="listbox" style={{
          position: 'absolute', zIndex: 50, left: 0, right: 0, top: 'calc(100% + 4px)', maxHeight: 260, overflowY: 'auto',
          margin: 0, padding: 4, listStyle: 'none', background: 'var(--bg-card, #1e293b)', border: '1px solid var(--border, #334155)',
          borderRadius: 8, boxShadow: '0 8px 24px rgba(0,0,0,0.25)',
        }}>
          {loading && <li style={{ padding: '8px 10px', color: 'var(--text-muted)' }}>Searching…</li>}
          {!loading && results.length === 0 && <li style={{ padding: '8px 10px', color: 'var(--text-muted)' }}>No matching leads</li>}
          {!loading && results.map((l, i) => (
            <li
              key={l.id}
              id={`${id}-opt-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => { e.preventDefault(); choose(l); }}
              onMouseEnter={() => setActive(i)}
              style={{ padding: '8px 10px', borderRadius: 6, cursor: 'pointer', background: i === active ? 'rgba(99,102,241,0.15)' : 'transparent' }}
            >
              <div style={{ fontWeight: 600 }}>{l.name}</div>
              {detail(l) && <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{detail(l)}</div>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
