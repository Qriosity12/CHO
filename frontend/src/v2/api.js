import axios from 'axios'

// Clean client for the v2 "Strategy Lab" backend (strategy_lab.py).
export async function fetchOptions() {
  const { data } = await axios.get('/api/v2/options')
  return data
}

export async function compareStrategies(payload) {
  const { data } = await axios.post('/api/v2/compare', payload)
  return data
}

// Strip a strategy down to the request shape the backend expects.
export function toRequestStrategy(s) {
  return {
    id: s.id,
    name: s.name,
    color: s.color,
    cell_type: s.cell_type,
    medium_type: s.medium_type,
    factors: s.factors || [],
    initial_state: s.initial_state || null,
    feed_events: (s.feed_events || []).map((e) => ({
      day: e.day,
      Feed_Glc: e.Feed_Glc || 0,
      Feed_Gln: e.Feed_Gln || 0,
      Feed_BRvol: e.Feed_BRvol || 0,
      media_exchange_pct: e.media_exchange_pct || 0,
      sampling: !!e.sampling,
    })),
    parent_id: s.parent_id || null,
  }
}
