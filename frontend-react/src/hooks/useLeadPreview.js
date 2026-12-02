import { useEffect, useState } from 'react';
import { getLeadsPage } from '../api/leadsApi';

/**
 * The first `limit` of a user's own leads (newest first) plus how many match, filtered in the database.
 * Replaces loading up to 500 leads into the dashboard and filtering them in the browser.
 * `rep` is the dashboard's "rep" filter: the list only holds the user's own leads, so any other
 * value (another rep, "unassigned") matches nothing, as before.
 */
export default function useLeadPreview(userId, { search = '', status = '', source = '', rep = '' } = {}, limit = 10) {
  const [state, setState] = useState({ items: [], total: 0, loading: true });

  useEffect(() => {
    if (!userId) return undefined;
    if (rep && rep !== String(userId)) {
      setState({ items: [], total: 0, loading: false });
      return undefined;
    }
    let cancelled = false;
    setState((s) => ({ ...s, loading: true }));
    // Short pause so typing in the search box sends one request, not one per key.
    const timer = setTimeout(() => {
      const params = { assigned_rep_id: userId, sort: 'created', limit };
      if (search.trim()) params.search = search.trim();
      if (status) params.status = status;
      if (source) params.source_id = source;
      getLeadsPage(params)
        .then((page) => { if (!cancelled) setState({ items: page.items, total: page.total, loading: false }); })
        .catch(() => { if (!cancelled) setState({ items: [], total: 0, loading: false }); });
    }, search ? 300 : 0);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [userId, search, status, source, rep, limit]);

  return state;
}
