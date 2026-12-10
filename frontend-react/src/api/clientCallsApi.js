import api from './axiosInstance';

// "Client called, not met" (IWS meeting, 10 Dec 2026).
export const getClientCalls = (leadId) => api.get(`/leads/${leadId}/calls`).then((r) => r.data);
export const logClientCall = (leadId, body) => api.post(`/leads/${leadId}/calls`, body).then((r) => r.data);
export const closeClientCall = (callId, reason) => api.post(`/client-calls/${callId}/close`, { reason }).then((r) => r.data);
