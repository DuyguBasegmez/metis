// Thin wrappers around the backend API (SCOPE-v2.md section 4.3).
// Types come from ../contracts.ts, generated with `npm run gen:contracts`.

export async function getHealth(): Promise<{ ok: boolean }> {
  const res = await fetch('/api/health')
  if (!res.ok) throw new Error(`health check failed: ${res.status}`)
  return res.json()
}
