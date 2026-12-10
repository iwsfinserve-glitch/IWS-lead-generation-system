import api from './axiosInstance';

// Team dashboard (managers, Back Office, admin). `start` is YYYY-MM-DD, the first of 7 days.
export const getTeamOverview = (start) =>
  api.get('/team/overview', { params: start ? { start } : {} }).then((r) => r.data);

export const getMemberWeek = (memberId, start) =>
  api.get(`/team/members/${memberId}/week`, { params: start ? { start } : {} }).then((r) => r.data);

export const getMemberClients = (memberId, params = {}) =>
  api.get(`/team/members/${memberId}/clients`, { params }).then((r) => r.data);
