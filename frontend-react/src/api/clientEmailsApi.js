import api from './axiosInstance';

// Client email history from Gmail: the stored list, and "fetch from MY Gmail" (switched on by the admin).
export const getClientEmails = (leadId) => api.get(`/leads/${leadId}/client-emails`).then((r) => r.data);
export const fetchClientEmails = (leadId) => api.post(`/leads/${leadId}/client-emails/fetch`).then((r) => r.data);
