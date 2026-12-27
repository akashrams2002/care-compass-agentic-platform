import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { resolveApiUrl } from './vite-config.mjs';

describe('Vite API URL configuration', () => {
  it('brackets IPv6 backend hosts', () => {
    assert.equal(resolveApiUrl('::1', 8000), 'http://[::1]:8000');
  });

  it('keeps IPv4 and DNS backend hosts unchanged', () => {
    assert.equal(resolveApiUrl('127.0.0.1', 8000), 'http://127.0.0.1:8000');
    assert.equal(resolveApiUrl('api.carecompass.test', 8000), 'http://api.carecompass.test:8000');
  });

  it('preserves an explicitly configured VITE_API_URL', () => {
    assert.equal(
      resolveApiUrl('::1', 8000, 'https://api.example.test/v1/'),
      'https://api.example.test/v1/',
    );
  });
});
