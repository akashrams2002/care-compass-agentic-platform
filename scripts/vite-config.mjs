import { loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import { isIP } from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

const required = (env, name) => {
  const value = env[name]?.trim();
  if (!value) throw new Error(`Missing required environment variable: ${name}`);
  return value;
};

export function resolveApiUrl(backendHost, backendPort, configuredApiUrl = '') {
  const urlHost = isIP(backendHost) === 6 ? `[${backendHost}]` : backendHost;
  const apiUrl = configuredApiUrl?.trim() || `http://${urlHost}:${backendPort}`;
  try { new URL(apiUrl); } catch { throw new Error('VITE_API_URL must be an absolute URL when provided.'); }
  return apiUrl;
}

export function createViteConfig(mode) {
  const env = loadEnv(mode, projectRoot, '');
  const secretLike = Object.keys(env).find(name => /^VITE_.*(?:API_KEY|SECRET|PASSWORD|DATABASE|TOKEN)/i.test(name));
  if (secretLike) throw new Error(`Refusing to expose secret-like frontend environment variable: ${secretLike}.`);
  const host = required(env, 'FRONTEND_HOST');
  const port = Number(required(env, 'FRONTEND_PORT'));
  const backendHost = required(env, 'BACKEND_HOST');
  const backendPort = Number(required(env, 'BACKEND_PORT'));
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('FRONTEND_PORT must be an integer between 1 and 65535.');
  if (!Number.isInteger(backendPort) || backendPort < 1 || backendPort > 65535) throw new Error('BACKEND_PORT must be an integer between 1 and 65535.');
  const apiUrl = resolveApiUrl(backendHost, backendPort, env.VITE_API_URL);
  return {
    configFile: false,
    root: projectRoot,
    envDir: projectRoot,
    plugins: [react()],
    server: { host, port, strictPort: true },
    preview: { host, port, strictPort: true },
    define: { 'import.meta.env.VITE_API_URL': JSON.stringify(apiUrl) },
  };
}
