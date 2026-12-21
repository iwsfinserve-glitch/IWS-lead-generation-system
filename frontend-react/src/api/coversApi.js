import api from './axiosInstance';

// Leave cover: hand an away RM's clients to a colleague until a return date.
export const getCoverOptions = () => api.get('/covers/options').then((r) => r.data);
export const getCovers = (activeOnly = false) =>
  api.get('/covers', { params: activeOnly ? { active_only: true } : {} }).then((r) => r.data);
export const getCoverPreview = (awayUserId, returnDate) =>
  api.get('/covers/preview', { params: { away_user_id: awayUserId, return_date: returnDate } }).then((r) => r.data);
export const startCover = (body) => api.post('/covers', body).then((r) => r.data);
export const endCover = (id) => api.post(`/covers/${id}/end`).then((r) => r.data);
