import { writable, get } from "svelte/store";
import { get as apiGet } from "./api.js";

export const proxyAuth = writable(null);

export async function loadAdminMode() {
  try {
    const result = await apiGet("/auth-mode");
    const enabled = result.mode === "proxy";
    if (enabled) setAdminToken("");
    proxyAuth.set(enabled);
  } catch (error) {
    // Compatible with old backend and browser fixtures, but not a connection error.
    if (error.status === 404) proxyAuth.set(false);
  }
}

const TOKEN_KEY = "hlh.adminToken";

export function getAdminToken() {
  try {
    return sessionStorage.getItem(TOKEN_KEY) || "";
  } catch (e) {
    return "";
  }
}

export function setAdminToken(token) {
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch (e) {
    // Storage may be unavailable; writes will fail with 401.
  }
}

export function adminHeaders() {
  if (get(proxyAuth) === true) return {};
  const token = getAdminToken();
  return token ? { "X-Admin-Token": token } : {};
}
