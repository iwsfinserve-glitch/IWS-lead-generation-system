import api from './axiosInstance';

// Lasting client notes (IWS meeting, 10 Dec 2026): the RM edits, the manager reads.
export const getClientNotes = (leadId) => api.get(`/leads/${leadId}/client-notes`).then((r) => r.data);
export const saveClientNotes = (leadId, body) => api.put(`/leads/${leadId}/client-notes`, body).then((r) => r.data);
